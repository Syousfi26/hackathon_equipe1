"""Référentiel FINESS embarqué : établissements sanitaires et sociaux (data/enrichi/).

Source : https://www.data.gouv.fr/datasets/finess-extraction-du-fichier-des-etablissements
(mise à jour : scripts/telecharger_finess.py).
"""

from __future__ import annotations

from functools import lru_cache

import pandas as pd

from ..config import ENRICHED_DIR
from ..registry import tool
from ..trace import add_source

FINESS_FILE = ENRICHED_DIR / "finess_etablissements.csv"
FIELDS = {
    "nofinesset": "finess",
    "nofinessej": "finess_juridique",
    "rs": "raison_sociale",
    "libcategetab": "categorie",
    "siret": "siret",
    "ligneacheminement": "commune",
    "departement": "departement",
    "libsph": "statut",
    "dateouv": "date_ouverture",
    "datemaj": "date_maj_finess",
}


@lru_cache(maxsize=1)
def _finess() -> pd.DataFrame:
    df = pd.read_csv(FINESS_FILE, dtype=str, keep_default_na=False)
    df["_search"] = (df.rs + " " + df.rslongue).str.upper()
    return df


@tool
def search_finess(
    finess: list[str] | None = None,
    siret: str | None = None,
    name: str | None = None,
    department: str | None = None,
    category: str | None = None,
    limit: int = 10,
) -> dict:
    """
    Look up French health and social establishments in the local FINESS register
    (embedded copy, ~103,000 establishments OPEN at the extraction date). Use it to
    identify the healthcare provider behind a FINESS number (e.g. claims.provider_finess):
    name, category (pharmacy, hospital, dental centre...), SIRET, address, legal-entity
    FINESS. Several FINESS numbers can be checked in one call.

    Important: a FINESS number absent from this register is unknown or closed. Being
    present in this register means FINESS currently presents/lists it as OPEN, even if
    the returned "statut" field is empty (this register only contains establishments
    declared open at extraction date; an empty "statut" does NOT mean closed). FINESS
    can be outdated: to know whether the establishment is really still operating, check
    its SIRET with search_entreprise (Sirene), and BODACC for insolvency proceedings.

    Parameters
    ----------
    finess : list[str], optional
        One or more 9-digit FINESS establishment numbers (exact match).
    siret : str, optional
        14-digit SIRET (exact match) or 9-digit SIREN (all its establishments).
    name : str, optional
        Words contained in the establishment name (case-insensitive).
    department : str, optional
        Department code, e.g. "75", "2A", "971".
    category : str, optional
        Words contained in the category label, e.g. "Pharmacie", "Centre de Santé".
    limit : int, optional
        Maximum number of rows returned (default 10, max 100).

    Returns
    -------
    dict
        match_count, rows, and for a FINESS list the numbers not found in the register.
    """
    if not FINESS_FILE.exists():
        return {"error": "Référentiel FINESS absent : lancez scripts/telecharger_finess.py"}
    if not any([finess, siret, name, department, category]):
        return {"error": "Précisez au moins un critère (finess, siret, name, department, category)."}
    df = _finess()
    mask = pd.Series(True, index=df.index)
    wanted = []
    if finess:
        wanted = [str(f).strip().replace(" ", "") for f in finess]
        mask &= df.nofinesset.isin(wanted)
    if siret:
        s = siret.replace(" ", "")
        mask &= (df.siret == s) if len(s) == 14 else df.siret.str.startswith(s)
    if name:
        for word in name.upper().split():
            mask &= df._search.str.contains(word, regex=False)
    if department:
        mask &= df.departement == department.strip().upper().zfill(2)
    if category:
        mask &= df.libcategetab.str.contains(category, case=False, regex=False)

    found = df[mask]
    limit = max(1, min(int(limit), 100))
    add_source("data/enrichi/finess_etablissements.csv (FINESS, data.gouv.fr)")
    out = {
        "match_count": int(len(found)),
        "rows": found[list(FIELDS)].rename(columns=FIELDS).head(limit).to_dict(orient="records"),
    }
    if wanted:
        out["not_in_finess"] = sorted(set(wanted) - set(found.nofinesset))
    return out
