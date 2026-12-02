"""Calcul des vérités terrain à partir de la base (champ ``truth_code``).

``truth_code`` est une expression Python évaluée avec :
- ``t``  : un espace de noms contenant chaque table en DataFrame (``t.claims``...) ;
- ``pd`` : pandas ;
- ``x``  : données externes figées, ``x.providers`` = instantané des statuts Sirene /
  BODACC des prestataires FINESS référencés dans ``claims.provider_finess``
  (fichier ``<nom de la base>_providers.csv``, cherché à côté de la base puis dans
  ``evaluation/ref/``).

Le jeu caché est recalculé ainsi sur la base d'évaluation : coder une réponse
en dur ne sert à rien.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pandas as pd


def load_tables(db_path: str | Path) -> SimpleNamespace:
    with sqlite3.connect(db_path) as conn:
        names = pd.read_sql_query("SELECT name FROM sqlite_master WHERE type='table'", conn)["name"]
        return SimpleNamespace(**{n: pd.read_sql_query(f'SELECT * FROM "{n}"', conn) for n in names})


REF_DIR = Path(__file__).resolve().parent / "ref"


def find_providers_snapshot(db_path: str | Path) -> Path | None:
    name = f"{Path(db_path).stem}_providers.csv"
    for candidate in (Path(db_path).with_name(name), REF_DIR / name):
        if candidate.exists():
            return candidate
    return None


def load_external(db_path: str | Path, providers_path: str | Path | None = None) -> SimpleNamespace:
    path = Path(providers_path) if providers_path else find_providers_snapshot(db_path)
    if path is None:
        return SimpleNamespace()
    providers = pd.read_csv(path, dtype=str, keep_default_na=False)
    for c in ("in_finess", "sirene_trouve", "bodacc_collective", "bodacc_nb_annonces"):
        providers[c] = pd.to_numeric(providers[c], errors="coerce").fillna(0).astype(int)
    providers = providers.replace({"": None})
    return SimpleNamespace(providers=providers)


def _plain(value):
    if hasattr(value, "item"):  # numpy scalar
        return value.item()
    if isinstance(value, (list, tuple, set, pd.Series, pd.Index)):
        return [_plain(v) for v in sorted(value)]
    return value


def compute_truths(
    questions: list[dict], db_path: str | Path, providers_path: str | Path | None = None
) -> list[dict]:
    tables = load_tables(db_path)
    external = load_external(db_path, providers_path)
    out = []
    for q in questions:
        q = dict(q)
        if q.get("truth_code"):
            q["truth"] = _plain(eval(q["truth_code"], {"t": tables, "x": external, "pd": pd}))  # noqa: S307 (code de confiance)
            # Les références / barèmes peuvent citer la vérité : "{truth} sinistre(s)".
            if "reference" in q:
                q["reference"] = q["reference"].replace("{truth}", str(q["truth"]))
            if "rubric" in q:
                q["rubric"] = [p.replace("{truth}", str(q["truth"])) for p in q["rubric"]]
        out.append(q)
    return out
