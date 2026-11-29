# ============================================================
# AGRIPRIX - ENTRAINEMENT COMPLET DES MODELES DE REGRESSION
# ============================================================
# Fichier de donnees attendu :
# agriprix_dataset_enrichi_CDH.csv
#
# Installation des dependances (une seule fois) :
# pip install pandas numpy scikit-learn joblib
#
# Execution :
# python entrainement_agriprix.py
# ============================================================

from pathlib import Path
import json
import warnings

import numpy as np
import pandas as pd
import joblib

from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder


# -----------------------------
# 1. CONFIGURATION
# -----------------------------

DOSSIER_PROJET = Path(__file__).resolve().parent
FICHIER_CSV = DOSSIER_PROJET / "agriprix_dataset_enrichi_CDH.csv"
DOSSIER_MODELES = DOSSIER_PROJET / "modeles_agriprix"

COLONNES_CATEGORIELLES = [
    "produit",
    "region",
    "marche",
    "periode_agricole",
]

COLONNES_NUMERIQUES = [
    "annee",
    "mois",
]

CIBLES = {
    "detail": "prix_detail_fcfa_kg",
    "gros": "prix_gros_fcfa_kg",
}

RANDOM_STATE = 42


# -----------------------------
# 2. OUTILS
# -----------------------------

def afficher_titre(texte):
    print("\n" + "=" * 65)
    print(texte)
    print("=" * 65)


def creer_encodeur():
    """Compatibilite avec plusieurs versions de scikit-learn."""
    try:
        return OneHotEncoder(handle_unknown="ignore", sparse_output=True)
    except TypeError:
        return OneHotEncoder(handle_unknown="ignore", sparse=True)


def preparer_donnees(df, colonne_cible):
    """Nettoie les lignes et construit les variables du modele."""

    colonnes_requises = [
        "produit",
        "region",
        "marche",
        "periode_agricole",
        "annee",
        "mois",
        colonne_cible,
        "statut_donnee",
    ]

    absentes = [c for c in colonnes_requises if c not in df.columns]
    if absentes:
        raise ValueError(
            "Colonnes absentes du CSV : " + ", ".join(absentes)
        )

    # Pour l'entrainement initial, on utilise uniquement les lignes simulees.
    donnees = df[
        df["statut_donnee"].astype(str).str.upper().str.strip() == "SIMULEE"
    ].copy()

    # Conversion des colonnes numeriques.
    donnees["annee"] = pd.to_numeric(donnees["annee"], errors="coerce")
    donnees["mois"] = pd.to_numeric(donnees["mois"], errors="coerce")
    donnees[colonne_cible] = pd.to_numeric(
        donnees[colonne_cible], errors="coerce"
    )

    # On retire les lignes sans prix cible.
    donnees = donnees.dropna(subset=[colonne_cible])

    # On ne conserve que les variables utiles au modele.
    X = donnees[COLONNES_CATEGORIELLES + COLONNES_NUMERIQUES].copy()
    y = donnees[colonne_cible].copy()

    # Nettoyage simple des champs textuels.
    for colonne in COLONNES_CATEGORIELLES:
        X[colonne] = X[colonne].astype("string").str.strip()
        X[colonne] = X[colonne].replace(
            {"": pd.NA, "nan": pd.NA, "None": pd.NA}
        )

    return X, y, donnees


def construire_modele():
    """Construit le pipeline complet de pretraitement et de regression."""

    traitement_categories = Pipeline(
        steps=[
            ("imputation", SimpleImputer(strategy="most_frequent")),
            ("encodage", creer_encodeur()),
        ]
    )

    traitement_numerique = Pipeline(
        steps=[
            ("imputation", SimpleImputer(strategy="median")),
        ]
    )

    preprocesseur = ColumnTransformer(
        transformers=[
            (
                "categories",
                traitement_categories,
                COLONNES_CATEGORIELLES,
            ),
            (
                "numeriques",
                traitement_numerique,
                COLONNES_NUMERIQUES,
            ),
        ]
    )

    regression = RandomForestRegressor(
        n_estimators=250,
        max_depth=22,
        min_samples_leaf=2,
        random_state=RANDOM_STATE,
        n_jobs=-1,
    )

    return Pipeline(
        steps=[
            ("preparation", preprocesseur),
            ("regression", regression),
        ]
    )


def evaluer_modele(modele, X_test, y_test):
    predictions = modele.predict(X_test)

    mae = mean_absolute_error(y_test, predictions)
    rmse = np.sqrt(mean_squared_error(y_test, predictions))
    r2 = r2_score(y_test, predictions)

    return {
        "MAE_FCFA": round(float(mae), 2),
        "RMSE_FCFA": round(float(rmse), 2),
        "R2": round(float(r2), 4),
    }


