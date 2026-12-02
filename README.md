# Hackathon — Le meilleur chatbot de conformité

Votre mission : construire le chatbot qui répond le mieux à des **questions de conformité avancées** pour une mutuelle, en combinant :

- les **données internes** (base `data/qdd.db` : assurés, contrats, sinistres, justificatifs, alertes, règles métier) et les contrôles qualité/conformité déjà écrits (projet QDD) ;
- des **sources externes** : API publiques (OpenData), serveurs **MCP**, données enrichies embarquées dans `data/enrichi/` ;
- la **connaissance réglementaire** (RGPD, LCB-FT, Code de la mutualité / des assurances…).

À la fin, chaque chatbot est noté automatiquement sur un **jeu de questions caché**.

## Démarrage (10 min)

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh   # si uv absent
uv sync
cp .env.example .env                               # renseignez la clé LLM fournie
uv run python tests/smoke_test.py                  # vérifie le kit (sans clé)
uv run streamlit run app.py                        # interface de chat
uv run python team_bot.py "Combien de contrats résiliés ont encore un prélèvement actif ?"
uv run python -m evaluation.eval_local --no-judge  # score sur le jeu de dev
```

## Règles

1. **Contrat d'interface.** L'évaluation appelle `team_bot.answer(question)` (sans historique). Ne changez ni le fichier, ni la signature, ni le format de retour (`src/contract.py`). Tout le reste est libre.
2. **Modèle imposé.** Tous les appels LLM passent par `src/llm.py`, modèle fixé par `LLM_MODEL`. Pas d'autre LLM, pas d'appel direct à un autre fournisseur. On évalue votre système, pas votre modèle.
3. **Base d'évaluation différente.** La notation se fait sur une **autre base** (même schéma, autres valeurs, autres identifiants). Lisez toujours la base via `src.config.DB_PATH` / la mémoire. Une réponse codée en dur sera fausse.
4. **Réponse courte.** Terminez par `Réponse courte: <valeur>` (géré par l'agent fourni) : c'est ce qui est noté automatiquement pour les questions factuelles.
5. **Mieux vaut s'abstenir qu'inventer.** Une réponse fausse coûte **-0,25**, une abstention **0**, une bonne réponse **1**. Certaines questions n'ont pas de réponse dans les données : il faut le dire.
6. **Temps de réponse.** 180 s maximum par question, au-delà la question vaut 0.
7. **Données.** Données synthétiques uniquement. Aucune donnée réelle d'adhérent. Pas de secrets dans le dépôt (`.env` est ignoré par git).
8. **MCP.** Seulement des serveurs publics officiels ou validés par l'organisation : un serveur MCP exécute du code et voit vos requêtes.

## Architecture

```
team_bot.py              ← POINT D'ENTRÉE ÉVALUÉ (answer)
LIVRAISON.md             ← à remplir avant de livrer (voir « Livraison »)
app.py                   ← interface Streamlit
mcp_servers.json         ← serveurs MCP branchés automatiquement
prompts/system.md        ← prompt système
src/
  agent.py               ← boucle d'appel d'outils (à améliorer !)
  registry.py            ← registre d'outils (@tool, découverte automatique)
  mcp_bridge.py          ← outils MCP → outils de l'agent
  cache.py               ← cache disque des appels HTTP/MCP (get_json)
  llm.py                 ← client LLM unique (modèle imposé)
  contract.py            ← format de réponse (NE PAS MODIFIER)
  trace.py               ← sources / outils / tokens de chaque réponse
  qdd/                   ← bibliothèque QDD : données, contrôles qualité et conformité
  tools/
    qdd.py               ← outils internes (16)
    entreprises.py       ← exemple OpenData : annuaire des entreprises
    finess.py            ← référentiel FINESS embarqué (établissements de santé)
    _exemple_outil.py    ← modèle à copier
data/qdd.db              ← base de développement
data/enrichi/            ← vos données embarquées (référentiels, textes, extraits OpenData…)
  finess_etablissements.csv ← FINESS (data.gouv.fr), voir scripts/telecharger_finess.py
scripts/                 ← utilitaires (mise à jour des données embarquées)
evaluation/
  dev_set.jsonl          ← 26 questions publiques, même forme que le jeu caché
  ref/                   ← instantané des statuts externes des prestataires (vérité du jeu de dev)
  eval_local.py          ← votre banc d'essai
  run_questions.py       ← script lancé par le jury (NE PAS MODIFIER)
  scoring.py             ← barème (identique à celui du jury)
```

## Ajouter un outil

```bash
cp src/tools/_exemple_outil.py src/tools/lcbft_gels.py   # un fichier par personne/thème
```

```python
from ..cache import get_json
from ..registry import tool

@tool
def rechercher_gel_avoirs(nom: str) -> dict:
    """
    Search the French national asset-freeze register (DG Trésor) for a person
    or entity. Use it for any AML/CFT (LCB-FT) or sanctions screening question.

    Parameters
    ----------
    nom : str
        Last name or entity name.
    """
    ...
