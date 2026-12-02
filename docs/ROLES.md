# Rôles dans l'équipe

## Manager — produit, données, stratégie

Le manager ne code pas forcément, mais il décide **quoi** construire et **comment on sait que ça marche**.

| Quand | Livrable |
|---|---|
| H+0:30 | **Carte des questions** : à partir de `evaluation/dev_set.jsonl`, quels types de questions viser en priorité (interne / externe / réglementaire / mixte) ? |
| H+1:00 | **Catalogue de sources** : 3 à 6 sources externes retenues (voir `SOURCES_OPENDATA.md`), avec accès, quota et exemple de requête testé. |
| H+1:30 | **Banc d'essai d'équipe** : 15 à 30 questions supplémentaires au format du jeu de dev (`evaluation/equipe_set.jsonl`), avec réponses attendues. C'est votre meilleure arme contre le jeu caché. |
| Toutes les 2 h | **Point d'avancement** : score `eval_local`, régressions, réaffectation des tâches. |
| Fin | **Pitch** (5 min) : architecture, sources, démo, limites connues. |

## Data Scientists — implémentation

Répartition suggérée (à adapter au nombre) :

| Rôle | Périmètre | Fichiers |
|---|---|---|
| DS « données internes » | contrôles complexes, jointures, pièges qualité (NIR, doublons, chronologie) | `src/tools/interne_*.py`, `src/qdd/` |
| DS « OpenData / MCP » | nouvelles sources, cache, normalisation des réponses | `src/tools/<source>.py`, `mcp_servers.json` |
| DS « réglementaire » | corpus embarqué dans `data/enrichi/`, outil de recherche, citations | `src/tools/reglementaire.py` |
| DS « agent & évaluation » | prompt, routage, vérification, latence, intégration Streamlit | `src/agent.py`, `prompts/`, `app.py` |

## Règles de travail en équipe

- **Un fichier d'outils par personne** : la découverte automatique évite les conflits de fusion.
- **Branches courtes**, fusion fréquente sur `main`, et `uv run python tests/smoke_test.py` avant chaque fusion.
- **Toute amélioration se mesure** avec `uv run python -m evaluation.eval_local` (dev + banc d'équipe).
