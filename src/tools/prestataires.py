"""Contrôle des prestataires de santé des sinistres : outil « métier » qui fait en
une seule fois tout le croisement claims -> FINESS -> Sirene -> BODACC, pour les
questions portant sur TOUS les prestataires d'un type de sinistre (D23, D24, D25),
plutôt que de forcer le LLM à appeler les outils unitaires des dizaines de fois
(ce qui épuise le budget de tours de l'agent).
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from ..memory import MEMORY
from ..registry import tool
from ..trace import add_source
from .bodacc import _one_siren
from .entreprises import _one_query
from .finess import _finess, FIELDS


def _finess_lookup(numbers: list[str]) -> tuple[dict[str, dict], list[str]]:
    """Retourne {finess: ligne du référentiel} et la liste des numéros absents."""
    if not numbers:
        return {}, []
    df = _finess()
    wanted = sorted(set(numbers))
    found = df[df.nofinesset.isin(wanted)]
    rows = {
        row["nofinesset"]: {FIELDS[k]: row[k] for k in FIELDS}
        for row in found.to_dict(orient="records")
    }
    missing = sorted(set(wanted) - set(rows))
    return rows, missing


def _sirene_lookup(sirets: list[str]) -> dict[str, dict]:
    """Interroge Sirene pour chaque SIRET, en parallèle mais en respectant le débit
    (~7 req/s) et avec une nouvelle tentative en cas d'erreur (429, réseau)."""
    sirets = sorted(set(s for s in sirets if s))
    results: dict[str, dict] = {}

    def fetch(siret: str) -> tuple[str, dict]:
        payload = _one_query(siret, page_size=1)
        return siret, payload

    for attempt in range(2):
        todo = [s for s in sirets if s not in results or "error" in results[s]]
        if not todo:
            break
        with ThreadPoolExecutor(max_workers=5) as pool:
            for siret, payload in pool.map(fetch, todo):
                results[siret] = payload
        if attempt == 0 and any("error" in r for r in results.values()):
            time.sleep(1.5)  # repli en cas de 429 avant de réessayer les échecs
    return results


@tool
def check_claim_providers(claim_type: str | None = None, claim_status: str | None = None) -> dict:
    """
    Check, IN ONE CALL, ALL healthcare providers (FINESS numbers) cited in the
    `claims` table (optionally filtered by claim_type and/or claim_status): resolves
    each distinct provider_finess to its FINESS register entry, then to its SIRET's
    status in Sirene (open/closed, closing date), and to BODACC collective
    proceedings (insolvency) for its SIREN. Use this tool instead of calling
    search_finess / search_entreprise / search_bodacc once per provider when a
    question concerns ALL providers of a claim category (e.g. "how many claims were
    paid to a provider whose SIRET was already closed", "which FINESS numbers don't
    exist in the register", "which providers have a collective proceeding at BODACC").

    Parameters
    ----------
    claim_type : str, optional
        Exact value of claims.claim_type to filter on (e.g. "Dental", "Hospitalization").
    claim_status : str, optional
        Exact value of claims.claim_status to filter on (e.g. "Approved").

    Returns
    -------
    dict
        - claims_checked: number of claims considered (with a provider_finess).
        - distinct_providers: number of distinct FINESS numbers among them.
        - finess_not_found: FINESS numbers absent from the FINESS register.
        - closed_before_claim: claim_id/provider_finess/claim_date/date_fermeture for
          claims paid to a provider whose Sirene establishment was already closed on
          the claim date (sorted ascending, so you can compare safely as text
          "YYYY-MM-DD").
          count_closed_before_claim is the pre-computed number of such claims.
        - bodacc_collective: FINESS numbers (among the checked providers) whose
          SIREN has a "procédure collective" published at BODACC.
        - lookup_errors: SIRET/SIREN for which Sirene or BODACC returned an error
          (network/rate-limit) : the result is INCOMPLETE for these, say so.
    """
    claims: pd.DataFrame = MEMORY.get("claims")
    df = claims[claims.provider_finess.notna()]
    if claim_type is not None:
        df = df[df.claim_type == claim_type]
    if claim_status is not None:
        df = df[df.claim_status == claim_status]

    add_source("data/enrichi/finess_etablissements.csv (FINESS, data.gouv.fr)")

    distinct = sorted(df.provider_finess.unique().tolist())
    finess_rows, missing = _finess_lookup(distinct)

    siret_to_finess: dict[str, list[str]] = {}
    for f, row in finess_rows.items():
        siret = row.get("siret")
        if siret:
            siret_to_finess.setdefault(siret, []).append(f)

    sirene = _sirene_lookup(list(siret_to_finess))
    lookup_errors = []

    siret_date_fermeture: dict[str, str | None] = {}
    siret_siren: dict[str, str | None] = {}
    for siret, payload in sirene.items():
        if "error" in payload:
            lookup_errors.append(siret)
            continue
        results = payload.get("results") or []
        if not results:
            continue
        item = results[0]
        etab = item.get("etablissement_recherche") or {}
        siret_date_fermeture[siret] = etab.get("date_fermeture") or item.get("date_fermeture")
        siret_siren[siret] = item.get("siren")

    # Procédures collectives BODACC (par SIREN)
    sirens = sorted(set(s for s in siret_siren.values() if s))
    bodacc_results = {}
    if sirens:
        add_source("https://bodacc-datadila.opendatasoft.com (BODACC, DILA/Opendatasoft)")
        with ThreadPoolExecutor(max_workers=5) as pool:
            for siren, res in zip(sirens, pool.map(_one_siren, sirens)):
                bodacc_results[siren] = res
    collective_sirens = {s for s, r in bodacc_results.items() if r.get("procedure_collective")}
    bodacc_collective = sorted(
        f for siret, fs in siret_to_finess.items() for f in fs
        if siret_siren.get(siret) in collective_sirens
    )

    closed_before_claim = []
    for _, row in df.iterrows():
        finess = row.provider_finess
        fr = finess_rows.get(finess)
        if not fr:
            continue
        siret = fr.get("siret")
        date_fermeture = siret_date_fermeture.get(siret) if siret else None
        if date_fermeture and str(row.claim_date) > str(date_fermeture):
            closed_before_claim.append({
                "claim_id": row.claim_id,
                "provider_finess": finess,
                "claim_date": row.claim_date,
                "date_fermeture": date_fermeture,
            })

    return {
        "claims_checked": int(len(df)),
        "distinct_providers": len(distinct),
        "finess_not_found": missing,
        "count_closed_before_claim": len(closed_before_claim),
        "closed_before_claim": closed_before_claim[:30],
        "bodacc_collective": bodacc_collective,
        "lookup_errors": lookup_errors,
    }
