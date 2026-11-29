# ============================================================
# AGRIPRIX - SCRIPT INTERACTIF DE PREDICTION DES PRIX
# ============================================================
# Fichiers attendus dans le meme dossier :
#   - agriprix_dataset_enrichi_CDH.csv
#   - modeles_agriprix/modele_prix_detail.joblib
#   - modeles_agriprix/modele_prix_gros.joblib
#
# Installation (si necessaire) :
#   pip install pandas numpy scikit-learn joblib
#
# Execution :
#   python prediction_agriprix.py
# ============================================================

from pathlib import Path
import sys

import pandas as pd
import joblib


# ------------------------------------------------------------
# 1. CHEMINS ET CONFIGURATION
# ------------------------------------------------------------

DOSSIER_PROJET = Path(__file__).resolve().parent
FICHIER_CSV = DOSSIER_PROJET / "agriprix_dataset_enrichi_CDH.csv"
DOSSIER_MODELES = DOSSIER_PROJET / "modeles_agriprix"

FICHIER_MODELE_DETAIL = DOSSIER_MODELES / "modele_prix_detail.joblib"
FICHIER_MODELE_GROS = DOSSIER_MODELES / "modele_prix_gros.joblib"

COLONNES_ENTREE = [
    "produit",
    "region",
    "marche",
    "periode_agricole",
    "annee",
    "mois",
]


# ------------------------------------------------------------
# 2. AFFICHAGE ET SAISIE
# ------------------------------------------------------------

def titre(texte):
    print("\n" + "=" * 66)
    print(texte)
    print("=" * 66)


def choisir_dans_liste(libelle, valeurs):
    """Affiche une liste et retourne la valeur choisie."""
    valeurs = sorted(
        {str(v).strip() for v in valeurs if pd.notna(v) and str(v).strip()}
    )

    if not valeurs:
        raise ValueError(f"Aucune valeur disponible pour : {libelle}")

    print(f"\n{libelle}")
    for index, valeur in enumerate(valeurs, start=1):
        print(f"  {index}. {valeur}")

    while True:
        choix = input(f"Votre choix (1-{len(valeurs)}) : ").strip()

        try:
            numero = int(choix)
            if 1 <= numero <= len(valeurs):
                return valeurs[numero - 1]
        except ValueError:
            pass

        print("Choix invalide. Entrez le numero correspondant.")


def saisir_entier(libelle, minimum, maximum):
    while True:
        valeur = input(f"{libelle} ({minimum}-{maximum}) : ").strip()
        try:
            nombre = int(valeur)
            if minimum <= nombre <= maximum:
                return nombre
        except ValueError:
            pass

        print(f"Veuillez saisir un nombre entre {minimum} et {maximum}.")


def charger_ressources():
    """Verifie et charge le dataset ainsi que les deux modeles."""

    fichiers = [
        FICHIER_CSV,
        FICHIER_MODELE_DETAIL,
        FICHIER_MODELE_GROS,
    ]

    manquants = [f for f in fichiers if not f.exists()]

    if manquants:
        titre("FICHIERS MANQUANTS")
        for fichier in manquants:
            print(f"- {fichier}")
        print(
            "\nVerifiez que le CSV et le dossier modeles_agriprix "
            "se trouvent aux emplacements indiques."
        )
        sys.exit(1)

    print("Chargement du jeu de donnees...")
    df = pd.read_csv(FICHIER_CSV, low_memory=False)

    # Les choix proposes proviennent des donnees simulees,
    # qui sont celles utilisees pour entrainer les modeles.
    df = df[
        df["statut_donnee"].astype(str).str.upper().str.strip() == "SIMULEE"
    ].copy()

    print("Chargement du modele de prix de detail...")
    modele_detail = joblib.load(FICHIER_MODELE_DETAIL)

    print("Chargement du modele de prix de gros...")
    modele_gros = joblib.load(FICHIER_MODELE_GROS)

    return df, modele_detail, modele_gros


# ------------------------------------------------------------
# 3. COLLECTE DES INFORMATIONS
# ------------------------------------------------------------

