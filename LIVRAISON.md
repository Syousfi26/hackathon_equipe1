# Livraison — <nom de l'équipe>

> À remplir avant de poser le tag `livraison` (voir « Livraison » dans le README).
> Le jury lance votre bot **sans votre `.env`** : tout ce qui n'est pas écrit ici ou dans le code n'existera pas.

## Équipe

| Rôle | Nom |
|---|---|
| Manager | |
| Data Scientists | |

## Variables d'environnement nécessaires

Hors LLM et base (imposés par le jury). Les **valeurs** des clés s'envoient en message privé à l'organisation, jamais dans le dépôt.

| Variable | À quoi elle sert | Obligatoire ? |
|---|---|---|
| _ex. `PAPPERS_API_KEY`_ | _serveur MCP Pappers_ | _non : le bot fonctionne sans, moins bien_ |

Réglages de l'agent modifiés (`AGENT_MAX_TURNS`, `MAX_TOOL_OUTPUT_CHARS`…) : mettez la valeur voulue **par défaut dans `src/config.py`**, pas seulement dans `.env`.

## Sources externes et serveurs MCP utilisés

- 

## Données embarquées (`data/enrichi/`)

| Fichier | Source | Date d'extraction |
|---|---|---|
| `finess_etablissements.csv` | data.gouv.fr (FINESS) | |

## Limites connues

- 
