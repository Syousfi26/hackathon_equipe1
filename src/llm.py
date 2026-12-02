"""Client LLM unique. Le modèle est imposé par l'organisation (variable LLM_MODEL).

Tout appel LLM de votre chatbot doit passer par ``chat()`` : c'est ce qui
garantit l'équité (même modèle pour tous) et la mesure de consommation.
"""

from __future__ import annotations

from openai import OpenAI

from .config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
from .trace import current

_client: OpenAI | None = None


def client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY)
    return _client


def chat(messages: list[dict], tools: list[dict] | None = None, **kwargs):
    """Appel chat-completions ; renvoie le message de l'assistant."""
    params = {"model": LLM_MODEL, "messages": messages, **kwargs}
    if tools:
        params["tools"] = tools
    response = client().chat.completions.create(**params)
    trace = current()
    if trace is not None:
        trace.add_usage(response.usage)
    return response.choices[0].message
