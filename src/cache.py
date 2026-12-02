"""Cache disque des appels externes (HTTP et MCP).

Pourquoi : les API publiques changent, tombent ou limitent le débit. Le cache
rend les réponses rejouables, ce qui est indispensable pour une évaluation
équitable. Mode piloté par `HTTP_CACHE_MODE` :

- ``readwrite`` (défaut) : lit le cache, sinon appelle et enregistre ;
- ``readonly`` : n'appelle jamais l'extérieur, renvoie une erreur si absent ;
- ``off`` : pas de cache.

Utilisation dans un outil :

    from src.cache import get_json
    data = get_json("https://recherche-entreprises.api.gouv.fr/search", {"q": "MGEN"})
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from .config import HTTP_CACHE_DIR, HTTP_CACHE_MODE
from .trace import add_source

USER_AGENT = "hackathon-conformite-bot/1.0"
_SECRET_PARAMS = re.compile(r"(api_?token|api_?key|key|token|secret|password)=[^&]+", re.I)


def redact(url: str) -> str:
    """Masque les secrets éventuellement présents dans une URL."""
    return _SECRET_PARAMS.sub(lambda m: m.group(1) + "=***", url)


def cached(namespace: str, key: Any, fetch: Callable[[], Any]) -> Any:
    """Renvoie la valeur en cache pour ``key`` ou l'obtient via ``fetch()``.

    Les résultats contenant une clé ``error`` ne sont jamais mis en cache.
    """
    if HTTP_CACHE_MODE == "off":
        return fetch()
    digest = hashlib.sha256(
        json.dumps([namespace, key], sort_keys=True, default=str).encode()
    ).hexdigest()
    path = HTTP_CACHE_DIR / namespace / f"{digest}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["value"]
    if HTTP_CACHE_MODE == "readonly":
        return {"error": "Aucune réponse en cache pour cette requête (cache en lecture seule)."}
    value = fetch()
    if not (isinstance(value, dict) and "error" in value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"key": key, "value": value}, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
    return value


def get_json(
    url: str,
    params: dict | None = None,
    headers: dict | None = None,
    timeout: float = 20,
) -> Any:
    """GET JSON avec cache disque. Enregistre l'URL (sans secret) comme source."""
    clean = {k: v for k, v in (params or {}).items() if v is not None}
    full_url = f"{url}?{urllib.parse.urlencode(clean, doseq=True)}" if clean else url
    add_source(redact(full_url))

    def fetch() -> Any:
        request = urllib.request.Request(
            full_url, headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})}
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            return {"error": f"HTTP {e.code} sur {redact(full_url)}"}
        except Exception as e:  # réseau, JSON invalide...
            return {"error": f"Échec de la requête {redact(full_url)} : {e}"}

    return cached("http", {"url": redact(full_url), "headers": sorted((headers or {}).keys())}, fetch)
