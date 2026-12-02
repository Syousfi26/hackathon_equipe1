# Guide pas à pas : sinistres × prestataires de santé (FINESS, Sirene, BODACC, MCP)

Ce guide vous accompagne pour construire, étape par étape, la partie du chatbot qui **croise les sinistres de la mutuelle avec de vraies données publiques**. Il ne donne pas les réponses : il vous donne la méthode, des squelettes de code à compléter et des indices.

Les questions concernées du jeu de dev sont **D22 à D26**.

**Niveau Python attendu :** savoir lancer une commande et modifier un fichier. Chaque bout de code est expliqué, et un aide-mémoire pandas se trouve à la fin.

**Durée indicative :** 3 à 4 heures pour tout faire. Les étapes 1 à 4 suffisent déjà à gagner des points.

---

## Étape 0 : comprendre le cas d'usage (15 min, sans coder)

La mutuelle dispose de ses **données internes** (base `data/qdd.db`, fictive) : adhérents, contrats et sinistres. Certains sinistres de santé indiquent quel **établissement** a soigné l'adhérent, par son numéro FINESS : colonne `provider_finess` de la table `claims`.

Ce numéro FINESS est **réel**. Il permet de remonter vers des sources publiques :

```
claims.provider_finess ──► FINESS (fichier local) ──► SIRET ──► Sirene : l'établissement est-il ouvert ou fermé ?
                                                        └─ SIREN ──► BODACC : faillite, redressement, liquidation ?
                           FINESS ──► Annuaire Santé (RPPS, via MCP) : quels professionnels y exercent ?
```

| Source | Ce que c'est | Comment y accéder dans le kit |
|---|---|---|
| **FINESS** | répertoire officiel des établissements de santé | outil `search_finess` (déjà prêt) |
| **Sirene** | registre des entreprises (INSEE) | outil `search_entreprise` (déjà prêt) |
| **BODACC** | journal officiel des annonces : procédures collectives… | **à construire vous-mêmes** (étape 5) |
| **RPPS** | annuaire des professionnels de santé | serveur MCP data.gouv (déjà branché) |

**Pourquoi c'est un sujet de conformité ?** Payer un prestataire qui n'existe pas, qui a fermé ou qui est en liquidation, c'est un risque de fraude, d'erreur de paiement ou de contrepartie.

✅ **À faire en équipe :** lisez les questions D22 à D26 dans `evaluation/dev_set.jsonl`. Pour chacune, notez sur papier quelles sources du schéma ci-dessus sont nécessaires.

---

## Étape 1 : faire tourner le bot (15 min)

```bash
uv sync
uv run streamlit run app.py
```

Dans l'interface, posez une question simple :

> Quel est l'établissement dont le numéro FINESS est 010000024 ?

Sous la réponse, ouvrez le bloc **« N outil(s) · N source(s) »**. Vous y voyez **quels outils le bot a appelés** et ce qu'ils ont renvoyé. C'est votre principal moyen de comprendre ce que fait le bot.

✅ **Vérifiez :** le bot a-t-il appelé `search_finess` ? Si non, pourquoi à votre avis ?

---

## Étape 2 : explorer les données vous-mêmes (30 min)

Avant d'améliorer le bot, regardez les données de vos propres yeux. Créez un fichier `explorer.py` à la racine du kit :

```python
import sqlite3
import pandas as pd

conn = sqlite3.connect("data/qdd.db")
claims = pd.read_sql_query("SELECT * FROM claims", conn)

print(claims.columns.tolist())                       # liste des colonnes
print(claims[["claim_id", "claim_type", "claim_date", "provider_finess"]].head(10))
```

Lancez-le :

```bash
uv run python explorer.py
```

✅ **Questions à vous poser** (ajoutez une ligne de code par question dans `explorer.py`) :

1. Combien de sinistres ont un `provider_finess` renseigné ? *Indice : `.notna().sum()`*
2. Pour quels types de sinistre (`claim_type`) le prestataire est-il renseigné ? Lesquels n'en ont jamais ? *Indice : `groupby`*
3. Combien de **numéros FINESS différents** apparaissent ? *Indice : `.nunique()`*
4. Sous quelle forme sont les dates (`claim_date`) ? Du texte ? Quel format ?

