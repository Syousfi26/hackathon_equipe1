# Sources externes suggérées

Testées le 10/11/2026 pour celles marquées ✅. Vérifiez quotas et conditions avant d'en dépendre.

| Source | Usage conformité | Accès | Statut |
|---|---|---|---|
| **Annuaire des entreprises** `recherche-entreprises.api.gouv.fr` | SIREN, état actif/fermé, dirigeants, NAF | sans clé | ✅ intégré (`search_entreprise`) |
| **FINESS** (établissements sanitaires et sociaux) `data/enrichi/finess_etablissements.csv` | identifier le prestataire d'un sinistre (`claims.provider_finess`) : raison sociale, catégorie, SIRET. Ne liste que les établissements ouverts, et n'est pas toujours à jour : vérifiez le SIRET dans Sirene | embarqué (extraction du 04/05/2026, `scripts/telecharger_finess.py`) | ✅ intégré (`search_finess`) |
| **Annuaire Santé / RPPS** (via MCP data.gouv, ressource `fffda7e9-0ea2-4c35-bba0-4496f3af935d`) | professionnels rattachés à un site : filtres exacts sur `Numéro FINESS site`, `Numéro SIRET site` | sans clé, via `mcp_datagouv_query_resource_data` | ✅ testé (données personnelles réelles : à manier avec précaution) |
| **MCP data.gouv.fr** `https://mcp.data.gouv.fr/mcp` | recherche de jeux de données, interrogation de fichiers tabulaires sans téléchargement | sans clé | ✅ intégré (`mcp_datagouv_*`) |
| **Registre national des gels des avoirs** (DG Trésor) `gels-avoirs.dgtresor.gouv.fr/ApiPublic/api/v1/publication/derniere-publication-fichier-json` | LCB-FT, sanctions : personnes, entités, navires | sans clé, environ 15 Mo : à embarquer localement et à indexer | ✅ testé |
| **BODACC** (DILA, Opendatasoft) `bodacc-datadila.opendatasoft.com/api/explore/v2.1/` | procédures collectives, radiations, ventes. Filtre par SIREN : `where=registre like "<siren>" and familleavis="collective"` | sans clé | ✅ testé |
| **API Sirene** (INSEE) `portail-api.insee.fr` | données d'établissements détaillées | clé gratuite (inscription) | à vérifier |
| **Pappers** (MCP `mcp.pappers.fr/<clé>` + REST) | comptes annuels, bénéficiaires effectifs, actes | payant, quota | désactivé par défaut |
| **Légifrance** (PISTE) | textes de loi à jour (Code de la mutualité, CMF, Code des assurances) | OAuth (inscription PISTE) | ✅ intégré (`search_reglementation`), dégradé gracieusement vers un corpus local si identifiants absents |
| **ORIAS** | registre des intermédiaires en assurance | pas d'API ouverte connue : extraction ou embarquement | à investiguer |
| **REGAFI / ACPR** | agréments des organismes financiers | consultation web | à investiguer |
| **CNIL** (délibérations, référentiels sur data.gouv) | durées de conservation, sanctions | fichiers ouverts | à vérifier |

## Conseils

- **Embarquer plutôt qu'appeler** quand la source est volumineuse et stable (gels, textes de loi) : chargez-la depuis `data/enrichi/` et indexez-la.
- **Toujours passer par `src.cache.get_json`** (ou `call_mcp_tool`) : cache rejouable et source tracée dans la réponse.
- **Normalisez** les sorties (champs utiles seulement) : chaque caractère renvoyé au LLM coûte du temps et des tokens.
