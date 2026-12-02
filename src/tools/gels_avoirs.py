"""Recherche locale dans le registre national des gels des avoirs (DG Trésor)."""

import json
import re
import unicodedata
from functools import lru_cache

from ..config import ENRICHED_DIR
from ..registry import tool
from ..trace import add_source

FILE = ENRICHED_DIR / "gels_avoirs.json"
SOURCE = "https://gels-avoirs.dgtresor.gouv.fr/ApiPublic/api/v1/publication/derniere-publication-fichier-json"


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


@lru_cache(maxsize=1)
def _data() -> tuple[str, dict[str, list[dict]]]:
    publication = json.loads(FILE.read_text(encoding="utf-8-sig"))["Publications"]
    index: dict[str, list[dict]] = {}
    for record in publication["PublicationDetail"]:
        details = {d["TypeChamp"]: d.get("Valeur", []) for d in record.get("RegistreDetail", [])}
        names = [record.get("Nom", "")]
        names += [f"{v.get('Prenom', '')} {record.get('Nom', '')}" for v in details.get("PRENOM", [])]
        names += [v.get("Alias", "") for v in details.get("ALIAS", [])]
        record["_details"] = details
        for name in names:
            if key := _normalize(name):
                index.setdefault(key, []).append(record)
    return publication["DatePublication"], index


@tool
def search_gels_avoirs(name: str) -> dict:
    """Search a person or entity by full name in the embedded French asset-freeze register.

    Parameters
    ----------
    name : str
        Full name or alias to search.
    """
    if not FILE.exists():
        return {"error": "Registre absent : lancez scripts/telecharger_gels_avoirs.py"}
    publication_date, index = _data()
    key = _normalize(name)
    if not key:
        return {"error": "Nom requis."}
    matches = index.get(key, [])
    if not matches:
        matches = [record for indexed, records in index.items() if key in indexed for record in records]
    results = []
    seen = set()
    for item in matches:
        if item["IdRegistre"] in seen:
            continue
        seen.add(item["IdRegistre"])
        details = item["_details"]
        results.append({
            "id": item.get("IdRegistre"),
            "nature": item.get("Nature"),
            "nom": item.get("Nom"),
            "prenoms": [v.get("Prenom") for v in details.get("PRENOM", [])],
            "motifs": [v.get("Motifs") for v in details.get("MOTIFS", [])],
            "fondements_juridiques": [v.get("FondementJuridiqueLabel") for v in details.get("FONDEMENT_JURIDIQUE", [])],
        })
        if len(results) == 5:
            break
    add_source(f"{SOURCE} (copie locale du {publication_date})")
    return {"publication_date": publication_date, "match_count": len(results), "results": results}