> 💡 Le point 3 est important : il vous dit combien de prestataires il faudrait vérifier un par un. Gardez ce chiffre en tête pour l'étape 6.

---

## Étape 3 : utiliser le référentiel FINESS (20 min)

L'outil `search_finess` existe déjà (`src/tools/finess.py`). Vous pouvez l'appeler **sans passer par le bot**, ce qui est bien plus rapide pour tester :

```bash
uv run python -c "from src.tools.finess import search_finess; print(search_finess(finess=['010000024']))"
```

✅ **Essayez :**
- de chercher **plusieurs** numéros FINESS en une fois (c'est une liste) ;
- de chercher un numéro qui n'existe pas, par exemple `999999999`. Que renvoie l'outil ? Repérez le champ qui le signale ;
- de chercher par nom (`name="clinique"`) et département (`department="69"`).

> ⚠️ **À savoir sur FINESS :** le fichier ne contient que les établissements **déclarés ouverts**, et il n'est **pas toujours à jour**. Un établissement « ouvert » dans FINESS peut très bien être fermé en réalité. Comment le vérifier ? C'est l'étape suivante.

---

## Étape 4 : vérifier un établissement dans Sirene (30 min)

Le SIRET trouvé dans FINESS permet d'interroger Sirene avec l'outil `search_entreprise` :

```bash
uv run python -c "from src.tools.entreprises import search_entreprise; import json; print(json.dumps(search_entreprise('26010004500012'), indent=2, ensure_ascii=False))"
```

Lisez attentivement la réponse. Elle contient **deux états administratifs différents** :
- `etat_administratif`, au premier niveau, est l'état de **l'entreprise** (l'unité légale, identifiée par le SIREN) ;
- `etablissement_recherche.etat_administratif` est l'état de **l'établissement** précis (identifié par le SIRET) : `A` = actif, `F` = fermé, avec une `date_fermeture`.

✅ **Réfléchissez :** une association peut gérer dix centres de santé. Si l'un d'eux ferme, quel état change ? Celui de l'association, celui du centre, ou les deux ? Lequel compte pour savoir si **ce** prestataire existe encore ?

✅ **Testez dans le chat** la question D22. Le bot donne-t-il la bonne réponse ? Si non, regardez les outils appelés et cherchez **à quelle étape** le raisonnement déraille.

> 💡 **Améliorer sans coder :** la docstring d'un outil (le texte entre `"""` sous `def`) est **tout ce que le LLM sait de l'outil**. Si le bot l'utilise mal, préciser la docstring suffit souvent. Il en va de même pour le prompt système, dans `prompts/system.md`.

---

## Étape 5 : créer votre premier outil, une recherche au BODACC (45 min)

Le BODACC publie les procédures collectives (sauvegarde, redressement, liquidation). L'API est publique et sans clé. Il faut interroger le BODACC par **SIREN** (les 9 premiers chiffres du SIRET).

**1. Créez le fichier** `src/tools/bodacc.py` (il sera détecté automatiquement au démarrage) :

```python
"""Outil BODACC : annonces de procédures collectives d'une entreprise."""

import json

from ..cache import get_json
from ..registry import tool

BODACC_URL = (
    "https://bodacc-datadila.opendatasoft.com/api/explore/v2.1/"
    "catalog/datasets/annonces-commerciales/exports/json"
)


@tool
def search_bodacc(siren: str) -> dict:
    """
    TODO : décrivez ici, EN ANGLAIS de préférence, ce que fait l'outil, QUAND
    l'utiliser, ce qu'il attend (un SIREN à 9 chiffres) et ce qu'il ne sait pas faire.
    C'est ce texte que lit le LLM pour décider d'appeler l'outil.

    Parameters
    ----------
    siren : str
        TODO
    """
    siren = siren.replace(" ", "")[:9]  # accepte "520 170 366" ou un SIRET

    annonces = get_json(BODACC_URL, {
        "where": f'registre like "{siren}" and familleavis="collective"',
        "select": "dateparution,familleavis_lib,tribunal,jugement",
        "order_by": "dateparution",
        "limit": -1,
    })
    if isinstance(annonces, dict) and "error" in annonces:
        return annonces  # erreur réseau : on la renvoie telle quelle

    # TODO 1 : `annonces` est une LISTE de dictionnaires. Affichez-en un pour voir
    #          à quoi il ressemble (print(annonces[0])).
    # TODO 2 : le champ "jugement" est un TEXTE au format JSON. Transformez-le en
    #          dictionnaire avec json.loads(...) pour en extraire la "nature" et la "date".
    # TODO 3 : renvoyez un dictionnaire COMPACT : le nombre d'annonces et, pour les
    #          plus récentes seulement, date de parution, nature, tribunal.
    #          (Le LLM « paie » chaque caractère : ne renvoyez pas tout.)
    return {"siren": siren, "nb_annonces": len(annonces)}
```

**2. Testez sans le bot.** Le SIREN `520170366` est un exemple d'entreprise ayant des annonces :

```bash
uv run python -c "from src.tools.bodacc import search_bodacc; print(search_bodacc('520170366'))"
```

**3. Testez avec le bot** dans Streamlit, en demandant si une entreprise de votre choix a une procédure collective. L'outil est-il appelé ?

**4. Vérifiez que rien n'est cassé :**

```bash
uv run python tests/smoke_test.py
```

> 💡 **Le cache.** `get_json` enregistre chaque réponse sur le disque (dossier `.cache/`). Le deuxième appel identique est instantané et ne sollicite plus l'API. Passez toujours par `get_json` pour vos appels HTTP.

---

## Étape 6 : passer à l'échelle avec un outil « métier » (1 h 30, l'étape clé)

Relisez D23 et D25. Elles portent sur **tous** les prestataires d'un type de sinistre, pas sur un seul. Souvenez-vous du nombre trouvé à l'étape 2.

**Le problème :** le bot a un nombre de tours limité (`AGENT_MAX_TURNS`, 8 par défaut) et **180 secondes** par question. Il ne peut pas appeler `search_entreprise` 40 fois de suite.

**La solution :** **un seul outil** qui fait toute la chaîne en Python et ne renvoie au LLM que le résultat final.

Créez `src/tools/prestataires.py`. Voici le plan, à vous de remplir les étapes :

```python
"""Contrôle des prestataires de santé des sinistres."""

from ..memory import MEMORY
from ..registry import tool
from .entreprises import search_entreprise
from .finess import search_finess


@tool
def check_claim_providers(claim_type: str | None = None, claim_status: str | None = None) -> dict:
    """
    TODO : docstring. Dites au LLM que cet outil vérifie EN UNE FOIS tous les
    prestataires des sinistres filtrés, et ce qu'il renvoie.
    """
    # Les tables de la base sont déjà chargées en mémoire par l'agent :
    claims = MEMORY.get("claims")

    # ÉTAPE A : filtrer les sinistres (claim_type, claim_status si fournis)
    #           et garder ceux qui ont un provider_finess.
    # TODO

    # ÉTAPE B : obtenir la liste des numéros FINESS DIFFÉRENTS.
    # TODO

    # ÉTAPE C : retrouver le SIRET de chacun avec search_finess (en un seul appel ?).
    #           Que faire des numéros introuvables ?
    # TODO

    # ÉTAPE D : pour chaque SIRET, interroger Sirene avec search_entreprise et
    #           récupérer l'état de l'ÉTABLISSEMENT et sa date de fermeture (cf. étape 4).
    # TODO

    # ÉTAPE E : pour chaque prestataire fermé, compter les sinistres dont la date
    #           est APRÈS la date de fermeture.
    # TODO

    # ÉTAPE F : renvoyer un résumé COMPACT (totaux + liste des cas suspects).
    return {}
```

**Testez chaque étape au fur et à mesure.** Ne codez pas tout d'un coup. Pour tester sans le bot, chargez d'abord la base en mémoire :

```bash
uv run python -c "
from src.qdd.data import load_database
from src.tools.prestataires import check_claim_providers
load_database('data/qdd.db')
print(check_claim_providers(claim_type='Dental'))
"
```

> 💡 **Indice dates :** les dates sont du texte au format `AAAA-MM-JJ`. Dans ce format, comparer deux textes avec `>` revient à comparer les dates : `"2024-03-01" > "2023-12-31"` vaut `True`.

> 💡 **Indice débit :** l'API Sirene accepte environ **7 requêtes par seconde**. Au-delà, elle répond `HTTP 429` et votre outil reçoit une **erreur**, pas un résultat. Si vous l'ignorez, il manquera des prestataires **sans que vous le voyiez**. Pensez à :
> - repérer les réponses qui contiennent une clé `"error"` ;
> - réessayer après une courte pause (`time.sleep(1)`) ;
> - renvoyer la liste des prestataires en erreur, pour que le bot sache que son résultat est incomplet.

> 💡 **Pour aller plus loin :** ajoutez le BODACC (étape 5) dans la même boucle. Cela permet de répondre à D25 avec le même outil.

✅ **Validation :** lancez l'évaluation locale sur ces questions (voir étape 8). Si le chiffre est faux, comparez avec ce que vous obtenez « à la main » dans `explorer.py`.

---

## Étape 7 : interroger l'Annuaire Santé via le MCP data.gouv (30 min)

Le serveur MCP data.gouv est déjà branché (`mcp_servers.json`). Ses outils apparaissent sous le nom `mcp_datagouv_...`. Il permet d'interroger des fichiers publics **sans les télécharger**.

L'Annuaire Santé (RPPS) est un fichier de plus de 800 Mo : **ne le téléchargez pas**. Il est interrogeable par le MCP.

✅ **À explorer :**
1. Dans le chat, demandez au bot de chercher sur data.gouv le jeu de données « Annuaire Santé RPPS ». Quels outils MCP appelle-t-il ?
2. Repérez la ressource « personne-activité » et ses colonnes. L'une d'elles contient un numéro FINESS.
3. Testez D26 et lisez les appels d'outils. Le bot filtre-t-il correctement, ou se perd-il ?

> 💡 Si le bot s'y prend mal, deux leviers sans gros code :
> - ajouter au prompt système (`prompts/system.md`) une consigne précise : quelle ressource utiliser, quelle colonne filtrer ;
> - écrire un petit outil dédié qui appelle directement l'API tabulaire de data.gouv (voir `docs/SOURCES_OPENDATA.md`).

> ⚠️ Le RPPS contient des noms de vrais professionnels. Ne les recopiez pas dans vos fichiers ni dans vos démos.

---

## Étape 8 : mesurer, comparer, itérer

```bash
uv run python -m evaluation.eval_local --ids D22,D23,D24,D25,D26 --no-judge   # rapide
uv run python -m evaluation.eval_local --ids D22,D23,D24,D25,D26              # avec le juge LLM
```

Pour chaque question, vous voyez la valeur répondue, la valeur attendue et le score.

**Rappel du barème :**

| Situation | Points |
|---|---|
| bonne réponse | +1 |
| « je ne sais pas » | 0 |
| mauvaise réponse | −0,25 |

**Mieux vaut s'abstenir qu'inventer.** Si votre outil a eu des erreurs, le bot doit le dire plutôt que d'annoncer un chiffre faux.

> ⚠️ **Le jeu caché utilise une AUTRE base**, avec d'autres sinistres et d'autres prestataires. Un chiffre ou un numéro FINESS écrit en dur dans votre code sera faux. Votre outil doit **recalculer** à chaque fois.

✅ **Manager :** écrivez 5 à 10 variantes de D23 à D25 dans `evaluation/equipe_set.jsonl`, avec un autre type de sinistre, un autre statut ou un montant minimum. Vérifiez que l'outil répond juste à toutes. C'est la meilleure préparation au jeu caché.

---

## Check-list des pièges

Avant de considérer une question comme « réglée », vérifiez :

- [ ] Le bot regarde-t-il l'état de l'**établissement** (SIRET), et pas seulement celui de l'entreprise (SIREN) ?
- [ ] Les numéros FINESS **absents** du répertoire sont-ils détectés et signalés, et pas ignorés en silence ?
- [ ] Les sinistres **sans** prestataire (décès, optique…) sont-ils correctement exclus ?
- [ ] Le BODACC est-il interrogé par **SIREN** ? Le nom de l'établissement dans FINESS diffère souvent du nom de l'entreprise au BODACC.
- [ ] La question demande-t-elle un **nombre de sinistres**, un **nombre de prestataires**, une **liste de numéros** ou un **montant** ? Relisez-la.
- [ ] En cas d'erreur réseau ou de limite de débit, le bot le signale-t-il ?
- [ ] La réponse se termine-t-elle bien par `Réponse courte: ...` avec la bonne unité ?
- [ ] La question a-t-elle seulement une réponse dans les données ? Sinon, il faut le dire.

---

## Aide-mémoire pandas

```python
df[df["col"] == "valeur"]                      # filtrer les lignes
df[(df["a"] == 1) & (df["b"] > 100)]           # plusieurs conditions : & (et), | (ou), avec parenthèses
df[df["col"].notna()]                          # garder les lignes où col est renseignée
df[df["col"].isin(["x", "y"])]                 # col vaut x ou y
df["col"].unique()                             # valeurs distinctes
df["col"].nunique()                            # nombre de valeurs distinctes
df["col"].value_counts()                       # nombre de lignes par valeur
df.groupby("a")["b"].count()                   # comptage par groupe
df["montant"].sum()                            # somme
len(df)                                        # nombre de lignes
df1.merge(df2, left_on="x", right_on="y")      # jointure entre deux tables
df.to_dict(orient="records")                   # tableau → liste de dicts (pour renvoyer au LLM)
```

Et en Python pur :

```python
for numero in liste:                           # boucle
    ...
resultat = {"cle": valeur}                     # dictionnaire
valeur = resultat.get("cle")                   # lecture sans planter si la clé manque
if "error" in reponse:                         # tester une erreur renvoyée par un outil
    ...
import time; time.sleep(1)                     # pause d'une seconde
```

---

## Si vous êtes bloqués

Les indices sont rangés du plus léger au plus explicite. Ne lisez le suivant que si le précédent ne suffit pas.

<details><summary>Étape 4 : le bot dit que l'établissement est actif alors que ce n'est pas le cas</summary>

1. Comparez les deux champs `etat_administratif` de la réponse de `search_entreprise`.
2. Le premier concerne l'entreprise entière. Est-ce la bonne question ?
3. Précisez dans le prompt système, ou dans votre outil, que c'est `etablissement_recherche` qui compte pour un SIRET.
</details>

<details><summary>Étape 6 : mon outil est trop lent ou dépasse 180 s</summary>

1. Combien d'appels Sirene faites-vous ? Un par **sinistre**, ou un par **prestataire distinct** ?
2. Plusieurs prestataires peuvent-ils partager le même SIRET ? Évitez de demander deux fois la même chose.
3. Le cache (`get_json`) rend le deuxième passage instantané. Le premier reste limité à environ 7 requêtes/s.
</details>

<details><summary>Étape 6 : mon chiffre est trop petit</summary>

1. Votre outil a-t-il reçu des erreurs `429` ? Affichez-les.
2. Comparez-vous les dates avec `>` sur des textes au format `AAAA-MM-JJ` ?
3. Les sinistres d'un prestataire fermé **avant** la fermeture ne comptent pas. Avez-vous bien filtré par date, sinistre par sinistre ?
</details>

<details><summary>Étape 6 : mon chiffre est trop grand</summary>

1. Avez-vous appliqué **tous** les filtres de la question (type, statut) ?
2. Comptez-vous des prestataires, alors que la question demande des sinistres, ou l'inverse ?
</details>

<details><summary>Étape 7 : le bot ne trouve pas le RPPS dans le MCP</summary>

1. Laissez-le d'abord chercher le jeu de données (`search_datasets`), puis lister ses ressources.
2. L'outil d'interrogation accepte des filtres sur les colonnes. Le nom exact de la colonne compte, accents et majuscules compris.
3. Le nombre total de lignes correspondantes est renvoyé dans la réponse : inutile de toutes les récupérer.
</details>
