"""Configuration centralisée, lue depuis l'environnement (et `.env`).

Les variables déjà présentes dans l'environnement ont priorité sur `.env` :
c'est ce qui permet à l'organisation d'imposer le modèle et la base d'évaluation.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)


def _path(value: str | Path) -> Path:
    p = Path(value)
    return p if p.is_absolute() else ROOT / p


# --- LLM -------------------------------------------------------------------------
LLM_MODEL = os.environ.get("LLM_MODEL") or "gpt-5.2"
LLM_BASE_URL = os.environ.get("LITELLM_BASE_URL") or None
LLM_API_KEY = (
    os.environ.get("LITELLM_API_KEY") if LLM_BASE_URL else None
) or os.environ.get("OPENAI_API_KEY")

# --- Agent -----------------------------------------------------------------------
# 8 était trop juste pour les questions "mixte" (croisement sinistres -> FINESS ->
# SIRET/SIREN -> Sirene/BODACC), qui ont besoin de plusieurs appels d'outils successifs
# avant de pouvoir écrire la réponse finale.
MAX_TURNS = int(os.environ.get("AGENT_MAX_TURNS") or 14)
MAX_TOOL_OUTPUT_CHARS = int(os.environ.get("MAX_TOOL_OUTPUT_CHARS") or 6000)

# --- Données ---------------------------------------------------------------------
DB_PATH = _path(os.environ.get("QDD_DB_PATH") or "data/qdd.db")
ENRICHED_DIR = ROOT / "data" / "enrichi"

# --- Cache des appels externes -----------------------------------------------------
HTTP_CACHE_MODE = (os.environ.get("HTTP_CACHE_MODE") or "readwrite").lower()
HTTP_CACHE_DIR = _path(os.environ.get("HTTP_CACHE_DIR") or ".cache")

# --- Légifrance (API PISTE, optionnelle) --------------------------------------------
# Inscription gratuite sur https://piste.gouv.fr pour obtenir ces identifiants.
# Si absents, l'outil réglementaire se rabat sur le corpus embarqué local.
LEGIFRANCE_CLIENT_ID = os.environ.get("LEGIFRANCE_CLIENT_ID") or None
LEGIFRANCE_CLIENT_SECRET = os.environ.get("LEGIFRANCE_CLIENT_SECRET") or None
MCP_CONFIG_PATH = ROOT / "mcp_servers.json"
