"""Contrôle du numéro de sécurité sociale (NIR) des assurés.

Les contrôles génériques de ``src/qdd/checks.py`` (regex, longueur, valeurs
autorisées) ne suffisent pas pour valider un NIR : la clé de contrôle se
calcule avec un modulo 97 sur les 13 premiers chiffres, et les départements
corses (2A, 2B) doivent être substitués (19, 18) avant le calcul plutôt que
d'être rejetés par une simple regex numérique. C'est un piège qualité classique
(cf. question D07 du jeu de dev) : une regex naïve ``^\\d{15}$`` signale à tort
tous les NIR corses comme invalides.
"""

import pandas as pd

from ..memory import MEMORY
from ..registry import tool


def _nir_control_key_valid(nir: str) -> bool | None:
    """Return True/False if the NIR control key is valid, or None if unparsable.

    The NIR is 15 digits: 13 digits of identity + 2-digit control key.
    Corsican department codes 2A/2B are replaced by 19/18 respectively before
    computing the control key (standard CNAV rule).
    """
    if not isinstance(nir, str):
        return None
    nir = nir.strip().replace(" ", "")
    if len(nir) != 15:
        return None

    body, key = nir[:13], nir[13:]
    body_numeric = body.replace("2A", "19").replace("2a", "19").replace("2B", "18").replace("2b", "18")

    if not body_numeric.isdigit() or not key.isdigit():
        return None

    expected_key = 97 - (int(body_numeric) % 97)
    return expected_key == int(key)


@tool
def check_nir_validity(name: str = "insured_persons", field: str = "social_security_number") -> dict:
    """
    Validate the control key of French social security numbers (NIR), handling
    the Corsica department exception (department codes 2A/2B are mapped to 19/18
    before the modulo-97 control-key computation, per the official CNAV rule).

    Use this instead of a generic regex/length check: a naive numeric regex
    wrongly flags every Corsican NIR (containing "2A"/"2B") as invalid. This
    tool reproduces the real algorithm so Corsican NIRs are correctly accepted
    when their control key is otherwise valid.

    Parameters
    ----------
    name : str, optional
        Name of the DataFrame in memory holding the NIR column (default
        "insured_persons").
    field : str, optional
        Column holding the 15-character NIR (default "social_security_number").

    Returns
    -------
    dict
        Count and rate of NIRs with an invalid or unparsable control key, plus
        example identifiers (uses an "id" or "*_id" column if present).
    """
    df: pd.DataFrame | None = MEMORY.get(name)
    if df is None:
        return {
            "field": field,
            "error": f"DataFrame '{name}' not found in memory. Available DataFrames: {list(MEMORY.list_objects())}",
        }
    if field not in df.columns:
        return {
            "field": field,
            "error": f"Unknown column '{field}'. Available columns: {list(df.columns)}",
        }

    validity = df[field].map(_nir_control_key_valid)
    invalid_mask = validity != True  # noqa: E712 - explicit False/None handling

    unparsable_mask = validity.isna()
    invalid_count = int(invalid_mask.sum())
    unparsable_count = int(unparsable_mask.sum())

    id_col = "id" if "id" in df.columns else next((c for c in df.columns if c.endswith("_id")), None)
    example_ids = []
    if id_col and invalid_count > 0:
        example_ids = df.loc[invalid_mask, id_col].head(5).astype(str).tolist()

    return {
        "field": field,
        "total_rows": int(len(df)),
        "invalid_control_key_count": invalid_count,
        "invalid_control_key_rate": float(invalid_count / len(df)) if len(df) else 0.0,
        "unparsable_count": unparsable_count,
        "example_ids": example_ids,
        "note": "Les codes départements corses 2A/2B sont substitués par 19/18 avant le calcul de la clé (modulo 97) ; ils ne sont pas comptés comme invalides si leur clé est correcte.",
    }