def entrainer_un_modele(df, nom_modele, colonne_cible):
    afficher_titre(f"ENTRAINEMENT DU MODELE : PRIX DE {nom_modele.upper()}")

    X, y, donnees_utilisees = preparer_donnees(df, colonne_cible)

    print(f"Nombre de lignes utilisees : {len(X):,}")
    print(f"Nombre de variables : {X.shape[1]}")
    print(f"Prix moyen : {y.mean():,.0f} FCFA/kg")
    print(f"Prix minimum : {y.min():,.0f} FCFA/kg")
    print(f"Prix maximum : {y.max():,.0f} FCFA/kg")

    if len(X) < 20:
        raise ValueError(
            f"Pas assez de lignes pour entrainer le modele {nom_modele}."
        )

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.20,
        random_state=RANDOM_STATE,
    )

    print(f"\nDonnees d'entrainement : {len(X_train):,}")
    print(f"Donnees de test : {len(X_test):,}")
    print("\nEntrainement en cours...")

    modele = construire_modele()
    modele.fit(X_train, y_train)

    resultats = evaluer_modele(modele, X_test, y_test)

    print("\nPERFORMANCES DU MODELE")
    print(f"MAE  : {resultats['MAE_FCFA']:,.2f} FCFA/kg")
    print(f"RMSE : {resultats['RMSE_FCFA']:,.2f} FCFA/kg")
    print(f"R²   : {resultats['R2']}")

    # Sauvegarde du modele.
    DOSSIER_MODELES.mkdir(parents=True, exist_ok=True)
    chemin_modele = DOSSIER_MODELES / f"modele_prix_{nom_modele}.joblib"
    joblib.dump(modele, chemin_modele)

    print(f"\nModele sauvegarde : {chemin_modele}")

    # Sauvegarde des resultats de test pour consultation.
    predictions = modele.predict(X_test)
    comparaison = X_test.copy()
    comparaison["prix_reel_fcfa_kg"] = y_test.values
    comparaison["prix_predit_fcfa_kg"] = predictions
    comparaison["erreur_absolue_fcfa"] = np.abs(
        y_test.values - predictions
    )

    chemin_predictions = (
        DOSSIER_MODELES / f"evaluation_prix_{nom_modele}.csv"
    )
    comparaison.to_csv(chemin_predictions, index=False, encoding="utf-8-sig")

    print(f"Evaluation sauvegardee : {chemin_predictions}")

    return resultats


# -----------------------------
# 3. PROGRAMME PRINCIPAL
# -----------------------------

def main():
    afficher_titre("AGRIPRIX - DEMARRAGE DE L'ENTRAINEMENT")

    if not FICHIER_CSV.exists():
        print("ERREUR : fichier CSV introuvable.")
        print(f"Fichier attendu : {FICHIER_CSV}")
        print(
            "\nPlace le fichier "
            "'agriprix_dataset_enrichi_CDH.csv' "
            "dans le meme dossier que ce script."
        )
        return

    print(f"Lecture du fichier : {FICHIER_CSV.name}")

    try:
        df = pd.read_csv(FICHIER_CSV, low_memory=False)
    except Exception as erreur:
        print(f"Impossible de lire le CSV : {erreur}")
        return

    afficher_titre("VERIFICATION DU JEU DE DONNEES")
    print(f"Nombre total de lignes : {len(df):,}")
    print(f"Nombre total de colonnes : {len(df.columns)}")
    print("\nColonnes disponibles :")
    print(list(df.columns))

    if "statut_donnee" in df.columns:
        print("\nRepartition des types de donnees :")
        print(df["statut_donnee"].value_counts(dropna=False))

    if "source_prix" in df.columns:
        print("\nRepartition des sources :")
        print(df["source_prix"].value_counts(dropna=False).head(10))

    resultats_globaux = {}

    # Modele de prix de detail.
    try:
        resultats_globaux["prix_detail"] = entrainer_un_modele(
            df,
            "detail",
            CIBLES["detail"],
        )
    except Exception as erreur:
        print(f"\nEchec du modele de prix de detail : {erreur}")

    # Modele de prix de gros.
    try:
        resultats_globaux["prix_gros"] = entrainer_un_modele(
            df,
            "gros",
            CIBLES["gros"],
        )
    except Exception as erreur:
        print(f"\nEchec du modele de prix de gros : {erreur}")

    # Rapport final.
    if resultats_globaux:
        DOSSIER_MODELES.mkdir(parents=True, exist_ok=True)
        chemin_rapport = DOSSIER_MODELES / "rapport_entrainement.json"

        with open(chemin_rapport, "w", encoding="utf-8") as fichier:
            json.dump(
                resultats_globaux,
                fichier,
                ensure_ascii=False,
                indent=4,
            )

        afficher_titre("ENTRAINEMENT TERMINE")
        print("Resume des performances :")
        for nom, mesures in resultats_globaux.items():
            print(f"\n{nom.upper()}")
            for mesure, valeur in mesures.items():
                print(f"  {mesure} : {valeur}")

        print(f"\nRapport sauvegarde : {chemin_rapport}")
        print(f"Dossier des modeles : {DOSSIER_MODELES.resolve()}")
    else:
        print(
            "\nAucun modele n'a ete entraine. "
            "Verifie le fichier CSV et ses colonnes."
        )

    print(
        "\nIMPORTANT : les modeles sont entraines sur les donnees "
        "simulees. Les observations ANSD/CSAR et CDH ne sont pas "
        "utilisees dans cet entrainement initial. Les performances "
        "mesurent donc l'apprentissage sur le jeu simule et ne "
        "garantissent pas une precision equivalente sur les vrais "
        "marches senegalais."
    )


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=FutureWarning)
    main()