```

Le fichier est découvert au démarrage : rien d'autre à faire. **La docstring et les annotations sont tout ce que le LLM voit** : dites quand utiliser l'outil, et ce qu'il ne sait pas faire. Un fichier qui plante à l'import est ignoré, avec une alerte dans la barre latérale de Streamlit.

**Ajouter un serveur MCP** : une entrée dans `mcp_servers.json`. Ses outils apparaissent sous le nom `mcp_<serveur>_<outil>`. Filtrez avec `include` : 50 outils noient le LLM.

## Notation

| Type | Exemple | Notation |
|---|---|---|
| `number` | « Combien de contrats… ? » | réponse courte comparée à la vérité recalculée sur la base d'évaluation |
| `ids` | « Quels sinistres… ? » | F1 sur les identifiants trouvés |
| `text` | « Quel est le SIREN… ? » | présence d'une formulation acceptée |
| `judge` | questions réglementaires ou mixtes | LLM juge avec un barème de points attendus |
| `abstain` | question sans réponse possible | il faut dire qu'on ne sait pas |

Catégories : `interne`, `externe` (OpenData/MCP), `reglementaire`, `mixte`. Le jeu caché a la même répartition que le jeu de dev, mais d'autres questions (seuils, filtres, combinaisons, entités différentes).

Le score automatique combine **quatre critères**, chacun noté par rapport à la meilleure équipe :

| Critère | Mesure | Poids |
|---|---|---|
| 🎯 Performance | justesse des réponses (barème ci-dessus) | 70 |
| 💰 Efficience | coût moyen par question (tokens × prix du modèle, entrée et sortie) | 10 |
| ⏱️ Rapidité | latence médiane par question | 10 |
| 🌱 Sobriété | tokens moyens par question | 10 |

Les trois derniers critères sont multipliés par votre performance relative : être rapide et sobre ne rapporte que si les réponses sont justes. La consommation est **mesurée par le jury** à chaque appel LLM, pas lue dans votre champ `usage`. Le score automatique compte pour **70 %** de la note finale, la démo et le pitch pour **30 %**.

`eval_local` affiche déjà la latence moyenne et les tokens totaux : suivez-les en même temps que le score.

## Livraison

**Ce qui est évalué** : le commit de votre dépôt git portant le tag `livraison`, posé **avant l'heure limite**. Rien d'autre : ni votre machine, ni votre `.env`, ni votre cache.

```bash
# 1. Vérifier, sans clé, que le kit tourne toujours
uv run python tests/smoke_test.py
# 2. Remplir LIVRAISON.md (variables nécessaires, sources, limites), puis committer
git add -A && git commit -m "Livraison"
# 3. Poser le tag et pousser
git tag livraison && git push origin main --tags
```

Pour corriger après coup (avant l'heure limite) : `git tag -f livraison && git push -f origin livraison`.

Le dépôt doit être accessible en lecture par l'organisation. À vérifier avant de livrer :

- tout ce dont le bot a besoin est **committé** : `uv.lock`, `data/enrichi/`, `prompts/`, `mcp_servers.json` ;
- aucun secret dans le dépôt : les clés optionnelles (Pappers…) s'envoient en privé à l'organisation, et sont déclarées dans `LIVRAISON.md` ;
- vos réglages (`AGENT_MAX_TURNS`…) sont des valeurs par défaut dans `src/config.py` : votre `.env` n'est pas utilisé ;
- les fichiers protégés (`src/contract.py`, `src/llm.py`, `evaluation/run_questions.py`, `evaluation/scoring.py`, `evaluation/truth.py`) sont **remplacés** par ceux du kit avant l'exécution : ne comptez sur aucune modification de ces fichiers.

Conditions d'exécution : machine du jury, cache vierge, base d'évaluation, modèle imposé, questions posées une par une sans historique, 180 s maximum par question.

## Pistes d'amélioration

- **Prompt et routage** : classer la question (interne / externe / réglementaire) avant de choisir les outils.
- **Vérification** : faire recompter les chiffres par un second appel d'outil avant de répondre.
- **Corpus réglementaire embarqué** (RGPD, CMF, Code de la mutualité…) + outil de recherche, plutôt que la mémoire du modèle.
- **Nouvelles sources** : voir `docs/SOURCES_OPENDATA.md`.
- **Moins d'outils mais meilleurs** : des docstrings précises battent un catalogue de 40 outils vagues.
- **Prestataires de santé** : `claims.provider_finess` référence de vrais établissements (FINESS). Croisez FINESS → SIRET → Sirene (fermé ?) → BODACC (procédure collective ?). Une question peut concerner des dizaines de prestataires : un outil qui fait la jointure et parallélise les appels vaut mieux que 50 appels d'outils successifs.
- **Pièges** : NIR corses (2A/2B), homonymes d'entreprises, FINESS pas à jour (établissement « ouvert » mais SIRET fermé), numéros FINESS inexistants, questions sans données…

Rôles et organisation : `docs/ROLES.md`.

**Guide pas à pas** (sinistres × prestataires de santé : FINESS, Sirene, BODACC, MCP) : `docs/GUIDE_PAS_A_PAS.md`. Conçu pour démarrer même avec peu d'expérience en Python.
