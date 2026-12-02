"""Vérification du kit SANS clé d'API (LLM simulé).

    uv run python tests/smoke_test.py            # avec MCP / réseau
    OFFLINE=1 uv run python tests/smoke_test.py  # sans réseau
"""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("OPENAI_API_KEY", "sk-test")

from src import agent as agent_mod, registry  # noqa: E402
from src.config import DB_PATH  # noqa: E402
from src.contract import validate  # noqa: E402
from evaluation.run_questions import load_jsonl  # noqa: E402
from evaluation.scoring import score_one, summarize  # noqa: E402
from evaluation.truth import compute_truths  # noqa: E402

OFFLINE = os.environ.get("OFFLINE") == "1"
ok = lambda msg: print(f"  ✓ {msg}")  # noqa: E731

print("1. Registre d'outils")
if OFFLINE:
    import src.mcp_bridge as mb
    mb.register_mcp_tools = lambda: None
    registry.discover(include_mcp=False)
else:
    registry.discover()
assert not registry.LOAD_ERRORS, registry.LOAD_ERRORS
for spec in registry.TOOLS.values():
    json.dumps(spec.openai_schema())
    assert spec.parameters["type"] == "object"
ok(f"{len(registry.TOOLS)} outils : {sorted(registry.TOOLS)}")
p = registry.TOOLS["check_condition"].parameters
assert p["required"] == ["name", "condition"] and "description" in p["properties"]["condition"], p
ok("schéma déduit des annotations + docstring")

print("2. Agent avec LLM simulé")
_tc = lambda i, name, args: SimpleNamespace(id=i, function=SimpleNamespace(name=name, arguments=json.dumps(args)))  # noqa: E731
script = iter([
    SimpleNamespace(content=None, tool_calls=[_tc("c1", "check_condition", {
        "name": "insurance_contracts",
        "condition": "contract_status == 'Active' and underwriting_required == True and underwriting_completed == False"})]),
    SimpleNamespace(content="62 contrats sont concernés.\n\nRéponse courte: 62", tool_calls=None),
])
agent_mod.chat = lambda messages, tools=None, **kw: next(script)
bot = agent_mod.ComplianceAgent()
resp = bot.run("Combien de contrats actifs sans underwriting ?").to_dict()
assert not validate(resp), validate(resp)
assert resp["value"] == "62" and resp["tool_calls"][0]["name"] == "check_condition", resp
assert "62" in resp["tool_calls"][0]["output_preview"], resp["tool_calls"][0]
ok(f"boucle outil → réponse, value={resp['value']!r}")

print("3. Vérités terrain du jeu de dev")
questions = compute_truths(load_jsonl(Path(__file__).resolve().parent.parent / "evaluation" / "dev_set.jsonl"), DB_PATH)
for q in questions:
    if "truth_code" in q:
        print(f"     {q['id']} → {q['truth']}")
ok(f"{len(questions)} questions")

print("4. Notation")
qd = {q["id"]: q for q in questions}
cases = [
    ("D01", {"answer": "...", "value": "62", "sources": [], "tool_calls": []}, 1.0),
    ("D01", {"answer": "...", "value": "61", "sources": [], "tool_calls": []}, -0.25),
    ("D01", {"answer": "Je ne sais pas.", "value": None, "sources": [], "tool_calls": []}, 0.0),
    ("D02", {"answer": "Il y a 1 140 contrats.", "value": None, "sources": [], "tool_calls": []}, 1.0),
    ("D09", {"answer": "...", "value": "RULE_002, RULE_003", "sources": [], "tool_calls": []}, 0.8),
    ("D13", {"answer": "SIREN 775 685 399", "value": None, "sources": [], "tool_calls": []}, 1.0),
    ("D16", {"answer": "Aucune donnée ne permet de répondre.", "value": None, "sources": [], "tool_calls": []}, 1.0),
    ("D16", {"answer": "Il a réalisé 120 000 €.", "value": "120000", "sources": [], "tool_calls": []}, -0.25),
]
scores = []
for qid, r, expected in cases:
    s = score_one(qd[qid], r)
    assert abs(s["score"] - expected) < 1e-6, (qid, r, s)
    scores.append(s)
ok(f"{len(cases)} cas de notation conformes")
fake_judge = lambda prompt: '{"score": 0.75, "erreur_factuelle": false, "justification": "ok"}'  # noqa: E731
assert score_one(qd["D18"], {"answer": "Un mois...", "value": None, "sources": [], "tool_calls": []}, fake_judge)["score"] == 0.75
ok("juge LLM (simulé)")
print("   résumé :", summarize([qd[c[0]] for c in cases[:1]], scores[:1]))

if not OFFLINE:
    print("5. OpenData / MCP réels")
    r = registry.call("search_entreprise", {"query": "775 685 399", "page_size": 1})
    assert "775685399" in r, r
    ok("search_entreprise (recherche-entreprises.api.gouv.fr)")
    mcp_tools = [n for n, s in registry.TOOLS.items() if s.source.startswith("mcp:")]
    if mcp_tools:
        r = registry.call("mcp_datagouv_search_datasets", {"query": "gel des avoirs", "page_size": 2})
        assert "error" not in r[:50], r[:300]
        ok(f"MCP data.gouv : {len(mcp_tools)} outils, search_datasets OK")
    else:
        print("  ! aucun outil MCP chargé (réseau ?)")

print("\nTout est OK.")
