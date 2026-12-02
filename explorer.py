import sqlite3
import pandas as pd

conn = sqlite3.connect("data/qdd.db")
claims = pd.read_sql_query("SELECT * FROM claims", conn)

print(claims.columns.tolist())                       # liste des colonnes
print(claims[["claim_id", "claim_type", "claim_date", "provider_finess"]].head(10))

# Question 1 : combien de sinistres ont un provider_finess renseigné ?
nb_renseigne = claims["provider_finess"].notna().sum()
print(f"\nSinistres avec provider_finess renseigné : {nb_renseigne} / {len(claims)}")

# Question 2 : pour quels claim_type le prestataire est-il renseigné ? Lesquels n'en ont jamais ?
par_type = claims.groupby("claim_type")["provider_finess"].apply(lambda s: s.notna().sum())
print("\nNombre de provider_finess renseignés par claim_type :")
print(par_type)

types_sans_prestataire = par_type[par_type == 0].index.tolist()
print(f"\nTypes de sinistre SANS prestataire renseigné (jamais) : {types_sans_prestataire}")

# Question 3 : combien de numéros FINESS différents apparaissent ?
nb_finess_distincts = claims["provider_finess"].nunique()
print(f"\nNombre de numéros FINESS différents : {nb_finess_distincts}")

# Question 4 : sous quelle forme sont les dates (claim_date) ?
print(f"\nType de la colonne claim_date : {claims['claim_date'].dtype}")
print(f"Exemples de claim_date : {claims['claim_date'].head(5).tolist()}")