def demander_parametres(df):
    titre("PARAMETRES DE LA PREDICTION")

    produits = df["produit"].dropna().unique()
    produit = choisir_dans_liste("Choisissez un produit agricole :", produits)

    regions = df["region"].dropna().unique()
    region = choisir_dans_liste("Choisissez une region :", regions)

    # On propose en priorite les marches associes a la region.
    marches_region = df.loc[df["region"] == region, "marche"].dropna().unique()

    if len(marches_region) == 0:
        marches_region = df["marche"].dropna().unique()

    marche = choisir_dans_liste(
        f"Choisissez un marche de la region {region} :",
        marches_region,
    )

    periodes = df["periode_agricole"].dropna().unique()
    periode = choisir_dans_liste(
        "Choisissez la periode agricole :",
        periodes,
    )

    annee = saisir_entier("Annee de prediction", 2021, 2035)
    mois = saisir_entier("Mois (janvier = 1, decembre = 12)", 1, 12)

    return {
        "produit": produit,
        "region": region,
        "marche": marche,
        "periode_agricole": periode,
        "annee": annee,
        "mois": mois,
    }


# ------------------------------------------------------------
# 4. PREDICTION
# ------------------------------------------------------------

def predire(prix_entree, modele_detail, modele_gros):
    """Applique les deux modeles aux memes caracteristiques."""

    entree = pd.DataFrame([prix_entree], columns=COLONNES_ENTREE)

    prediction_detail = float(modele_detail.predict(entree)[0])
    prediction_gros = float(modele_gros.predict(entree)[0])

    return prediction_detail, prediction_gros


def afficher_resultat(parametres, prix_detail, prix_gros):
    titre("RESULTAT DE LA PREDICTION AGRIPRIX")

    mois_noms = [
        "Janvier", "Fevrier", "Mars", "Avril", "Mai", "Juin",
        "Juillet", "Aout", "Septembre", "Octobre", "Novembre", "Decembre",
    ]

    print(f"Produit             : {parametres['produit']}")
    print(f"Region              : {parametres['region']}")
    print(f"Marche              : {parametres['marche']}")
    print(f"Periode agricole    : {parametres['periode_agricole']}")
    print(
        f"Date de prediction  : "
        f"{mois_noms[parametres['mois'] - 1]} {parametres['annee']}"
    )

    print("\nESTIMATIONS DES PRIX")
    print("-" * 45)
    print(f"Prix de gros estime   : {prix_gros:,.0f} FCFA/kg")
    print(f"Prix de detail estime : {prix_detail:,.0f} FCFA/kg")

    print("\n" + "-" * 66)
    print(
        "AVERTISSEMENT : ces estimations proviennent de modeles "
        "entraines sur des donnees simulees a but pedagogique. "
        "Elles ne constituent pas des prix officiels ni une garantie "
        "des prix reels observes sur les marches."
    )
    print("-" * 66)


# ------------------------------------------------------------
# 5. PROGRAMME PRINCIPAL
# ------------------------------------------------------------

def main():
    titre("AGRIPRIX - SYSTEME DE PREDICTION DES PRIX AGRICOLES")

    try:
        df, modele_detail, modele_gros = charger_ressources()

        print("\nRessources chargees avec succes.")
        print(f"Produits disponibles : {df['produit'].nunique()}")
        print(f"Regions disponibles  : {df['region'].nunique()}")
        print(f"Marches disponibles   : {df['marche'].nunique()}")

        while True:
            parametres = demander_parametres(df)

            prix_detail, prix_gros = predire(
                parametres,
                modele_detail,
                modele_gros,
            )

            afficher_resultat(parametres, prix_detail, prix_gros)

            continuer = input(
                "\nVoulez-vous effectuer une autre prediction ? (o/n) : "
            ).strip().lower()

            if continuer not in ("o", "oui"):
                break

        titre("FIN DU PROGRAMME")
        print("Merci d'avoir utilise AgriPrix.")

    except KeyboardInterrupt:
        print("\n\nPrediction interrompue par l'utilisateur.")
    except Exception as erreur:
        titre("UNE ERREUR EST SURVENUE")
        print(f"Details : {erreur}")
        print(
            "\nVerifiez que les modeles ont bien ete entraines "
            "et que les fichiers sont presents."
        )


if __name__ == "__main__":
    main()
