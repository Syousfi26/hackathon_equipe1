"""Contrat d'interface évalué. NE PAS MODIFIER.

`answer(question)` (dans ``team_bot.py``) doit renvoyer un dict conforme à
``BotResponse.to_dict()`` :

- ``answer``     (str)  réponse complète, en français, pour un humain ;
- ``value``      (str | None) réponse courte, exploitable automatiquement :
                 un nombre (« 62 »), une liste d'identifiants (« CLM_..., CLM_... »),
                 un mot (« oui », « RULE_002 »). None si le bot ne sait pas ;
- ``sources``    (list[str]) tables, URLs, outils MCP, textes de loi consultés ;
- ``tool_calls`` (list[dict]) trace des outils appelés ;
- ``usage``      (dict) nombre d'appels LLM et tokens ;
- ``latency_s``  (float) temps de réponse.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

REQUIRED_KEYS = {"answer": str, "sources": list, "tool_calls": list}


@dataclass
class BotResponse:
    answer: str
    value: str | None = None
    sources: list[str] = field(default_factory=list)
    tool_calls: list[dict] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    latency_s: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


def validate(response: dict) -> list[str]:
    """Renvoie la liste des problèmes de conformité au contrat (vide si OK)."""
    if not isinstance(response, dict):
        return [f"la réponse doit être un dict, reçu {type(response).__name__}"]
    problems = [
        f"champ '{k}' manquant ou de type incorrect (attendu {t.__name__})"
        for k, t in REQUIRED_KEYS.items()
        if not isinstance(response.get(k), t)
    ]
    if response.get("value") is not None and not isinstance(response["value"], (str, int, float, list)):
        problems.append("champ 'value' : str, nombre, liste ou None attendu")
    return problems
