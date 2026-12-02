"""Exemple d'outil OpenData : annuaire des entreprises (API publique, sans clé)."""

import re
from concurrent.futures import ThreadPoolExecutor

from ..cache import get_json
from ..registry import tool
from ..trace import add_source

RECHERCHE_ENTREPRISES_URL = "https://recherche-entreprises.api.gouv.fr/search"


def _one_query(query: str, page_size: int) -> dict:
    query = re.sub(r"(?<=\d)\s+(?=\d)", "", query.strip())  # "775 685 399" -> "775685399"
    payload = get_json(RECHERCHE_ENTREPRISES_URL, {"q": query, "per_page": page_size})
    if "error" in payload:
        return {"query": query, **payload}

    results = []
    for item in payload.get("results", []):
        siege = item.get("siege") or {}
        results.append({
            "siren": item.get("siren"),
            "nom_complet": item.get("nom_complet"),
            "nature_juridique": item.get("nature_juridique"),
            "etat_administratif": item.get("etat_administratif"),
            "date_creation": item.get("date_creation"),
            "date_fermeture": item.get("date_fermeture"),
            "activite_principale": item.get("activite_principale"),
            "tranche_effectif_salarie": item.get("tranche_effectif_salarie"),
            "siret_siege": siege.get("siret"),
            "adresse_siege": siege.get("adresse"),
            "nombre_etablissements_ouverts": item.get("nombre_etablissements_ouverts"),
            "dirigeants": [
                d.get("denomination") or f"{d.get('prenoms', '')} {d.get('nom', '')}".strip()
                for d in (item.get("dirigeants") or [])[:5]
            ],
        })
        # Recherche par SIRET : l'état de l'ÉTABLISSEMENT peut différer de celui de l'unité légale.
        if re.fullmatch(r"\d{14}", query):
            etab = next((e for e in item.get("matching_etablissements") or [] if e.get("siret") == query), None)
            if etab:
                results[-1]["etablissement_recherche"] = {
                    "siret": etab.get("siret"),
                    "etat_administratif": etab.get("etat_administratif"),  # A = actif, F = fermé
                    "date_fermeture": etab.get("date_fermeture"),
                    "adresse": etab.get("adresse"),
                }
    out = {"query": query, "total_results": payload.get("total_results", len(results)), "results": results}
    # Piège fréquent : une recherche par NOM (pas par SIREN/SIRET) peut remonter plusieurs
    # entreprises homonymes ou simplement proches (filiales, franchises, structures sans
    # rapport). On le signale explicitement pour éviter qu'un seul résultat soit pris au
    # hasard comme "la" bonne réponse.
    if not re.fullmatch(r"\d{9,14}", query):
        distinct_sirens = {r["siren"] for r in results if r.get("siren")}
        if len(distinct_sirens) > 1:
            out["ambiguous_homonyms"] = True
            out["warning"] = (
                f"{len(distinct_sirens)} entreprises distinctes (SIREN différents) correspondent "
                f"à « {query} » : vérifie le SIREN/SIRET exact avant de conclure, ne choisis pas "
                "le premier résultat au hasard."
            )
    return out


@tool
def search_entreprise(query: list[str] | str, page_size: int = 3) -> dict:
    """
    Search the French company registry (SIRENE, via the public API
    recherche-entreprises.api.gouv.fr, no key required). Accepts a SIREN,
    SIRET, company name or director name. Returns legal name, head office,
    NAF activity code, creation date, administrative status (A = active,
    C = closed), headcount bracket and number of open establishments.
    Turnover is NOT provided by this API. For a 14-digit SIRET query, also returns
    the status of that specific establishment (etablissement_recherche: A = active,
    F = closed, with its closing date), which can differ from the legal unit's status.

    Several SIREN/SIRET can be checked in one call (pass a list of queries): always
    prefer this to calling the tool once per company, to avoid exhausting the turn
    budget when checking dozens of providers (e.g. for a "mixte" question).

    Beware of homonyms: a name-based query can match several unrelated companies
    (same or similar name, different SIREN). When this happens the result includes
    ambiguous_homonyms=true and a warning: always check the exact SIREN/SIRET (e.g.
    cross-checked via FINESS or another authoritative source) before picking one,
    never assume the first result is the right one.

    Parameters
    ----------
    query : list[str] or str
        One or more free-text queries: SIREN (9 digits), SIRET (14 digits), name
        or director.
    page_size : int, optional
        Maximum number of results per query (default 3, max 25).

    Returns
    -------
    dict
        One entry per requested query with the total number of matches and a
        simplified list of companies.
    """
    page_size = max(1, min(int(page_size), 25))
    queries = [query] if isinstance(query, str) else list(query)
    add_source("https://recherche-entreprises.api.gouv.fr (Sirene / API Recherche d'entreprises)")

    if len(queries) == 1:
        return _one_query(queries[0], page_size)

    with ThreadPoolExecutor(max_workers=min(8, len(queries))) as pool:
        results = list(pool.map(lambda q: _one_query(q, page_size), queries))
    return {"checked": len(queries), "results": {r["query"]: r for r in results}}
