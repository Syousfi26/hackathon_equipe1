"""Outil BODACC : annonces de procédures collectives d'une entreprise.

Source : https://bodacc-datadila.opendatasoft.com (API Opendatasoft, sans clé).
Interrogé par SIREN (9 premiers chiffres du SIRET).
"""

from __future__ import annotations

import json

from ..cache import get_json
from ..registry import tool
from ..trace import add_source

BODACC_URL = (
    "https://bodacc-datadila.opendatasoft.com/api/explore/v2.1/"
    "catalog/datasets/annonces-commerciales/records"
)


def _one_siren(siren: str) -> dict:
    siren = siren.replace(" ", "")[:9]
    payload = get_json(BODACC_URL, {
        "where": f'registre like "{siren}" and familleavis="collective"',
        "select": "dateparution,familleavis_lib,typeavis_lib,tribunal,jugement",
        "order_by": "dateparution",
        "limit": 10,
    })
    if isinstance(payload, dict) and "error" in payload:
        return {"siren": siren, "error": payload["error"]}

    records = payload.get("results", []) if isinstance(payload, dict) else []
    annonces = []
    nature = None
    for rec in records:
        jugement = rec.get("jugement")
        if isinstance(jugement, str):
            try:
                jugement = json.loads(jugement)
            except ValueError:
                jugement = None
        if isinstance(jugement, dict) and not nature:
            nature = jugement.get("nature") or jugement.get("famille_a_cp")
        annonces.append({
            "date_parution": rec.get("dateparution"),
            "famille": rec.get("familleavis_lib"),
            "type": rec.get("typeavis_lib"),
            "tribunal": rec.get("tribunal"),
            "nature_jugement": (jugement or {}).get("nature") if isinstance(jugement, dict) else None,
        })
    return {
        "siren": siren,
        "procedure_collective": len(annonces) > 0,
        "nb_annonces": len(annonces),
        "annonces": annonces[:5],
    }


@tool
def search_bodacc(siren: list[str] | str) -> dict:
    """
    Look up insolvency / collective proceedings (redressement judiciaire, liquidation
    judiciaire, sauvegarde...) published in the BODACC (official French gazette for
    commercial announcements) for one or more companies. Use it to check whether a
    healthcare provider's company is undergoing a collective proceeding, after
    resolving its SIREN (first 9 digits of the SIRET) via search_finess / search_entreprise.
    Several SIREN numbers can be checked in one call (pass a list) : always prefer this
    to calling the tool once per SIREN.

    Parameters
    ----------
    siren : list[str] or str
        One or more 9-digit SIREN numbers (a 14-digit SIRET is also accepted, only
        the first 9 digits are used).

    Returns
    -------
    dict
        For each requested SIREN: whether a "procedure collective" announcement was
        found, its count, and the most recent announcements (date, type, tribunal).
    """
    sirens = [siren] if isinstance(siren, str) else list(siren)
    add_source("https://bodacc-datadila.opendatasoft.com (BODACC, DILA/Opendatasoft)")
    results = {s: _one_siren(s) for s in sirens}
    collective = sorted(s for s, r in results.items() if r.get("procedure_collective"))
    return {
        "checked": len(sirens),
        "results": results,
        "sirens_avec_procedure_collective": collective,
    }
