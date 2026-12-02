"""Agent de conformité : boucle d'appel d'outils natifs (function calling).

C'est la base fournie : améliorez-la (prompt, planification, routage d'outils,
vérification de la réponse, multi-agents...) tant que ``team_bot.answer``
respecte le contrat.
"""

from __future__ import annotations

import concurrent.futures as cf
import contextvars
import json
import re
import threading
from datetime import date

from . import registry
from .config import DB_PATH, MAX_TURNS, ROOT
from .contract import BotResponse
from .llm import chat
from .memory import MEMORY
from .qdd.data import load_database
from .trace import tracing

SHORT_ANSWER_RE = re.compile(r"^\W*r[ée]ponse courte\W*:\s*(.+?)\s*\**\s*$", re.I | re.M)
UNKNOWN_VALUES = {"inconnu", "inconnue", "je ne sais pas", "n/a", "na", "none", "?", ""}
# Le modèle ajoute parfois une justification après le mot-clé ("inconnu (non
# vérifié...)", "je ne sais pas, faute de source fiable") : on détecte aussi ces
# formes pour ne jamais transformer une abstention en pseudo-réponse notée.
UNKNOWN_PREFIX_RE = re.compile(r"^(inconnue?|je ne sais pas|n/?a|none|\?)\b", re.I)

# Outils explicitement externes (OpenData). Tout le reste (y compris les
# futurs outils internes créés dans src/tools/*.py, comme check_nir_validity
# ou check_claim_providers) est considéré interne par défaut : une liste
# blanche figée a déjà exclu par erreur un outil interne spécialisé (D07).
EXTERNAL_TOOL_NAMES = {"search_finess", "search_entreprise", "search_bodacc", "search_gels_avoirs"}

INTERNAL_HINTS = (
    "sinistre", "sinistres", "contrat", "contrats", "adhérent", "adhérents", "assuré", "assurés",
    "claim", "claims", "table", "tables", "base", "qdd", "colonnes", "colonne", "nir",
    "résili", "prélèvement", "alertes", "règle", "règles",
)
EXTERNAL_HINTS = (
    "finess", "siret", "siren", "sirene", "entreprise", "entreprises", "rpps", "bodacc",
    "mcp", "data.gouv", "annuaire santé", "prestataire", "établissement", "etablissement",
    "gel des avoirs", "gels des avoirs", "registre national", "sanction",
)


def split_short_answer(text: str) -> tuple[str, str | None]:
    """Extrait la ligne « Réponse courte: ... » ; renvoie (texte sans cette ligne, valeur)."""
    matches = list(SHORT_ANSWER_RE.finditer(text or ""))
    if not matches:
        return (text or "").strip(), None
    last = matches[-1]
    value = last.group(1).strip().strip("`*").strip()
    is_unknown = value.lower() in UNKNOWN_VALUES or bool(UNKNOWN_PREFIX_RE.match(value))
    body = (text[: last.start()] + text[last.end():]).strip()
    return body, (None if is_unknown else value)


def describe_tables() -> str:
    lines = []
    for name in MEMORY.list_objects():
        df = MEMORY.get(name)
        lines.append(f"- `{name}` ({len(df)} lignes) : {', '.join(map(str, df.columns))}")
    return "\n".join(lines)


def _route_question(question: str) -> str:
    q = (question or "").lower()
    has_internal = any(token in q for token in INTERNAL_HINTS)
    has_external = any(token in q for token in EXTERNAL_HINTS)
    if has_internal and has_external:
        return "mixte"
    if has_external:
        return "externe"
    return "interne"


def _is_external_tool(name: str, source: str) -> bool:
    return name in EXTERNAL_TOOL_NAMES or source.startswith("mcp:")


def _is_internal_tool(name: str, source: str) -> bool:
    return not _is_external_tool(name, source)


def _schemas_for_route(route: str) -> list[dict]:
    selected: list[dict] = []
    for spec in registry.TOOLS.values():
        if route == "interne" and _is_internal_tool(spec.name, spec.source):
            selected.append(spec.openai_schema())
        elif route == "externe" and _is_external_tool(spec.name, spec.source):
            selected.append(spec.openai_schema())
        elif route == "mixte" and (_is_internal_tool(spec.name, spec.source) or _is_external_tool(spec.name, spec.source)):
            selected.append(spec.openai_schema())
    return selected or registry.schemas()


_KEEP_FULL_TOOL_OUTPUTS = 2  # nb de sorties d'outil récentes gardées intégrales
_COMPACTED_TOOL_CHARS = 300  # longueur résiduelle des sorties d'outil plus anciennes


