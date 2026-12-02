"""Outil réglementaire : Légifrance (API officielle) + corpus local en secours.

Stratégie à deux niveaux, pour répondre à des questions réglementaires variées
(pas seulement celles du jeu de dev) sans jamais régresser :

1. **Corpus local embarqué** : textes complets du RGPD, du Code de la mutualité
   et du Code de la sécurité sociale, plus quelques fiches vérifiées.
2. **Légifrance (API PISTE)** : si les identifiants ``LEGIFRANCE_CLIENT_ID`` /
   ``LEGIFRANCE_CLIENT_SECRET`` sont configurés (inscription gratuite sur
   https://piste.gouv.fr), l'outil interroge la base officielle et à jour des
   textes de loi (RGPD transposé, Code de la mutualité, Code des assurances,
   Code monétaire et financier...) par recherche plein texte. C'est la source
   à privilégier car elle couvre N'IMPORTE QUELLE question réglementaire, pas
   seulement celles anticipées à l'avance.
   Code monétaire et financier...) lorsque le corpus local ne trouve rien.

Le MCP data.gouv n'est PAS utilisé ici : son jeu de données LEGI n'est que
l'archive XML brute de Légifrance, non indexée ni interrogeable par filtre
(voir ``docs/SOURCES_OPENDATA.md``). Il reste pertinent pour FINESS/RPPS/Sirene
mais pas pour une recherche plein texte de droit.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from ..cache import cached
from ..config import ENRICHED_DIR, LEGIFRANCE_CLIENT_ID, LEGIFRANCE_CLIENT_SECRET
from ..registry import tool
from ..trace import add_source

_CORPUS_PATH = ENRICHED_DIR / "reglementation.json"
_LEGAL_FILES = (
    ENRICHED_DIR / "code_de_la_mutualite.jsonl",
    ENRICHED_DIR / "code_de_la_securite_sociale.jsonl",
    ENRICHED_DIR / "rgpd.jsonl",
)
_CORPUS: list[dict] | None = None
_INDEX: dict[str, set[int]] | None = None
_STOPWORDS = {"a", "au", "aux", "ce", "ces", "de", "des", "du", "en", "et", "la", "le", "les", "ou", "pour", "un", "une"}

_PISTE_TOKEN_URL = "https://oauth.piste.gouv.fr/api/oauth/token"
_LEGIFRANCE_API_BASE = "https://api.piste.gouv.fr/dila/legifrance/lf-engine-app"

_token_cache: dict[str, float | str] = {}


# --------------------------------------------------------------------------------
# Corpus local (toujours disponible, sert de filet de sécurité)
# --------------------------------------------------------------------------------

def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _load_corpus() -> list[dict]:
    global _CORPUS, _INDEX
    if _CORPUS is None:
        _CORPUS = json.loads(_CORPUS_PATH.read_text(encoding="utf-8"))
        for entry in _CORPUS:
            entry["origin"] = "corpus_local_verifie"
        for path in _LEGAL_FILES:
            if not path.exists():
                continue
            with path.open(encoding="utf-8") as lines:
                for line in lines:
                    item = json.loads(line)
                    article = item.get("article") or ""
                    _CORPUS.append({
                        "theme": f"{item['source']} — article {article}",
                        "source": f"{item['source']}, article {article}",
                        "text": item.get("chunk_text") or item.get("texte") or "",
                        "article": article,
                        "url": item.get("url"),
                        "version_au": item.get("version_au"),
                        "origin": "corpus_juridique_local",
                    })
        _INDEX = {}
        for i, entry in enumerate(_CORPUS):
            content = " ".join((entry["theme"], entry["source"], entry["text"], " ".join(entry.get("keywords", []))))
            for token in set(_normalize(content).split()) - _STOPWORDS:
                _INDEX.setdefault(token, set()).add(i)
    return _CORPUS


def _search_local_corpus(query: str, top_k: int) -> list[dict]:
    corpus = _load_corpus()
    query_normalized = _normalize(query)
    query_tokens = set(query_normalized.split()) - _STOPWORDS
    candidates = set().union(*(_INDEX.get(token, set()) for token in query_tokens)) if query_tokens else set()
    scored = []
    for i in candidates:
        entry = corpus[i]
        score = sum(1 / len(_INDEX[token]) for token in query_tokens if i in _INDEX.get(token, ()))
        if entry.get("keywords"):
            keyword_tokens = set(_normalize(" ".join(entry["keywords"])).split())
            score += len(query_tokens & keyword_tokens)
        article = _normalize(entry.get("article", ""))
        if article and article in query_normalized:
            score += 1
        scored.append((score, entry))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {key: e.get(key) for key in ("theme", "source", "text", "origin", "url", "version_au") if e.get(key)}
        for _, e in scored[: max(1, top_k)]
    ]


# --------------------------------------------------------------------------------
# Légifrance (API PISTE) : recherche plein texte en direct
# --------------------------------------------------------------------------------

def _legifrance_available() -> bool:
    return bool(LEGIFRANCE_CLIENT_ID and LEGIFRANCE_CLIENT_SECRET)


def _get_piste_token() -> str | None:
    """Récupère (et met en cache en mémoire) un jeton OAuth2 client_credentials."""
    now = time.time()
    if _token_cache.get("expires_at", 0) > now + 5:
        return _token_cache.get("access_token")  # type: ignore[return-value]

    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": LEGIFRANCE_CLIENT_ID,
        "client_secret": LEGIFRANCE_CLIENT_SECRET,
        "scope": "openid",
    }).encode()
    request = urllib.request.Request(
        _PISTE_TOKEN_URL, data=body, method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None

    token = payload.get("access_token")
    if not token:
        return None
    _token_cache["access_token"] = token
    _token_cache["expires_at"] = now + float(payload.get("expires_in", 0) or 0)
    return token


def _legifrance_search_raw(query: str) -> dict:
    """Appel brut à l'API de recherche plein texte de Légifrance (fonds ALL)."""
    token = _get_piste_token()
    if not token:
        return {"error": "Jeton Légifrance indisponible (identifiants absents ou invalides)."}

    url = f"{_LEGIFRANCE_API_BASE}/search"
    add_source(url)
    body = json.dumps({
        "recherche": {
            "champs": [{
                "typeChamp": "ALL",
                "criteres": [{"typeRecherche": "TOUS_LES_MOTS_DANS_UN_CHAMP", "valeur": query, "operateur": "ET"}],
                "operateur": "ET",
            }],
            "pageNumber": 1,
            "pageSize": 5,
            "operateur": "ET",
            "sort": "PERTINENCE",
            "typePagination": "DEFAUT",
        },
        "fond": "ALL",
    }).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"error": f"Légifrance a répondu {e.code} : {e.reason}"}
    except Exception as e:
        return {"error": f"{type(e).__name__} lors de l'appel à Légifrance : {e}"}


