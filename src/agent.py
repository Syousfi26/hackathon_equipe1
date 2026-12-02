"""Agent de conformité : boucle d'appel d'outils natifs (function calling).

C'est la base fournie : améliorez-la (prompt, planification, routage d'outils,
vérification de la réponse, multi-agents...) tant que ``team_bot.answer``
respecte le contrat.
"""

from __future__ import annotations

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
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
INTERNAL_HINTS = ("assuré", "contrat", "sinistre", "justificatif", "iban", "nir", "règle métier", "prélèvement")
EXTERNAL_HINTS = ("siren", "siret", "finess", "entreprise", "établissement", "prestataire", "bodacc", "rpps", "registre")
REGULATORY_HINTS = ("rgpd", "cnil", "article", "code ", "loi", "règlement", "lcb-ft", "droit d'", "délai")


def split_short_answer(text: str) -> tuple[str, str | None]:
    """Extrait la ligne « Réponse courte: ... » ; renvoie (texte sans cette ligne, valeur)."""
    matches = list(SHORT_ANSWER_RE.finditer(text or ""))
    if not matches:
        return (text or "").strip(), None
    last = matches[-1]
    value = last.group(1).strip().strip("`*").strip()
    body = (text[: last.start()] + text[last.end():]).strip()
    return body, (None if value.lower() in UNKNOWN_VALUES else value)


def describe_tables() -> str:
    lines = []
    for name in MEMORY.list_objects():
        df = MEMORY.get(name)
        lines.append(f"- `{name}` ({len(df)} lignes) : {', '.join(map(str, df.columns))}")
    return "\n".join(lines)


def select_tools(question: str) -> list[dict]:
    text = question.lower()
    internal = any(hint in text for hint in INTERNAL_HINTS)
    external = any(hint in text for hint in EXTERNAL_HINTS)
    regulatory = any(hint in text for hint in REGULATORY_HINTS)
    if regulatory and not internal and not external:
        return []
    if not any((internal, external, regulatory)):
        return registry.schemas()
    return [
        spec.openai_schema() for spec in registry.TOOLS.values()
        if (internal and spec.source.startswith(("src.qdd", "src.tools.interne_")))
        or (external and not spec.source.startswith("src.qdd"))
    ]


class ComplianceAgent:
    def __init__(self) -> None:
        self.db_summary = load_database(str(DB_PATH))
        registry.discover()
        template = (ROOT / "prompts" / "system.md").read_text(encoding="utf-8")
        self.system_prompt = (
            template.replace("{{today}}", date.today().isoformat())
                    .replace("{{tables}}", describe_tables())
        )

    def run(self, question: str, history: list[dict] | None = None) -> BotResponse:
        with tracing() as trace:
            messages = [
                {"role": "system", "content": self.system_prompt},
                *(history or []),
                {"role": "user", "content": question},
            ]
            tools = select_tools(question)
            final = None
            for _ in range(MAX_TURNS):
                msg = chat(messages, tools=tools)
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
                calls = []
                for tc in msg.tool_calls:
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                    except json.JSONDecodeError as e:
                        args = tc.function.arguments
                        calls.append((tc, args, json.dumps({"error": f"Arguments JSON invalides : {e}"})))
                    else:
                        calls.append((tc, args, None))

                pending = [(copy_context(), tc, args) for tc, args, output in calls if output is None]
                if pending:
                    with ThreadPoolExecutor(max_workers=len(pending)) as pool:
                        outputs = iter(pool.map(lambda item: item[0].run(registry.call, item[1].function.name, item[2]), pending))
                        calls = [(tc, args, next(outputs) if output is None else output) for tc, args, output in calls]

                for tc, args, output in calls:
                    trace.tool_calls.append({
                        "name": tc.function.name,
                        "arguments": args,
                        "output_preview": output[:500],
                    })
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": output})

            if final is None:  # budget d'étapes épuisé : on force une réponse
                messages.append({
                    "role": "user",
                    "content": "Nombre maximal d'étapes atteint. Réponds maintenant avec les éléments "
                               "déjà collectés, en signalant ce qui manque.",
                })
                final = chat(messages, tools=tools, tool_choice="none").content or ""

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