def _compact_history(messages: list[dict]) -> list[dict]:
    """Réduit la taille des anciennes sorties d'outil avant l'appel LLM suivant.

    Les tours précédents de la boucle agent restent dans l'historique (le LLM
    a besoin du fil du raisonnement), mais le contenu brut des appels d'outils
    déjà "digérés" (un tour d'assistant a eu lieu après) n'a plus besoin
    d'être répété en entier à chaque appel suivant : cela évite une croissance
    quasi quadratique des tokens envoyés au fil des tours.
    """
    tool_indices = [i for i, m in enumerate(messages) if m.get("role") == "tool"]
    to_compact = tool_indices[:-_KEEP_FULL_TOOL_OUTPUTS] if _KEEP_FULL_TOOL_OUTPUTS else tool_indices
    for i in to_compact:
        content = messages[i].get("content") or ""
        if len(content) > _COMPACTED_TOOL_CHARS:
            messages[i] = {
                **messages[i],
                "content": content[:_COMPACTED_TOOL_CHARS] + " [...résultat déjà pris en compte...]",
            }
    return messages


class ComplianceAgent:
    def __init__(self) -> None:
        self.db_summary = load_database(str(DB_PATH))
        registry.discover()
        template = (ROOT / "prompts" / "system.md").read_text(encoding="utf-8")
        self.system_prompt = (
            template.replace("{{today}}", date.today().isoformat())
                    .replace("{{tables}}", describe_tables())
        )
        # Les schémas d'outils ne changent pas pendant la session : les construire
        # une seule fois par route évite de refaire ce travail CPU à chaque tour
        # de la boucle agent (latence pure, sans impact sur les tokens envoyés).
        self._schema_cache: dict[str, list[dict]] = {
            route: _schemas_for_route(route) for route in ("interne", "externe", "mixte")
        }
        # Pool de threads persistant : évite de recréer/détruire des threads à
        # chaque tour quand plusieurs outils sont appelés en parallèle.
        self._executor = cf.ThreadPoolExecutor(max_workers=8)

    @staticmethod
    def _execute_tool_call(tc, tool_cache: dict[tuple[str, str], str] | None = None) -> tuple[str, dict | str, str, str]:
        try:
            args = json.loads(tc.function.arguments or "{}")
        except json.JSONDecodeError as e:
            return tc.function.name, tc.function.arguments, json.dumps({"error": f"Arguments JSON invalides : {e}"}), tc.id

        cache_key = (tc.function.name, json.dumps(args, sort_keys=True, default=str)) if tool_cache is not None else None
        if cache_key is not None and cache_key in tool_cache:
            return tc.function.name, args, tool_cache[cache_key], tc.id

        output = registry.call(tc.function.name, args)
        if cache_key is not None:
            tool_cache[cache_key] = output
        return tc.function.name, args, output, tc.id

    def run(self, question: str, history: list[dict] | None = None) -> BotResponse:
        with tracing() as trace:
            messages = [
                {"role": "system", "content": self.system_prompt},
                *(history or []),
                {"role": "user", "content": question},
            ]
            route = _route_question(question)
            tools = self._schema_cache.get(route) or registry.schemas()
            final = None
            tool_cache: dict[tuple[str, str], str] = {}
            for _ in range(MAX_TURNS):
                msg = chat(_compact_history(messages), tools=tools)
                if not msg.tool_calls:
                    final = msg.content or ""
                    break
                messages.append({
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {"id": tc.id, "type": "function",
                         "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                        for tc in msg.tool_calls
                    ],
                })
                if len(msg.tool_calls) == 1:
                    results = [self._execute_tool_call(msg.tool_calls[0], tool_cache)]
                else:
                    results_by_idx: dict[int, tuple[str, dict | str, str, str]] = {}
                    futures = {}
                    for idx, tc in enumerate(msg.tool_calls):
                        ctx = contextvars.copy_context()
                        futures[self._executor.submit(ctx.run, self._execute_tool_call, tc, tool_cache)] = idx
                    for fut in cf.as_completed(futures):
                        results_by_idx[futures[fut]] = fut.result()
                    results = [results_by_idx[i] for i in range(len(msg.tool_calls))]

                for name, args, output, tool_call_id in results:
                    trace.tool_calls.append({
                        "name": name,
                        "arguments": args,
                        "output_preview": output[:500],
                    })
                    messages.append({"role": "tool", "tool_call_id": tool_call_id, "content": output})

            if final is None:  # budget d'étapes épuisé : on force une réponse
                messages.append({
                    "role": "user",
                    "content": "Nombre maximal d'étapes atteint. Réponds maintenant avec les éléments "
                               "déjà collectés, en signalant ce qui manque.",
                })
                final = chat(_compact_history(messages), tools=tools, tool_choice="none").content or ""

            body, value = split_short_answer(final)
            return BotResponse(
                answer=body,
                value=value,
                sources=list(trace.sources),
                tool_calls=list(trace.tool_calls),
                usage=dict(trace.usage),
                latency_s=trace.elapsed,
            )


_AGENT: ComplianceAgent | None = None
_LOCK = threading.Lock()


def get_agent() -> ComplianceAgent:
    global _AGENT
    with _LOCK:
        if _AGENT is None:
            _AGENT = ComplianceAgent()
    return _AGENT
