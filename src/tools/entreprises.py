"""Exemple d'outil OpenData : annuaire des entreprises (API publique, sans clé)."""

import re

from ..cache import get_json
from ..registry import tool

RECHERCHE_ENTREPRISES_URL = "https://recherche-entreprises.api.gouv.fr/search"


@tool
def search_entreprise(query: str, page_size: int = 3) -> dict:
    """
    Search the French company registry (SIRENE, via the public API
    recherche-entreprises.api.gouv.fr, no key required). Accepts a SIREN,
    SIRET, company name or director name. Returns legal name, head office,
    NAF activity code, creation date, administrative status (A = active,
    C = closed), headcount bracket and number of open establishments.
    Turnover is NOT provided by this API. For a 14-digit SIRET query, also returns
    the status of that specific establishment (etablissement_recherche: A = active,
    F = closed, with its closing date), which can differ from the legal unit's status.

    Parameters
    ----------
    query : str
        Free-text query: SIREN (9 digits), SIRET (14 digits), name or director.
    page_size : int, optional
        Maximum number of results (default 3, max 25).

    Returns
    -------
    dict
        Total number of matches and a simplified list of companies.
    """
    page_size = max(1, min(int(page_size), 25))
    query = re.sub(r"(?<=\d)\s+(?=\d)", "", query.strip())  # "775 685 399" -> "775685399"
    payload = get_json(RECHERCHE_ENTREPRISES_URL, {"q": query, "per_page": page_size})
    if "error" in payload:
        return payload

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
    return {"query": query, "total_results": payload.get("total_results", len(results)), "results": results}
