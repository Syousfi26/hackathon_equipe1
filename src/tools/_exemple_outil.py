"""MODÈLE D'OUTIL — copiez ce fichier sous un nom sans « _ » initial pour l'activer.

    cp src/tools/_exemple_outil.py src/tools/mon_theme.py

Règles d'or :
- La docstring EST le mode d'emploi du LLM : dites ce que fait l'outil, QUAND
  l'utiliser, et ce qu'il ne sait PAS faire.
- Annotez chaque paramètre (str, int, float, bool, list[str], X | None...).
- Renvoyez un dict JSON-sérialisable, compact (le LLM paie chaque caractère).
- En cas d'échec, renvoyez {"error": "..."} plutôt que de lever une exception.
- Appels HTTP : passez par src.cache.get_json (cache + source tracée).
- Données embarquées : déposez-les dans data/enrichi/ et lisez-les via
  src.config.ENRICHED_DIR (jamais de chemin absolu).
"""

import pandas as pd

from ..cache import get_json  # noqa: F401  (exemple)
from ..config import ENRICHED_DIR
from ..registry import tool
from ..trace import add_source


@tool
def exemple_recherche_referentiel(terme: str, limite: int = 5) -> dict:
    """
    Search a locally embedded reference file (data/enrichi/referentiel.csv)
    for rows containing a term. Use it when ... (décrivez le cas d'usage).

    Parameters
    ----------
    terme : str
        Term to look for (case-insensitive).
    limite : int, optional
        Maximum number of rows returned (default 5).

    Returns
    -------
    dict
        Matching rows.
    """
    path = ENRICHED_DIR / "referentiel.csv"
    if not path.exists():
        return {"error": f"Fichier absent : {path.name}"}
    df = pd.read_csv(path, dtype=str)
    mask = df.apply(lambda col: col.str.contains(terme, case=False, na=False)).any(axis=1)
    add_source(f"data/enrichi/{path.name}")
    return {"match_count": int(mask.sum()), "rows": df[mask].head(limite).to_dict(orient="records")}
