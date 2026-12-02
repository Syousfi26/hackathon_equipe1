"""Télécharge l'extraction FINESS des établissements et l'embarque dans data/enrichi/.

Source : https://www.data.gouv.fr/datasets/finess-extraction-du-fichier-des-etablissements
(ministère de la Santé, Licence Ouverte). Le fichier brut n'a pas d'en-tête : la
première ligne est « finess;etalab;<version>;<date> », les suivantes sont des
lignes « structureet;... » (32 champs, cf. PDF de description du jeu de données).

    uv run python scripts/telecharger_finess.py
"""

import io
import json
import sys
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "enrichi"
RESOURCE_URL = "https://www.data.gouv.fr/api/1/datasets/r/2ce43ade-8d2c-4d1d-81da-ca06c82abc68"

COLUMNS = [
    "section", "nofinesset", "nofinessej", "rs", "rslongue", "complrs", "compldistrib",
    "numvoie", "typvoie", "voie", "compvoie", "lieuditbp", "commune", "departement",
    "libdepartement", "ligneacheminement", "telephone", "telecopie", "categetab",
    "libcategetab", "categagretab", "libcategagretab", "siret", "codeape", "codemft",
    "libmft", "codesph", "libsph", "dateouv", "dateautor", "datemaj", "numuai",
]
KEEP = [
    "nofinesset", "nofinessej", "rs", "rslongue", "numvoie", "typvoie", "voie",
    "commune", "departement", "libdepartement", "ligneacheminement", "telephone",
    "categetab", "libcategetab", "categagretab", "libcategagretab", "siret", "codeape",
    "codemft", "libmft", "codesph", "libsph", "dateouv", "dateautor", "datemaj",
]


def main() -> None:
    with urllib.request.urlopen(RESOURCE_URL, timeout=120) as resp:
        raw = resp.read().decode("utf-8")
    header, _, body = raw.partition("\n")
    if not header.startswith("finess;"):
        sys.exit(f"Format inattendu : {header[:80]!r}")
    _, _, version, extraction_date = header.strip().split(";")[:4]

    df = pd.read_csv(io.StringIO(body), sep=";", header=None, names=COLUMNS, dtype=str,
                     keep_default_na=False, usecols=range(len(COLUMNS)))
    df = df[df["section"] == "structureet"][KEEP]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "finess_etablissements.csv"
    df.to_csv(out, index=False)
    meta = {
        "source": "https://www.data.gouv.fr/datasets/finess-extraction-du-fichier-des-etablissements",
        "resource_url": RESOURCE_URL,
        "licence": "Licence Ouverte / Etalab",
        "version": version,
        "date_extraction": extraction_date,
        "date_telechargement": date.today().isoformat(),
        "nb_etablissements": len(df),
        "note": "Établissements ouverts uniquement (les fermés sont dans l'historique FINESS).",
    }
    (OUT_DIR / "finess_etablissements.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"{len(df)} établissements -> {out.relative_to(ROOT)} ({out.stat().st_size / 1e6:.1f} Mo)")


if __name__ == "__main__":
    main()