def _search_legifrance(query: str, top_k: int) -> tuple[list[dict], str | None]:
    """Recherche plein texte sur Légifrance. Renvoie (résultats, erreur)."""
    if not _legifrance_available():
        return [], "Identifiants Légifrance (LEGIFRANCE_CLIENT_ID / LEGIFRANCE_CLIENT_SECRET) non configurés."

    payload = cached("legifrance_search", query, lambda: _legifrance_search_raw(query))
    if isinstance(payload, dict) and "error" in payload:
        return [], payload["error"]

    results = []
    for hit in (payload.get("results") or [])[:top_k]:
        titre = hit.get("titre") or hit.get("title") or "Texte Légifrance"
        # La structure exacte des extraits varie selon le type de fonds (LODA, CODE...).
        extraits = hit.get("titles") or hit.get("sections") or []
        snippet = ""
        if isinstance(extraits, list) and extraits:
            first = extraits[0]
            snippet = first.get("title") if isinstance(first, dict) else str(first)
        results.append({
            "theme": titre,
            "source": f"Légifrance ({hit.get('nature', 'texte')})",
            "text": snippet or titre,
            "origin": "legifrance_api",
        })
    return results, None


# --------------------------------------------------------------------------------
# Outil exposé au LLM
# --------------------------------------------------------------------------------

@tool
def search_reglementation(query: str, top_k: int = 2) -> dict:
    """
    Search French regulatory/legal sources for a compliance question about an
    insurance/mutual organisation: GDPR/RGPD (breach notification, right of
    access, automated decisions...), AML-CFT (LCB-FT) document retention,
    Code de la mutualité / Code des assurances (health-policy termination)...

    Searches the embedded legal corpus first, then tries the official
    Légifrance database when credentials are configured and no local passage
    matches. Use this for
    ANY "reglementaire" question instead of answering from memory alone: it
    returns the exact text to cite and its precise legal reference (article,
    code), which avoids factual errors on delays or article numbers. If
    nothing relevant is found, say so rather than inventing a reference.

    Parameters
    ----------
    query : str
        Free-text description of the regulatory question (e.g. "délai de
        notification d'une violation de données à la CNIL").
    top_k : int, optional
        Maximum number of matching passages to return per source (default 2).

    Returns
    -------
    dict
        Matching passages (theme, exact text, legal source, origin) and, if
        relevant, a note about Légifrance availability.
    """
    top_k = max(1, int(top_k))
    local_results = _search_local_corpus(query, top_k)
    legifrance_results, legifrance_note = ([], None) if local_results else _search_legifrance(query, top_k)

    # Dédoublonne grossièrement par thème si les deux sources convergent.
    seen_themes: set[str] = set()
    matches = []
    for entry in legifrance_results + local_results:
        key = _normalize(entry["theme"])[:40]
        if key in seen_themes:
            continue
        seen_themes.add(key)
        matches.append(entry)

    result: dict = {"query": query, "matches": matches[: top_k * 2]}
    if not matches:
        result["note"] = (
            "Aucun texte trouvé (ni via Légifrance, ni dans le corpus local) pour cette requête. "
            "Ne pas inventer de référence légale : indiquer que l'information n'est pas disponible."
        )
    elif legifrance_note and not legifrance_results:
        result["legifrance_status"] = legifrance_note
    return result
