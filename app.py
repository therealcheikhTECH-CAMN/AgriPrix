"""
============================================================
AGRIPRIX - APPLICATION WEB FLASK COMPLÈTE
============================================================
Plateforme agricole au Sénégal combinant :
- Prédiction des prix agricoles par Machine Learning (Random Forest)
  accessible publiquement sans connexion
- Marketplace de petites annonces agricoles avec mise en relation directe
  (sans paiement en ligne ni panier)
- Messagerie sécurisée acheteur/vendeur, profils vérifiés et signalements
- Espace Administrateur sécurisé avec validation d'annonces et journal d'audit
"""

from pathlib import Path
import json
import logging
import math
import os
import re
import uuid
from urllib.parse import quote
from flask import (
    Flask,
    render_template,
    request,
    jsonify,
    redirect,
    url_for,
    flash,
    session,
    abort,
)
import pandas as pd
import joblib

# Modules internes
from db import (
    get_db_connection,
    init_db,
    journaliser_action,
    REGIONS_SENEGAL,
    CATEGORIES_PRODUITS,
    UNITES_MESURE,
    STATUTS_ANNONCE,
    STATUTS_MESSAGE,
    STATUTS_CERTIFICATION,
    MOTIFS_SIGNALEMENT,
)
from reputation import (
    calculer_reputation_vendeur,
    synchroniser_eligibilite,
    contact_est_eligible_evaluation,
    type_experience_pour_contact,
)
from auth import (
    hacher_mot_de_passe,
    verifier_mot_de_passe,
    valider_format_email,
    valider_format_telephone,
    get_current_user,
    login_required,
    role_required,
    ROLES_INSCRIPTION_AUTORISES,
    generer_csrf_token,
    verifier_csrf_token,
)

# Configuration du logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("AgriPrix")

# Initialisation de l'application Flask
app = Flask(__name__)
app.secret_key = os.environ.get("AGRIPRIX_SECRET_KEY", "agriprix_senegal_securite_cle_secrete_2026")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024  # 8 MB max upload
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Chemins des ressources
DOSSIER_RACINE = Path(__file__).resolve().parent
FICHIER_CSV = DOSSIER_RACINE / "agriprix_dataset_enrichi_CDH.csv"
DOSSIER_MODELES = DOSSIER_RACINE / "modeles_agriprix"
FICHIER_MODELE_DETAIL = DOSSIER_MODELES / "modele_prix_detail.joblib"
FICHIER_MODELE_GROS = DOSSIER_MODELES / "modele_prix_gros.joblib"

DOSSIER_UPLOADS = DOSSIER_RACINE / "static" / "uploads" / "produits"
DOSSIER_UPLOADS.mkdir(parents=True, exist_ok=True)
EXTENSIONS_IMAGES_AUTORISEES = {"png", "jpg", "jpeg", "webp"}

COLONNES_ENTREE = [
    "produit",
    "region",
    "marche",
    "periode_agricole",
    "annee",
    "mois",
]

MOIS_LISTE = [
    {"valeur": 1, "nom": "Janvier"},
    {"valeur": 2, "nom": "Février"},
    {"valeur": 3, "nom": "Mars"},
    {"valeur": 4, "nom": "Avril"},
    {"valeur": 5, "nom": "Mai"},
    {"valeur": 6, "nom": "Juin"},
    {"valeur": 7, "nom": "Juillet"},
    {"valeur": 8, "nom": "Août"},
    {"valeur": 9, "nom": "Septembre"},
    {"valeur": 10, "nom": "Octobre"},
    {"valeur": 11, "nom": "Novembre"},
    {"valeur": 12, "nom": "Décembre"},
]

ANNEES_LISTE = list(range(2021, 2031))

# Variables globales chargées au démarrage pour le ML
modele_detail = None
modele_gros = None
donnees_referentiel = {
    "produits": [],
    "regions": [],
    "marches_par_region": {},
    "periodes_agricoles": [],
}


def charger_ressources():
    """Charge le jeu de données de référence et les deux modèles Joblib existants."""
    global modele_detail, modele_gros, donnees_referentiel

    logger.info("Chargement des ressources AgriPrix ML...")

    for chemin, desc in [
        (FICHIER_CSV, "Dataset CSV"),
        (FICHIER_MODELE_DETAIL, "Modèle Prix Détail"),
        (FICHIER_MODELE_GROS, "Modèle Prix Gros"),
    ]:
        if not chemin.exists():
            raise FileNotFoundError(f"Fichier introuvable : {chemin} ({desc})")

    df = pd.read_csv(FICHIER_CSV, low_memory=False)

    if "statut_donnee" in df.columns:
        df_sim = df[
            df["statut_donnee"].astype(str).str.upper().str.strip() == "SIMULEE"
        ].copy()
    else:
        df_sim = df.copy()

    produits = sorted(df_sim["produit"].dropna().unique().tolist())
    regions = sorted(df_sim["region"].dropna().unique().tolist())
    periodes = sorted(df_sim["periode_agricole"].dropna().unique().tolist())

    marches_par_region = {}
    for region in regions:
        marches = sorted(
            df_sim.loc[df_sim["region"] == region, "marche"].dropna().unique().tolist()
        )
        marches_par_region[region] = marches

    donnees_referentiel = {
        "produits": produits,
        "regions": regions,
        "marches_par_region": marches_par_region,
        "periodes_agricoles": periodes,
    }

    modele_detail = joblib.load(FICHIER_MODELE_DETAIL)
    modele_gros = joblib.load(FICHIER_MODELE_GROS)

    logger.info("Modèles ML et référentiels chargés avec succès.")


# Initialisation au démarrage
charger_ressources()
init_db()


def fichier_image_valide(nom_fichier: str) -> bool:
    """Vérifie si le fichier téléversé a une extension d'image autorisée."""
    return "." in nom_fichier and nom_fichier.rsplit(".", 1)[1].lower() in EXTENSIONS_IMAGES_AUTORISEES


def formater_telephone_whatsapp(telephone: str) -> str:
    """Convertit un numéro sénégalais au format international sans '+' pour wa.me."""
    if not telephone:
        return ""
    chiffres = re.sub(r"[^0-9]", "", telephone)
    if chiffres.startswith("00221"):
        chiffres = chiffres[2:]
    elif len(chiffres) == 9 and chiffres[0] in ("3", "7"):
        chiffres = "221" + chiffres
    if len(chiffres) == 12 and chiffres.startswith("221"):
        return chiffres
    return ""


def trouver_produit_ml(nom_annonce: str) -> str:
    """Tente de faire correspondre le nom d'une annonce avec un produit du modèle ML."""
    if not nom_annonce:
        return ""
    nom_low = nom_annonce.lower()
    for p in donnees_referentiel["produits"]:
        if p.lower() in nom_low or nom_low in p.lower():
            return p
    # Correspondances usuelles singulier/pluriel
    correspondances = {
        "oignon": "Oignon",
        "tomate": "Tomate",
        "riz": "Riz local",
        "pomme de terre": "Pomme de terre",
        "arachide": "Arachide",
        "mil": "Mil",
        "maïs": "Maïs",
        "mais": "Maïs",
        "sorgho": "Sorgho",
        "niébé": "Niébé",
        "niebe": "Niébé",
        "pastèque": "Pastèque",
        "pasteque": "Pastèque",
        "piment": "Piment",
        "carotte": "Carotte",
        "chou": "Chou",
        "aubergine": "Aubergine",
        "concombre": "Concombre",
        "gombo": "Gombo",
    }
    for cle, val in correspondances.items():
        if cle in nom_low and val in donnees_referentiel["produits"]:
            return val
    return ""


def enregistrer_images_produit(fichiers, produit_id, image_principale_actuelle="default_product.svg"):
    """Sauvegarde les images téléversées valides et retourne le nom de l'image principale."""
    images_enregistrees = []
    for fichier in fichiers:
        if fichier and fichier.filename and fichier_image_valide(fichier.filename):
            ext = fichier.filename.rsplit(".", 1)[1].lower()
            nom_image = f"prod_{uuid.uuid4().hex[:12]}.{ext}"
            fichier.save(str(DOSSIER_UPLOADS / nom_image))
            images_enregistrees.append(nom_image)

    if not images_enregistrees:
        return image_principale_actuelle

    conn = get_db_connection()
    ordre_base = conn.execute(
        "SELECT COALESCE(MAX(ordre), -1) + 1 FROM images_produits WHERE produit_id = ?",
        (produit_id,)
    ).fetchone()[0]
    for idx, nom_img in enumerate(images_enregistrees):
        conn.execute(
            "INSERT INTO images_produits (produit_id, nom_fichier, ordre) VALUES (?, ?, ?)",
            (produit_id, nom_img, ordre_base + idx)
        )
    conn.commit()
    conn.close()
    return images_enregistrees[0]


@app.before_request
def protection_csrf():
    """Vérifie le jeton CSRF sur les requêtes POST protégées."""
    if request.method == "POST":
        # L'API publique de prédiction ML reste utilisable sans jeton de session
        if request.path in ("/api/predict", "/estimation", "/prediction"):
            return None
        if app.config.get("CSRF_ENABLED", True) and session.get("csrf_token"):
            if not verifier_csrf_token():
                if request.is_json or request.path.startswith("/api/"):
                    return jsonify({"succes": False, "erreur": "Jeton de sécurité CSRF invalide."}), 403
                abort(403)


@app.context_processor
def injecter_variables_globales():
    """Injecte l'utilisateur actuel, les compteurs et les référentiels dans tous les templates."""
    user = get_current_user()
    nb_messages_non_lus = 0
    nb_en_attente_admin = 0
    nb_signalements_ouverts = 0
    nb_certifications_en_examen = 0

    if user:
        conn = get_db_connection()
        if user["role"] == "vendeur":
            nb_messages_non_lus = conn.execute(
                "SELECT COUNT(*) FROM contacts WHERE vendeur_id = ? AND statut = 'NON_LU'",
                (user["id"],)
            ).fetchone()[0]
        elif user["role"] == "admin":
            nb_en_attente_admin = conn.execute(
                "SELECT COUNT(*) FROM produits WHERE statut = 'EN_ATTENTE'"
            ).fetchone()[0]
            nb_signalements_ouverts = conn.execute(
                "SELECT COUNT(*) FROM signalements WHERE statut = 'OUVERT'"
            ).fetchone()[0]
            nb_certifications_en_examen = conn.execute(
                "SELECT COUNT(*) FROM utilisateurs WHERE role = 'vendeur' AND statut_certification IN ('ELIGIBLE', 'EN_EXAMEN')"
            ).fetchone()[0]
        conn.close()

    return {
        "current_user": user,
        "csrf_token": generer_csrf_token,
        "categories_produits": CATEGORIES_PRODUITS,
        "regions_senegal": REGIONS_SENEGAL,
        "unites_mesure": UNITES_MESURE,
        "statuts_annonce": STATUTS_ANNONCE,
        "statuts_message": STATUTS_MESSAGE,
        "statuts_certification": STATUTS_CERTIFICATION,
        "motifs_signalement": MOTIFS_SIGNALEMENT,
        "nb_messages_non_lus": nb_messages_non_lus,
        "nb_en_attente_admin": nb_en_attente_admin,
        "nb_signalements_ouverts": nb_signalements_ouverts,
        "nb_certifications_en_examen": nb_certifications_en_examen,
    }


def executer_prediction(produit, region, marche, periode_agricole, annee, mois):
    """Exécute la prédiction sur les deux modèles avec les 6 variables exactes."""
    entree = pd.DataFrame(
        [
            {
                "produit": str(produit).strip(),
                "region": str(region).strip(),
                "marche": str(marche).strip(),
                "periode_agricole": str(periode_agricole).strip(),
                "annee": int(annee),
                "mois": int(mois),
            }
        ],
        columns=COLONNES_ENTREE,
    )

    prix_detail_pred = float(modele_detail.predict(entree)[0])
    prix_gros_pred = float(modele_gros.predict(entree)[0])

    prix_detail_pred = max(0.0, prix_detail_pred)
    prix_gros_pred = max(0.0, prix_gros_pred)

    return prix_detail_pred, prix_gros_pred


# ============================================================
# 1. NAVIGATION PUBLIQUE (ACCUEIL & PRÉSENTATION)
# ============================================================

@app.route("/")
def index():
    """Page d'accueil présentant AgriPrix (IA des prix + Marketplace)."""
    conn = get_db_connection()
    nb_produits = conn.execute(
        """SELECT COUNT(*) FROM produits p
           JOIN utilisateurs u ON p.vendeur_id = u.id
           WHERE p.statut = 'PUBLIEE' AND u.statut = 'actif'"""
    ).fetchone()[0]
    nb_vendeurs = conn.execute(
        "SELECT COUNT(*) FROM utilisateurs WHERE role = 'vendeur' AND statut = 'actif'"
    ).fetchone()[0]

    produits_vitrine = conn.execute("""
        SELECT p.*, u.nom as vendeur_nom, u.prenom as vendeur_prenom,
               u.nom_commercial as vendeur_commercial, u.verifie as vendeur_verifie
        FROM produits p
        JOIN utilisateurs u ON p.vendeur_id = u.id
        WHERE p.statut = 'PUBLIEE' AND u.statut = 'actif'
        ORDER BY p.date_publication DESC
        LIMIT 4
    """).fetchall()
    conn.close()

    return render_template(
        "accueil.html",
        nb_produits=nb_produits,
        nb_vendeurs=nb_vendeurs,
        produits_vitrine=produits_vitrine,
    )


# ============================================================
# 2. MODULE MACHINE LEARNING — ESTIMATION DES PRIX (100% PUBLIC)
# ============================================================

@app.route("/estimation", methods=["GET", "POST"])
@app.route("/prediction", methods=["GET", "POST"])
def estimation():
    """Page publique d'estimation des prix agricoles par Machine Learning."""
    resultats = None
    erreur = None

    # Préremplissage optionnel depuis une fiche produit ("Comparer avec l'estimation IA")
    prefill_produit = request.args.get("produit", "").strip()
    prefill_region = request.args.get("region", "").strip()

    if prefill_produit and prefill_produit not in donnees_referentiel["produits"]:
        prefill_produit = trouver_produit_ml(prefill_produit)
    if prefill_region not in donnees_referentiel["regions"]:
        prefill_region = ""

    selection = {
        "produit": prefill_produit,
        "region": prefill_region,
        "marche": "",
        "periode_agricole": "",
        "annee": 2025,
        "mois": 1,
    }

    if request.method == "POST":
        try:
            produit = request.form.get("produit", "").strip()
            region = request.form.get("region", "").strip()
            marche = request.form.get("marche", "").strip()
            periode_agricole = request.form.get("periode_agricole", "").strip()
            annee = request.form.get("annee", "").strip()
            mois = request.form.get("mois", "").strip()

            selection = {
                "produit": produit,
                "region": region,
                "marche": marche,
                "periode_agricole": periode_agricole,
                "annee": int(annee) if annee.isdigit() else 2025,
                "mois": int(mois) if mois.isdigit() else 1,
            }

            if not produit or not region or not marche or not periode_agricole or not annee or not mois:
                raise ValueError("Veuillez renseigner tous les champs du formulaire.")

            annee_int = int(annee)
            mois_int = int(mois)

            if not (1 <= mois_int <= 12):
                raise ValueError("Le mois doit être compris entre 1 et 12.")

            prix_detail, prix_gros = executer_prediction(
                produit, region, marche, periode_agricole, annee_int, mois_int
            )

            mois_nom = next(
                (m["nom"] for m in MOIS_LISTE if m["valeur"] == mois_int),
                f"Mois {mois_int}",
            )

            resultats = {
                "prix_detail": round(prix_detail, 2),
                "prix_gros": round(prix_gros, 2),
                "prix_detail_format": f"{prix_detail:,.0f}".replace(",", " "),
                "prix_gros_format": f"{prix_gros:,.0f}".replace(",", " "),
                "ecart_prix": round(prix_detail - prix_gros, 2),
                "ecart_format": f"{(prix_detail - prix_gros):,.0f}".replace(",", " "),
                "mois_nom": mois_nom,
                "parametres": {
                    "produit": produit,
                    "region": region,
                    "marche": marche,
                    "periode_agricole": periode_agricole,
                    "annee": annee_int,
                    "mois": mois_int,
                },
            }

        except Exception as e:
            logger.error("Erreur lors de la prédiction : %s", str(e))
            erreur = str(e)

    return render_template(
        "estimation.html",
        produits=donnees_referentiel["produits"],
        regions=donnees_referentiel["regions"],
        marches_par_region=donnees_referentiel["marches_par_region"],
        marches_par_region_json=json.dumps(donnees_referentiel["marches_par_region"]),
        periodes_agricoles=donnees_referentiel["periodes_agricoles"],
        mois_liste=MOIS_LISTE,
        annees_liste=ANNEES_LISTE,
        resultats=resultats,
        erreur=erreur,
        selection=selection,
    )


@app.route("/api/predict", methods=["POST"])
def api_predict():
    """Point d'API JSON pour requêtes asynchrones de prédiction."""
    try:
        data = request.get_json(force=True, silent=True) or request.form

        produit = data.get("produit", "").strip()
        region = data.get("region", "").strip()
        marche = data.get("marche", "").strip()
        periode_agricole = data.get("periode_agricole", "").strip()
        annee = data.get("annee")
        mois = data.get("mois")

        champs_manquants = []
        if not produit:
            champs_manquants.append("produit")
        if not region:
            champs_manquants.append("region")
        if not marche:
            champs_manquants.append("marche")
        if not periode_agricole:
            champs_manquants.append("periode_agricole")
        if annee is None or str(annee).strip() == "":
            champs_manquants.append("annee")
        if mois is None or str(mois).strip() == "":
            champs_manquants.append("mois")

        if champs_manquants:
            return jsonify({
                "succes": False,
                "erreur": f"Champs obligatoires manquants : {', '.join(champs_manquants)}"
            }), 400

        annee_int = int(annee)
        mois_int = int(mois)

        if not (1 <= mois_int <= 12):
            return jsonify({
                "succes": False,
                "erreur": "Le mois doit être compris entre 1 (Janvier) et 12 (Décembre)."
            }), 400

        if region not in donnees_referentiel["regions"]:
            return jsonify({
                "succes": False,
                "erreur": f"Région '{region}' non reconnue dans le référentiel."
            }), 400

        prix_detail, prix_gros = executer_prediction(
            produit, region, marche, periode_agricole, annee_int, mois_int
        )

        mois_nom = next(
            (m["nom"] for m in MOIS_LISTE if m["valeur"] == mois_int),
            f"Mois {mois_int}",
        )

        return jsonify({
            "succes": True,
            "resultats": {
                "prix_detail": round(prix_detail, 2),
                "prix_gros": round(prix_gros, 2),
                "prix_detail_format": f"{prix_detail:,.0f}".replace(",", " "),
                "prix_gros_format": f"{prix_gros:,.0f}".replace(",", " "),
                "ecart_prix": round(prix_detail - prix_gros, 2),
                "ecart_format": f"{(prix_detail - prix_gros):,.0f}".replace(",", " "),
                "mois_nom": mois_nom,
                "parametres": {
                    "produit": produit,
                    "region": region,
                    "marche": marche,
                    "periode_agricole": periode_agricole,
                    "annee": annee_int,
                    "mois": mois_int,
                },
                "avertissement": (
                    "Ces estimations reposent sur des modèles de Machine Learning "
                    "entraînés sur des données simulées à but pédagogique. "
                    "Elles ne constituent pas des prix officiels."
                ),
            }
        })

    except Exception as e:
        logger.exception("Erreur API predict : %s", str(e))
        return jsonify({
            "succes": False,
            "erreur": f"Une erreur s'est produite lors du calcul : {str(e)}"
        }), 500


@app.route("/api/marches/<region>", methods=["GET"])
def api_marches_par_region(region):
    """Retourne la liste des marchés correspondant à une région donnée."""
    marches = donnees_referentiel["marches_par_region"].get(region, [])
    return jsonify({"region": region, "marches": marches})


# ============================================================
# 3. MARKETPLACE AGRICOLE PUBLIQUE (PETITES ANNONCES)
# ============================================================

@app.route("/marketplace")
def marketplace():
    """Catalogue public des petites annonces agricoles avec filtres, tri et pagination."""
    recherche = request.args.get("q", "").strip()
    categorie = request.args.get("categorie", "").strip()
    region = request.args.get("region", "").strip()
    departement = request.args.get("departement", "").strip()
    commune = request.args.get("commune", "").strip()
    prix_min = request.args.get("prix_min", "").strip()
    prix_max = request.args.get("prix_max", "").strip()
    tri = request.args.get("tri", "recent").strip()

    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    par_page = 9

    where_clauses = ["p.statut = 'PUBLIEE'", "u.statut = 'actif'"]
    params = []

    if recherche:
        where_clauses.append("(p.nom LIKE ? OR p.description LIKE ? OR p.commune LIKE ? OR p.lieu_disponibilite LIKE ?)")
        motif = f"%{recherche}%"
        params.extend([motif, motif, motif, motif])

    if categorie:
        where_clauses.append("p.categorie = ?")
        params.append(categorie)

    if region:
        where_clauses.append("p.region = ?")
        params.append(region)

    if departement:
        where_clauses.append("p.departement LIKE ?")
        params.append(f"%{departement}%")

    if commune:
        where_clauses.append("p.commune LIKE ?")
        params.append(f"%{commune}%")

    if prix_min:
        try:
            where_clauses.append("p.prix >= ?")
            params.append(float(prix_min))
        except ValueError:
            pass

    if prix_max:
        try:
            where_clauses.append("p.prix <= ?")
            params.append(float(prix_max))
        except ValueError:
            pass

    where_sql = " AND ".join(where_clauses)

    ordre_map = {
        "recent": "p.date_publication DESC",
        "ancien": "p.date_publication ASC",
        "prix_asc": "p.prix ASC",
        "prix_desc": "p.prix DESC",
    }
    order_sql = ordre_map.get(tri, "p.date_publication DESC")

    conn = get_db_connection()

    total_produits = conn.execute(
        f"""SELECT COUNT(*) FROM produits p
            JOIN utilisateurs u ON p.vendeur_id = u.id
            WHERE {where_sql}""",
        params
    ).fetchone()[0]

    total_pages = max(1, math.ceil(total_produits / par_page))
    if page > total_pages:
        page = total_pages
    offset = (page - 1) * par_page

    produits = conn.execute(
        f"""SELECT p.*, u.nom as vendeur_nom, u.prenom as vendeur_prenom,
                   u.nom_commercial as vendeur_commercial, u.verifie as vendeur_verifie,
                   u.statut_certification as vendeur_statut_certification,
                   u.afficher_telephone as vendeur_afficher_tel,
                   (SELECT ROUND(AVG(e.note_globale), 1) FROM evaluations_vendeurs e WHERE e.vendeur_id = u.id) as vendeur_note_moyenne,
                   (SELECT COUNT(*) FROM evaluations_vendeurs e WHERE e.vendeur_id = u.id) as vendeur_nb_avis
            FROM produits p
            JOIN utilisateurs u ON p.vendeur_id = u.id
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?""",
        params + [par_page, offset]
    ).fetchall()

    # Départements et communes disponibles pour suggestions de filtrage
    departements_dispo = [
        r["departement"] for r in conn.execute(
            "SELECT DISTINCT departement FROM produits WHERE statut = 'PUBLIEE' AND departement != '' ORDER BY departement"
        ).fetchall()
    ]
    communes_dispo = [
        r["commune"] for r in conn.execute(
            "SELECT DISTINCT commune FROM produits WHERE statut = 'PUBLIEE' AND commune != '' ORDER BY commune"
        ).fetchall()
    ]

    favoris_ids = set()
    user = get_current_user()
    if user and user["role"] == "acheteur":
        rows = conn.execute("SELECT produit_id FROM favoris WHERE acheteur_id = ?", (user["id"],)).fetchall()
        favoris_ids = {r["produit_id"] for r in rows}

    conn.close()

    return render_template(
        "marketplace.html",
        produits=produits,
        total_produits=total_produits,
        page=page,
        total_pages=total_pages,
        recherche=recherche,
        categorie_active=categorie,
        region_active=region,
        departement_actif=departement,
        commune_active=commune,
        prix_min=prix_min,
        prix_max=prix_max,
        tri_actif=tri,
        departements_dispo=departements_dispo,
        communes_dispo=communes_dispo,
        favoris_ids=favoris_ids,
    )


@app.route("/marketplace/produit/<int:produit_id>")
def produit_detail(produit_id):
    """Fiche détaillée d'une petite annonce agricole."""
    user = get_current_user()
    conn = get_db_connection()

    produit = conn.execute("""
        SELECT p.*, u.nom as vendeur_nom, u.prenom as vendeur_prenom,
               u.nom_commercial as vendeur_commercial, u.presentation as vendeur_presentation,
               u.telephone as vendeur_telephone, u.verifie as vendeur_verifie,
               u.statut_certification as vendeur_statut_certification,
               u.date_certification as vendeur_date_certification,
               u.afficher_telephone as vendeur_afficher_tel, u.statut as vendeur_statut,
               u.date_creation as vendeur_depuis
        FROM produits p
        JOIN utilisateurs u ON p.vendeur_id = u.id
        WHERE p.id = ?
    """, (produit_id,)).fetchone()

    if not produit:
        conn.close()
        flash("Cette annonce n'existe pas ou a été supprimée.", "warning")
        return redirect(url_for("marketplace"))

    # Contrôle de visibilité : seules les annonces PUBLIEE sont publiques
    est_proprietaire = user and user["id"] == produit["vendeur_id"]
    est_admin = user and user["role"] == "admin"
    if (produit["statut"] != "PUBLIEE" or produit["vendeur_statut"] != "actif") and not (est_proprietaire or est_admin):
        conn.close()
        flash("Cette annonce n'est pas disponible publiquement.", "warning")
        return redirect(url_for("marketplace"))

    # Enregistrer la consultation pour l'acheteur connecté
    if user and user["role"] == "acheteur" and produit["statut"] == "PUBLIEE":
        conn.execute("""
            INSERT INTO consultations (utilisateur_id, produit_id, date_consultation)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(utilisateur_id, produit_id) DO UPDATE SET date_consultation = CURRENT_TIMESTAMP
        """, (user["id"], produit_id))
        conn.commit()

    # Galerie d'images supplémentaires
    galerie = conn.execute(
        "SELECT nom_fichier FROM images_produits WHERE produit_id = ? ORDER BY ordre ASC",
        (produit_id,)
    ).fetchall()

    # Produits similaires publiés
    produits_similaires = conn.execute("""
        SELECT p.*, u.nom as vendeur_nom, u.prenom as vendeur_prenom,
               u.nom_commercial as vendeur_commercial, u.verifie as vendeur_verifie
        FROM produits p
        JOIN utilisateurs u ON p.vendeur_id = u.id
        WHERE p.id != ? AND p.statut = 'PUBLIEE' AND u.statut = 'actif'
              AND (p.categorie = ? OR p.region = ?)
        ORDER BY p.date_publication DESC
        LIMIT 3
    """, (produit_id, produit["categorie"], produit["region"])).fetchall()

    est_favori = False
    if user and user["role"] == "acheteur":
        fav = conn.execute(
            "SELECT id FROM favoris WHERE acheteur_id = ? AND produit_id = ?",
            (user["id"], produit_id)
        ).fetchone()
        est_favori = fav is not None

    reputation_vendeur = calculer_reputation_vendeur(produit["vendeur_id"], conn=conn)
    avis_recents = conn.execute("""
        SELECT e.*, u.prenom as acheteur_prenom, u.nom as acheteur_nom, pr.nom as produit_nom
        FROM evaluations_vendeurs e
        JOIN utilisateurs u ON e.acheteur_id = u.id
        JOIN produits pr ON e.produit_id = pr.id
        WHERE e.vendeur_id = ?
        ORDER BY e.date_publication DESC
        LIMIT 3
    """, (produit["vendeur_id"],)).fetchall()

    conn.close()

    # Lien WhatsApp encodé UNIQUEMENT si le vendeur autorise l'affichage de son numéro
    lien_whatsapp = ""
    telephone_visible = ""
    if produit["vendeur_afficher_tel"]:
        tel_brut = produit["telephone_contact"] or produit["vendeur_telephone"]
        telephone_visible = tel_brut
        wa_num = formater_telephone_whatsapp(tel_brut)
        if wa_num:
            texte_wa = (
                f"Bonjour, je vous contacte via AgriPrix au sujet de votre annonce "
                f"\"{produit['nom']}\" ({produit['region']}). Est-elle toujours disponible ?"
            )
            lien_whatsapp = f"https://wa.me/{wa_num}?text={quote(texte_wa)}"

    # Correspondance avec le moteur d'estimation IA
    ml_produit = trouver_produit_ml(produit["nom"])
    ml_region = produit["region"] if produit["region"] in donnees_referentiel["regions"] else ""

    return render_template(
        "produit_detail.html",
        produit=produit,
        galerie=galerie,
        produits_similaires=produits_similaires,
        est_favori=est_favori,
        telephone_visible=telephone_visible,
        lien_whatsapp=lien_whatsapp,
        ml_produit=ml_produit,
        ml_region=ml_region,
        reputation_vendeur=reputation_vendeur,
        avis_recents=avis_recents,
    )


@app.route("/producteur/<int:vendeur_id>")
def profil_vendeur_public(vendeur_id):
    """Fiche publique d'un producteur / vendeur avec sa réputation, avis et annonces."""
    conn = get_db_connection()
    vendeur = conn.execute("""
        SELECT id, nom, prenom, nom_commercial, presentation, region, departement, commune,
               telephone, afficher_telephone, verifie, statut_certification, date_certification,
               date_verification, date_creation, statut
        FROM utilisateurs
        WHERE id = ? AND role = 'vendeur' AND statut = 'actif'
    """, (vendeur_id,)).fetchone()

    if not vendeur:
        conn.close()
        flash("Ce profil producteur est introuvable.", "warning")
        return redirect(url_for("marketplace"))

    annonces = conn.execute("""
        SELECT p.*, u.nom as vendeur_nom, u.prenom as vendeur_prenom,
               u.nom_commercial as vendeur_commercial, u.verifie as vendeur_verifie,
               u.statut_certification as vendeur_statut_certification,
               (SELECT ROUND(AVG(e.note_globale), 1) FROM evaluations_vendeurs e WHERE e.vendeur_id = u.id) as vendeur_note_moyenne,
               (SELECT COUNT(*) FROM evaluations_vendeurs e WHERE e.vendeur_id = u.id) as vendeur_nb_avis
        FROM produits p
        JOIN utilisateurs u ON p.vendeur_id = u.id
        WHERE p.vendeur_id = ? AND p.statut = 'PUBLIEE'
        ORDER BY p.date_publication DESC
    """, (vendeur_id,)).fetchall()

    reputation_vendeur = calculer_reputation_vendeur(vendeur_id, conn=conn)
    avis_publics = conn.execute("""
        SELECT e.*, u.prenom as acheteur_prenom, u.nom as acheteur_nom, p.nom as produit_nom
        FROM evaluations_vendeurs e
        JOIN utilisateurs u ON e.acheteur_id = u.id
        JOIN produits p ON e.produit_id = p.id
        WHERE e.vendeur_id = ?
        ORDER BY e.date_publication DESC
    """, (vendeur_id,)).fetchall()
    conn.close()

    return render_template(
        "profil_vendeur.html",
        vendeur=vendeur,
        annonces=annonces,
        reputation_vendeur=reputation_vendeur,
        avis_publics=avis_publics,
    )


@app.route("/marketplace/produit/<int:produit_id>/signaler", methods=["POST"])
def signaler_annonce(produit_id):
    """Permet de signaler une annonce suspecte ou inappropriée à la modération."""
    motif = request.form.get("motif", "").strip()
    details = request.form.get("details", "").strip()

    if not motif:
        flash("Veuillez choisir un motif de signalement.", "danger")
        return redirect(url_for("produit_detail", produit_id=produit_id))

    conn = get_db_connection()
    produit = conn.execute("SELECT id, nom FROM produits WHERE id = ?", (produit_id,)).fetchone()
    if not produit:
        conn.close()
        flash("Annonce introuvable.", "danger")
        return redirect(url_for("marketplace"))

    user = get_current_user()
    user_id = user["id"] if user else None

    conn.execute("""
        INSERT INTO signalements (produit_id, utilisateur_id, motif, details, statut)
        VALUES (?, ?, ?, ?, 'OUVERT')
    """, (produit_id, user_id, motif, details))
    conn.commit()
    conn.close()

    flash("Merci. Votre signalement a bien été transmis à l'équipe de modération.", "info")
    return redirect(url_for("produit_detail", produit_id=produit_id))


# ============================================================
# 4. AUTHENTIFICATION (INSCRIPTION, CONNEXION, DÉCONNEXION)
# ============================================================

@app.route("/inscription", methods=["GET", "POST"])
def inscription():
    """Inscription sécurisée pour Paysans / Vendeurs et Acheteurs."""
    if get_current_user():
        return redirect(url_for("index"))

    role_choisi = request.args.get("role", "vendeur").strip().lower()
    if role_choisi not in ROLES_INSCRIPTION_AUTORISES:
        role_choisi = "vendeur"

    if request.method == "POST":
        nom = request.form.get("nom", "").strip()
        prenom = request.form.get("prenom", "").strip()
        email = request.form.get("email", "").strip().lower()
        telephone = request.form.get("telephone", "").strip()
        role = request.form.get("role", "").strip().lower()
        region = request.form.get("region", "").strip()
        departement = request.form.get("departement", "").strip()
        commune = request.form.get("commune", "").strip()
        mot_de_passe = request.form.get("mot_de_passe", "")
        confirmation = request.form.get("confirmation", "")

        # RÈGLE DE SÉCURITÉ CRITIQUE : Seuls "vendeur" et "acheteur" sont permis
        if role not in ROLES_INSCRIPTION_AUTORISES:
            flash("Tentative d'inscription non autorisée. Rôle invalide.", "danger")
            return redirect(url_for("inscription"))

        erreurs = []
        if not nom or not prenom:
            erreurs.append("Le nom et le prénom sont obligatoires.")
        if not valider_format_email(email):
            erreurs.append("L'adresse email saisie est invalide.")
        if not valider_format_telephone(telephone):
            erreurs.append("Le numéro de téléphone est invalide. Format attendu : 9 chiffres (ex: 77 123 45 67 ou +221...).")
        if not region or region not in REGIONS_SENEGAL:
            erreurs.append("Veuillez sélectionner une région valide du Sénégal.")
        if not departement:
            erreurs.append("Le département est obligatoire.")
        if len(mot_de_passe) < 8:
            erreurs.append("Le mot de passe doit comporter au moins 8 caractères.")
        if mot_de_passe != confirmation:
            erreurs.append("La confirmation ne correspond pas au mot de passe saisi.")

        if erreurs:
            for err in erreurs:
                flash(err, "danger")
            return render_template("inscription.html", role_choisi=role, form_data=request.form)

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM utilisateurs WHERE email = ?", (email,))
        if cursor.fetchone():
            conn.close()
            flash("Cette adresse email est déjà associée à un compte AgriPrix.", "danger")
            return render_template("inscription.html", role_choisi=role, form_data=request.form)

        mdp_hash = hacher_mot_de_passe(mot_de_passe)
        cursor.execute("""
            INSERT INTO utilisateurs (nom, prenom, email, telephone, mot_de_passe_hash, role, region, departement, commune, statut)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'actif')
        """, (nom, prenom, email, telephone, mdp_hash, role, region, departement, commune))
        conn.commit()
        nouvel_id = cursor.lastrowid
        conn.close()

        session["user_id"] = nouvel_id
        session["user_nom"] = nom
        session["user_prenom"] = prenom
        session["user_role"] = role
        session["user_email"] = email

        flash(f"Bienvenue sur AgriPrix, {prenom} ! Votre compte a été créé avec succès.", "success")
        if role == "vendeur":
            return redirect(url_for("vendeur_dashboard"))
        return redirect(url_for("acheteur_dashboard"))

    return render_template("inscription.html", role_choisi=role_choisi, form_data={})


@app.route("/connexion", methods=["GET", "POST"])
def connexion():
    """Connexion avec redirection automatique selon le rôle."""
    user_connecte = get_current_user()
    if user_connecte:
        if user_connecte["role"] == "vendeur":
            return redirect(url_for("vendeur_dashboard"))
        elif user_connecte["role"] == "acheteur":
            return redirect(url_for("acheteur_dashboard"))
        elif user_connecte["role"] == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("index"))

    next_page = request.args.get("next")

    if request.method == "POST":
        identifiant = request.form.get("identifiant", "").strip().lower()
        mot_de_passe = request.form.get("mot_de_passe", "")

        if not identifiant or not mot_de_passe:
            flash("Veuillez renseigner votre email et mot de passe.", "danger")
            return render_template("connexion.html", identifiant=identifiant)

        conn = get_db_connection()
        user = conn.execute(
            "SELECT * FROM utilisateurs WHERE email = ?", (identifiant,)
        ).fetchone()
        conn.close()

        if not user or not verifier_mot_de_passe(mot_de_passe, user["mot_de_passe_hash"]):
            flash("Identifiant ou mot de passe incorrect.", "danger")
            return render_template("connexion.html", identifiant=identifiant)

        if user["statut"] == "suspendu":
            flash("Votre compte a été suspendu par un administrateur. Contactez le support AgriPrix.", "danger")
            return render_template("connexion.html", identifiant=identifiant)

        session["user_id"] = user["id"]
        session["user_nom"] = user["nom"]
        session["user_prenom"] = user["prenom"]
        session["user_role"] = user["role"]
        session["user_email"] = user["email"]

        flash(f"Ravi de vous revoir, {user['prenom']} !", "success")

        if next_page and next_page.startswith("/") and not next_page.startswith("//"):
            return redirect(next_page)

        if user["role"] == "vendeur":
            return redirect(url_for("vendeur_dashboard"))
        elif user["role"] == "acheteur":
            return redirect(url_for("acheteur_dashboard"))
        elif user["role"] == "admin":
            return redirect(url_for("admin_dashboard"))

        return redirect(url_for("index"))

    return render_template("connexion.html")


@app.route("/deconnexion")
def deconnexion():
    """Déconnexion sécurisée de la session utilisateur."""
    session.clear()
    flash("Vous avez été déconnecté avec succès.", "info")
    return redirect(url_for("connexion"))


@app.route("/mot-de-passe-oublie")
def mot_de_passe_oublie():
    """Page d'assistance pour réinitialisation du mot de passe."""
    return render_template("mot_de_passe_oublie.html")


# ============================================================
# 5. MESSAGERIE SÉCURISÉE DE MISE EN RELATION (ACHETEUR / VENDEUR)
# ============================================================

@app.route("/messages/<int:contact_id>")
@login_required
def conversation_detail(contact_id):
    """Affiche une conversation privée entre l'acheteur et le vendeur concernés."""
    user = get_current_user()
    conn = get_db_connection()

    contact = conn.execute("""
        SELECT c.*, p.nom as produit_nom, p.prix as produit_prix, p.unite as produit_unite,
               p.region as produit_region, p.image as produit_image, p.statut as produit_statut,
               ua.nom as acheteur_nom, ua.prenom as acheteur_prenom, ua.telephone as acheteur_tel,
               uv.nom as vendeur_nom, uv.prenom as vendeur_prenom, uv.nom_commercial as vendeur_commercial,
               uv.telephone as vendeur_tel, uv.afficher_telephone as vendeur_afficher_tel
        FROM contacts c
        JOIN produits p ON c.produit_id = p.id
        JOIN utilisateurs ua ON c.acheteur_id = ua.id
        JOIN utilisateurs uv ON c.vendeur_id = uv.id
        WHERE c.id = ?
    """, (contact_id,)).fetchone()

    if not contact:
        conn.close()
        flash("Conversation introuvable.", "warning")
        return redirect(url_for("index"))

    # CONTRÔLE D'ACCÈS STRICT : seuls l'acheteur et le vendeur concernés y ont accès
    if user["id"] not in (contact["acheteur_id"], contact["vendeur_id"]):
        conn.close()
        flash("Accès refusé : vous n'êtes pas autorisé à consulter cette conversation.", "danger")
        if user["role"] == "acheteur":
            return redirect(url_for("acheteur_demandes"))
        elif user["role"] == "vendeur":
            return redirect(url_for("vendeur_demandes"))
        return redirect(url_for("index"))

    # Marquer comme LU lorsque le vendeur ouvre un message NON_LU
    if user["id"] == contact["vendeur_id"] and contact["statut"] == "NON_LU":
        conn.execute("UPDATE contacts SET statut = 'LU' WHERE id = ?", (contact_id,))
        conn.commit()
        contact = dict(contact)
        contact["statut"] = "LU"

    reponses = conn.execute("""
        SELECT m.*, u.nom as expediteur_nom, u.prenom as expediteur_prenom, u.role as expediteur_role
        FROM messages m
        JOIN utilisateurs u ON m.expediteur_id = u.id
        WHERE m.contact_id = ?
        ORDER BY m.date_envoi ASC
    """, (contact_id,)).fetchall()

    evaluation_existante = conn.execute(
        "SELECT * FROM evaluations_vendeurs WHERE contact_id = ?", (contact_id,)
    ).fetchone()

    peut_evaluer = False
    raison_non_eligible = ""
    if user["role"] == "acheteur" and user["id"] == contact["acheteur_id"]:
        peut_evaluer, raison_non_eligible = contact_est_eligible_evaluation(contact, user["id"], conn=conn)

    conn.close()

    return render_template(
        "conversation.html",
        contact=contact,
        reponses=reponses,
        evaluation_existante=evaluation_existante,
        peut_evaluer=peut_evaluer,
        raison_non_eligible=raison_non_eligible,
    )


@app.route("/messages/<int:contact_id>/repondre", methods=["POST"])
@login_required
def conversation_repondre(contact_id):
    """Envoie une réponse dans une conversation existante."""
    user = get_current_user()
    contenu = request.form.get("contenu", "").strip()

    if not contenu:
        flash("Veuillez saisir un message avant d'envoyer.", "danger")
        return redirect(url_for("conversation_detail", contact_id=contact_id))

    conn = get_db_connection()
    contact = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    if not contact or user["id"] not in (contact["acheteur_id"], contact["vendeur_id"]):
        conn.close()
        flash("Accès refusé à cette conversation.", "danger")
        return redirect(url_for("index"))

    conn.execute(
        "INSERT INTO messages (contact_id, expediteur_id, contenu) VALUES (?, ?, ?)",
        (contact_id, user["id"], contenu)
    )

    nouveau_statut = "REPONDU" if user["id"] == contact["vendeur_id"] else "NON_LU"
    conn.execute(
        "UPDATE contacts SET statut = ?, date_mise_a_jour = CURRENT_TIMESTAMP WHERE id = ?",
        (nouveau_statut, contact_id)
    )
    conn.commit()
    conn.close()

    flash("Votre message a été envoyé.", "success")
    return redirect(url_for("conversation_detail", contact_id=contact_id))


@app.route("/messages/<int:contact_id>/statut", methods=["POST"])
@login_required
def conversation_changer_statut(contact_id):
    """Permet de changer le statut d'une demande (LU, REPONDU, ARCHIVE)."""
    user = get_current_user()
    nouveau_statut = request.form.get("statut", "").strip().upper()
    if nouveau_statut not in STATUTS_MESSAGE:
        flash("Statut de message invalide.", "danger")
        return redirect(url_for("conversation_detail", contact_id=contact_id))

    conn = get_db_connection()
    contact = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    if not contact or user["id"] not in (contact["acheteur_id"], contact["vendeur_id"]):
        conn.close()
        flash("Accès refusé.", "danger")
        return redirect(url_for("index"))

    conn.execute(
        "UPDATE contacts SET statut = ?, date_mise_a_jour = CURRENT_TIMESTAMP WHERE id = ?",
        (nouveau_statut, contact_id)
    )
    conn.commit()
    conn.close()

    flash(f"Statut de la conversation mis à jour : {nouveau_statut}.", "info")
    if user["role"] == "vendeur":
        return redirect(url_for("vendeur_demandes"))
    return redirect(url_for("acheteur_demandes"))


@app.route("/messages/<int:contact_id>/declarer-transaction", methods=["POST"])
@login_required
def conversation_declarer_transaction(contact_id):
    """Permet à l'acheteur ou au vendeur de déclarer que la transaction réelle a eu lieu."""
    user = get_current_user()
    conn = get_db_connection()
    contact = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()

    if not contact or user["id"] not in (contact["acheteur_id"], contact["vendeur_id"]):
        conn.close()
        flash("Accès refusé à cette conversation.", "danger")
        return redirect(url_for("index"))

    if user["id"] == contact["acheteur_id"]:
        conn.execute(
            "UPDATE contacts SET transaction_declaree_acheteur = 1, date_transaction_declaree = CURRENT_TIMESTAMP WHERE id = ?",
            (contact_id,)
        )
    else:
        conn.execute(
            "UPDATE contacts SET transaction_declaree_vendeur = 1, date_transaction_declaree = CURRENT_TIMESTAMP WHERE id = ?",
            (contact_id,)
        )
    conn.commit()
    conn.close()

    flash("Déclaration enregistrée. Lorsque les deux parties confirment, l'échange est marqué comme transaction déclarée réalisée.", "success")
    return redirect(url_for("conversation_detail", contact_id=contact_id))


@app.route("/messages/<int:contact_id>/evaluer", methods=["GET", "POST"])
@role_required("acheteur")
def evaluer_vendeur(contact_id):
    """Permet à un acheteur authentifié d'évaluer un vendeur après un échange éligible."""
    user = get_current_user()
    conn = get_db_connection()

    contact = conn.execute("""
        SELECT c.*, p.nom as produit_nom, p.region as produit_region,
               uv.nom as vendeur_nom, uv.prenom as vendeur_prenom, uv.nom_commercial as vendeur_commercial
        FROM contacts c
        JOIN produits p ON c.produit_id = p.id
        JOIN utilisateurs uv ON c.vendeur_id = uv.id
        WHERE c.id = ?
    """, (contact_id,)).fetchone()

    eligible, raison = contact_est_eligible_evaluation(contact, user["id"], conn=conn)
    if not eligible:
        conn.close()
        flash(raison, "warning")
        return redirect(url_for("acheteur_demandes"))

    type_exp = type_experience_pour_contact(contact)

    if request.method == "POST":
        try:
            note_globale = int(request.form.get("note_globale", 0))
            note_engagements = int(request.form.get("note_engagements", 0))
            note_qualite = int(request.form.get("note_qualite", 0))
            note_disponibilite = int(request.form.get("note_disponibilite", 0))
            note_communication = int(request.form.get("note_communication", 0))
        except (ValueError, TypeError):
            conn.close()
            flash("Toutes les notes doivent être des nombres entiers entre 1 et 5.", "danger")
            return redirect(url_for("evaluer_vendeur", contact_id=contact_id))

        for n in (note_globale, note_engagements, note_qualite, note_disponibilite, note_communication):
            if not (1 <= n <= 5):
                conn.close()
                flash("Chaque note doit être comprise entre 1 et 5 étoiles.", "danger")
                return redirect(url_for("evaluer_vendeur", contact_id=contact_id))

        commentaire = request.form.get("commentaire", "").strip()[:1000]

        conn.execute("""
            INSERT INTO evaluations_vendeurs (
                contact_id, produit_id, acheteur_id, vendeur_id, type_experience,
                note_globale, note_engagements, note_qualite, note_disponibilite,
                note_communication, commentaire
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            contact_id, contact["produit_id"], user["id"], contact["vendeur_id"],
            type_exp, note_globale, note_engagements, note_qualite,
            note_disponibilite, note_communication, commentaire
        ))
        conn.commit()

        # Recalculer l'éligibilité du vendeur (sans jamais certifier automatiquement)
        synchroniser_eligibilite(contact["vendeur_id"], conn=conn)
        conn.close()

        flash("Merci ! Votre évaluation a bien été publiée et prise en compte dans la réputation du vendeur.", "success")
        return redirect(url_for("conversation_detail", contact_id=contact_id))

    conn.close()
    return render_template("evaluer_vendeur.html", contact=contact, type_experience=type_exp)


# ============================================================
# 6. ESPACE PAYSAN / VENDEUR (ANNONCES, STOCK, MESSAGES, PROFIL)
# ============================================================

@app.route("/vendeur/dashboard")
@role_required("vendeur")
def vendeur_dashboard():
    """Tableau de bord du producteur / vendeur."""
    user = get_current_user()
    conn = get_db_connection()

    nb_total = conn.execute("SELECT COUNT(*) FROM produits WHERE vendeur_id = ?", (user["id"],)).fetchone()[0]
    nb_publiees = conn.execute("SELECT COUNT(*) FROM produits WHERE vendeur_id = ? AND statut = 'PUBLIEE'", (user["id"],)).fetchone()[0]
    nb_en_attente = conn.execute("SELECT COUNT(*) FROM produits WHERE vendeur_id = ? AND statut = 'EN_ATTENTE'", (user["id"],)).fetchone()[0]
    nb_suspendues = conn.execute("SELECT COUNT(*) FROM produits WHERE vendeur_id = ? AND statut = 'SUSPENDUE'", (user["id"],)).fetchone()[0]
    nb_vendues = conn.execute("SELECT COUNT(*) FROM produits WHERE vendeur_id = ? AND statut = 'VENDUE'", (user["id"],)).fetchone()[0]
    nb_refusees = conn.execute("SELECT COUNT(*) FROM produits WHERE vendeur_id = ? AND statut = 'REFUSEE'", (user["id"],)).fetchone()[0]
    nb_contacts = conn.execute("SELECT COUNT(*) FROM contacts WHERE vendeur_id = ?", (user["id"],)).fetchone()[0]
    nb_non_lus = conn.execute("SELECT COUNT(*) FROM contacts WHERE vendeur_id = ? AND statut = 'NON_LU'", (user["id"],)).fetchone()[0]

    derniers_produits = conn.execute("""
        SELECT * FROM produits
        WHERE vendeur_id = ?
        ORDER BY date_publication DESC
        LIMIT 5
    """, (user["id"],)).fetchall()

    derniers_contacts = conn.execute("""
        SELECT c.*, p.nom as produit_nom, u.nom as acheteur_nom, u.prenom as acheteur_prenom, u.telephone as acheteur_tel
        FROM contacts c
        JOIN produits p ON c.produit_id = p.id
        JOIN utilisateurs u ON c.acheteur_id = u.id
        WHERE c.vendeur_id = ?
        ORDER BY COALESCE(c.date_mise_a_jour, c.date_creation) DESC
        LIMIT 5
    """, (user["id"],)).fetchall()

    conn.close()

    return render_template(
        "vendeur/dashboard.html",
        nb_total=nb_total,
        nb_actifs=nb_publiees,
        nb_publiees=nb_publiees,
        nb_en_attente=nb_en_attente,
        nb_suspendues=nb_suspendues,
        nb_vendues=nb_vendues,
        nb_refusees=nb_refusees,
        nb_contacts=nb_contacts,
        nb_non_lus=nb_non_lus,
        derniers_produits=derniers_produits,
        derniers_contacts=derniers_contacts,
    )


@app.route("/vendeur/produits")
@role_required("vendeur")
def vendeur_produits():
    """Liste et gestion des annonces publiées par le vendeur connecté."""
    user = get_current_user()
    statut_filtre = request.args.get("statut", "").strip().upper()

    conn = get_db_connection()
    if statut_filtre in STATUTS_ANNONCE:
        produits = conn.execute("""
            SELECT * FROM produits
            WHERE vendeur_id = ? AND statut = ?
            ORDER BY date_publication DESC
        """, (user["id"], statut_filtre)).fetchall()
    else:
        produits = conn.execute("""
            SELECT * FROM produits
            WHERE vendeur_id = ?
            ORDER BY date_publication DESC
        """, (user["id"],)).fetchall()
    conn.close()

    return render_template("vendeur/produits.html", produits=produits, statut_filtre=statut_filtre)


@app.route("/vendeur/produits/ajouter", methods=["GET", "POST"])
@role_required("vendeur")
def vendeur_produit_ajouter():
    """Publication d'une nouvelle petite annonce agricole (soumise en attente de validation)."""
    user = get_current_user()

    if request.method == "POST":
        nom = request.form.get("nom", "").strip()
        categorie = request.form.get("categorie", "").strip()
        description = request.form.get("description", "").strip()
        quantite = request.form.get("quantite", "").strip()
        unite = request.form.get("unite", "").strip()
        unite_autre = request.form.get("unite_autre", "").strip()
        prix = request.form.get("prix", "").strip()
        region = request.form.get("region", "").strip()
        departement = request.form.get("departement", "").strip()
        commune = request.form.get("commune", "").strip()
        lieu_disponibilite = request.form.get("lieu_disponibilite", "").strip()
        telephone_contact = request.form.get("telephone_contact", "").strip() or user["telephone"]

        if unite == "Autre":
            if not unite_autre:
                flash("Veuillez préciser l'unité de vente lorsque vous sélectionnez 'Autre'.", "danger")
                return render_template("vendeur/produit_form.html", produit=request.form, action="ajouter")
            unite_finale = unite_autre
        else:
            unite_finale = unite

        if not nom or not categorie or not description or not quantite or not unite_finale or not prix or not region or not departement or not commune:
            flash("Veuillez remplir tous les champs obligatoires (*).", "danger")
            return render_template("vendeur/produit_form.html", produit=request.form, action="ajouter")

        try:
            quantite_val = float(quantite)
            prix_val = float(prix)
            if quantite_val <= 0 or prix_val <= 0:
                raise ValueError()
        except ValueError:
            flash("La quantité et le prix doivent être des nombres strictement positifs.", "danger")
            return render_template("vendeur/produit_form.html", produit=request.form, action="ajouter")

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO produits (
                vendeur_id, nom, categorie, description, quantite, unite, unite_autre,
                prix, region, departement, commune, lieu_disponibilite,
                image, telephone_contact, statut
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'default_product.svg', ?, 'EN_ATTENTE')
        """, (
            user["id"], nom, categorie, description, quantite_val, unite_finale, unite_autre,
            prix_val, region, departement, commune, lieu_disponibilite, telephone_contact
        ))
        nouveau_id = cursor.lastrowid
        conn.commit()
        conn.close()

        # Enregistrement des photos téléversées (champ 'image' ou 'images')
        fichiers = request.files.getlist("images") or request.files.getlist("image")
        nom_image = enregistrer_images_produit(fichiers, nouveau_id)
        if nom_image != "default_product.svg":
            conn = get_db_connection()
            conn.execute("UPDATE produits SET image = ? WHERE id = ?", (nom_image, nouveau_id))
            conn.commit()
            conn.close()

        flash("Votre annonce a été soumise avec succès ! Elle est en attente de validation par l'administration.", "success")
        return redirect(url_for("vendeur_produits"))

    produit_initial = {
        "region": user["region"],
        "departement": user["departement"],
        "commune": user.get("commune", ""),
        "telephone_contact": user["telephone"],
    }
    return render_template("vendeur/produit_form.html", produit=produit_initial, action="ajouter")


@app.route("/vendeur/produits/modifier/<int:produit_id>", methods=["GET", "POST"])
@role_required("vendeur")
def vendeur_produit_modifier(produit_id):
    """Modification d'une annonce (uniquement les propres annonces du vendeur)."""
    user = get_current_user()
    conn = get_db_connection()
    produit = conn.execute(
        "SELECT * FROM produits WHERE id = ? AND vendeur_id = ?",
        (produit_id, user["id"])
    ).fetchone()

    if not produit:
        conn.close()
        flash("Produit introuvable ou vous n'avez pas l'autorisation de le modifier.", "danger")
        return redirect(url_for("vendeur_produits"))

    if request.method == "POST":
        nom = request.form.get("nom", "").strip()
        categorie = request.form.get("categorie", "").strip()
        description = request.form.get("description", "").strip()
        quantite = request.form.get("quantite", "").strip()
        unite = request.form.get("unite", "").strip()
        unite_autre = request.form.get("unite_autre", "").strip()
        prix = request.form.get("prix", "").strip()
        region = request.form.get("region", "").strip()
        departement = request.form.get("departement", "").strip()
        commune = request.form.get("commune", "").strip()
        lieu_disponibilite = request.form.get("lieu_disponibilite", "").strip()
        telephone_contact = request.form.get("telephone_contact", "").strip()

        if unite == "Autre":
            if not unite_autre:
                conn.close()
                flash("Veuillez préciser l'unité de vente.", "danger")
                return render_template("vendeur/produit_form.html", produit=request.form, action="modifier", produit_id=produit_id)
            unite_finale = unite_autre
        else:
            unite_finale = unite

        if not nom or not categorie or not quantite or not unite_finale or not prix or not region or not departement:
            conn.close()
            flash("Veuillez remplir tous les champs obligatoires (*).", "danger")
            return render_template("vendeur/produit_form.html", produit=request.form, action="modifier", produit_id=produit_id)

        try:
            quantite_val = float(quantite)
            prix_val = float(prix)
            if quantite_val <= 0 or prix_val <= 0:
                raise ValueError()
        except ValueError:
            conn.close()
            flash("La quantité et le prix doivent être des valeurs strictement positives.", "danger")
            return render_template("vendeur/produit_form.html", produit=request.form, action="modifier", produit_id=produit_id)

        nouveau_statut = produit["statut"]
        motif_refus = produit["motif_refus"]
        # Si une annonce refusée est corrigée par le vendeur, elle repasse en attente de validation
        if produit["statut"] == "REFUSEE":
            nouveau_statut = "EN_ATTENTE"
            motif_refus = ""

        conn.execute("""
            UPDATE produits
            SET nom = ?, categorie = ?, description = ?, quantite = ?, unite = ?, unite_autre = ?,
                prix = ?, region = ?, departement = ?, commune = ?, lieu_disponibilite = ?,
                telephone_contact = ?, statut = ?, motif_refus = ?, date_modification = CURRENT_TIMESTAMP
            WHERE id = ? AND vendeur_id = ?
        """, (
            nom, categorie, description, quantite_val, unite_finale, unite_autre,
            prix_val, region, departement, commune, lieu_disponibilite,
            telephone_contact, nouveau_statut, motif_refus,
            produit_id, user["id"]
        ))
        conn.commit()
        conn.close()

        fichiers = request.files.getlist("images") or request.files.getlist("image")
        nom_image = enregistrer_images_produit(fichiers, produit_id, produit["image"])
        if nom_image != produit["image"]:
            conn = get_db_connection()
            conn.execute("UPDATE produits SET image = ? WHERE id = ?", (nom_image, produit_id))
            conn.commit()
            conn.close()

        flash("Votre annonce a été mise à jour avec succès !", "success")
        return redirect(url_for("vendeur_produits"))

    conn.close()
    return render_template("vendeur/produit_form.html", produit=dict(produit), action="modifier", produit_id=produit_id)


@app.route("/vendeur/produits/statut/<int:produit_id>", methods=["POST"])
@role_required("vendeur")
def vendeur_produit_statut(produit_id):
    """Permet au vendeur de mettre en pause, marquer comme vendu ou réactiver son annonce."""
    user = get_current_user()
    cible = request.form.get("statut", "").strip().upper()

    conn = get_db_connection()
    produit = conn.execute(
        "SELECT id, nom, statut FROM produits WHERE id = ? AND vendeur_id = ?",
        (produit_id, user["id"])
    ).fetchone()

    if not produit:
        conn.close()
        flash("Annonce introuvable ou action non autorisée.", "danger")
        return redirect(url_for("vendeur_produits"))

    statut_actuel = produit["statut"]
    transitions_autorisees = {
        "PUBLIEE": {"SUSPENDUE", "VENDUE"},
        "SUSPENDUE": {"PUBLIEE", "VENDUE"},
        "VENDUE": {"PUBLIEE"},
        "EXPIREE": {"EN_ATTENTE"},
        "REFUSEE": {"EN_ATTENTE"},
        "EN_ATTENTE": {"SUSPENDUE"},
    }

    if cible not in transitions_autorisees.get(statut_actuel, set()):
        conn.close()
        flash("Ce changement de statut n'est pas autorisé pour cette annonce.", "warning")
        return redirect(url_for("vendeur_produits"))

    conn.execute(
        "UPDATE produits SET statut = ?, date_modification = CURRENT_TIMESTAMP WHERE id = ? AND vendeur_id = ?",
        (cible, produit_id, user["id"])
    )
    conn.commit()
    conn.close()

    libelles = {
        "PUBLIEE": "Annonce réactivée et de nouveau visible sur la Marketplace.",
        "SUSPENDUE": "Annonce mise en pause.",
        "VENDUE": "Produit déclaré vendu. L'annonce a été retirée des offres disponibles.",
        "EN_ATTENTE": "Annonce soumise de nouveau pour validation.",
    }
    flash(libelles.get(cible, "Statut mis à jour."), "info")
    return redirect(url_for("vendeur_produits"))


@app.route("/vendeur/produits/toggle/<int:produit_id>", methods=["POST"])
@role_required("vendeur")
def vendeur_produit_toggle(produit_id):
    """Bascule entre PUBLIEE et SUSPENDUE pour sa propre annonce."""
    user = get_current_user()
    conn = get_db_connection()
    produit = conn.execute(
        "SELECT statut FROM produits WHERE id = ? AND vendeur_id = ?",
        (produit_id, user["id"])
    ).fetchone()

    if not produit:
        conn.close()
        flash("Produit introuvable.", "danger")
        return redirect(url_for("vendeur_produits"))

    if produit["statut"] not in ("PUBLIEE", "SUSPENDUE"):
        conn.close()
        flash("Cette annonce doit être validée avant de pouvoir être activée.", "warning")
        return redirect(url_for("vendeur_produits"))

    nouveau_statut = "SUSPENDUE" if produit["statut"] == "PUBLIEE" else "PUBLIEE"
    conn.execute(
        "UPDATE produits SET statut = ?, date_modification = CURRENT_TIMESTAMP WHERE id = ? AND vendeur_id = ?",
        (nouveau_statut, produit_id, user["id"])
    )
    conn.commit()
    conn.close()

    message = "Annonce activée et visible sur la Marketplace." if nouveau_statut == "PUBLIEE" else "Annonce mise en pause."
    flash(message, "info")
    return redirect(url_for("vendeur_produits"))


@app.route("/vendeur/produits/supprimer/<int:produit_id>", methods=["POST"])
@role_required("vendeur")
def vendeur_produit_supprimer(produit_id):
    """Suppression sécurisée de sa propre annonce."""
    user = get_current_user()
    conn = get_db_connection()
    res = conn.execute(
        "DELETE FROM produits WHERE id = ? AND vendeur_id = ?",
        (produit_id, user["id"])
    )
    conn.commit()
    conn.close()

    if res.rowcount > 0:
        flash("L'annonce a été définitivement supprimée.", "info")
    else:
        flash("Action non autorisée ou produit introuvable.", "danger")
    return redirect(url_for("vendeur_produits"))


@app.route("/vendeur/demandes")
@app.route("/vendeur/messages")
@role_required("vendeur")
def vendeur_demandes():
    """Consulte toutes les demandes et conversations reçues des acheteurs."""
    user = get_current_user()
    statut_filtre = request.args.get("statut", "").strip().upper()

    conn = get_db_connection()
    query = """
        SELECT c.*, p.nom as produit_nom, u.nom as acheteur_nom, u.prenom as acheteur_prenom,
               u.telephone as acheteur_telephone, u.email as acheteur_email,
               (SELECT COUNT(*) FROM messages m WHERE m.contact_id = c.id) as nb_reponses
        FROM contacts c
        JOIN produits p ON c.produit_id = p.id
        JOIN utilisateurs u ON c.acheteur_id = u.id
        WHERE c.vendeur_id = ?
    """
    params = [user["id"]]
    if statut_filtre in STATUTS_MESSAGE:
        query += " AND c.statut = ?"
        params.append(statut_filtre)
    query += " ORDER BY COALESCE(c.date_mise_a_jour, c.date_creation) DESC"

    demandes = conn.execute(query, params).fetchall()
    conn.close()

    return render_template("vendeur/demandes.html", demandes=demandes, statut_filtre=statut_filtre)


@app.route("/vendeur/profil", methods=["GET", "POST"])
@role_required("vendeur")
def vendeur_profil():
    """Gestion du profil public et des préférences de confidentialité du vendeur."""
    user = get_current_user()

    if request.method == "POST":
        nom_commercial = request.form.get("nom_commercial", "").strip()
        presentation = request.form.get("presentation", "").strip()
        region = request.form.get("region", "").strip()
        departement = request.form.get("departement", "").strip()
        commune = request.form.get("commune", "").strip()
        telephone = request.form.get("telephone", "").strip()
        afficher_telephone = 1 if request.form.get("afficher_telephone") == "1" else 0

        if not region or region not in REGIONS_SENEGAL or not departement:
            flash("Veuillez indiquer une région et un département valides.", "danger")
            return redirect(url_for("vendeur_profil"))

        if not valider_format_telephone(telephone):
            flash("Numéro de téléphone invalide.", "danger")
            return redirect(url_for("vendeur_profil"))

        conn = get_db_connection()
        conn.execute("""
            UPDATE utilisateurs
            SET nom_commercial = ?, presentation = ?, region = ?, departement = ?,
                commune = ?, telephone = ?, afficher_telephone = ?
            WHERE id = ?
        """, (nom_commercial, presentation, region, departement, commune, telephone, afficher_telephone, user["id"]))
        conn.commit()
        conn.close()

        flash("Votre profil producteur a été mis à jour.", "success")
        return redirect(url_for("vendeur_profil"))

    return render_template("vendeur/profil.html", vendeur=user)


@app.route("/vendeur/reputation")
@role_required("vendeur")
def vendeur_reputation():
    """Rubrique 'Ma réputation' dans l'espace vendeur."""
    user = get_current_user()
    conn = get_db_connection()

    statut_cert, reputation = synchroniser_eligibilite(user["id"], conn=conn)
    vendeur_info = conn.execute(
        "SELECT statut_certification, date_certification, motif_certification FROM utilisateurs WHERE id = ?",
        (user["id"],)
    ).fetchone()

    avis = conn.execute("""
        SELECT e.*, u.prenom as acheteur_prenom, u.nom as acheteur_nom, p.nom as produit_nom
        FROM evaluations_vendeurs e
        JOIN utilisateurs u ON e.acheteur_id = u.id
        JOIN produits p ON e.produit_id = p.id
        WHERE e.vendeur_id = ?
        ORDER BY e.date_publication DESC
    """, (user["id"],)).fetchall()

    historique = conn.execute("""
        SELECT h.*, u.prenom as admin_prenom, u.nom as admin_nom
        FROM historique_certification h
        LEFT JOIN utilisateurs u ON h.administrateur_id = u.id
        WHERE h.vendeur_id = ?
        ORDER BY h.date_action DESC
    """, (user["id"],)).fetchall()

    conn.close()

    return render_template(
        "vendeur/reputation.html",
        reputation=reputation,
        statut_certification=vendeur_info["statut_certification"],
        date_certification=vendeur_info["date_certification"],
        motif_certification=vendeur_info["motif_certification"],
        avis=avis,
        historique=historique,
    )


@app.route("/vendeur/reputation/demander-certification", methods=["POST"])
@role_required("vendeur")
def vendeur_demander_certification():
    """Soumet le dossier du vendeur éligible à l'examen de l'administrateur."""
    user = get_current_user()
    message_vendeur = request.form.get("message_vendeur", "").strip()[:800]

    conn = get_db_connection()
    statut_actuel, reputation = synchroniser_eligibilite(user["id"], conn=conn)

    if not reputation["est_eligible"]:
        conn.close()
        flash("Vous ne remplissez pas encore tous les critères d'éligibilité pour demander la certification.", "warning")
        return redirect(url_for("vendeur_reputation"))

    if statut_actuel == "CERTIFIE":
        conn.close()
        flash("Votre compte est déjà certifié AgriPrix.", "info")
        return redirect(url_for("vendeur_reputation"))

    if statut_actuel == "EN_EXAMEN":
        conn.close()
        flash("Votre dossier est déjà en cours d'examen par l'administration.", "info")
        return redirect(url_for("vendeur_reputation"))

    if statut_actuel == "SUSPENDU":
        conn.close()
        flash("Votre certification est actuellement suspendue. Contactez l'administration.", "warning")
        return redirect(url_for("vendeur_reputation"))

    conn.execute("""
        INSERT INTO demandes_certification (
            vendeur_id, statut, note_moyenne_snapshot, nb_avis_snapshot,
            pct_positifs_snapshot, message_vendeur
        )
        VALUES (?, 'EN_ATTENTE', ?, ?, ?, ?)
    """, (
        user["id"], reputation["note_moyenne"], reputation["nb_avis"],
        reputation["pct_positifs"], message_vendeur
    ))

    conn.execute(
        "UPDATE utilisateurs SET statut_certification = 'EN_EXAMEN', motif_certification = '' WHERE id = ?",
        (user["id"],)
    )
    conn.execute("""
        INSERT INTO historique_certification (vendeur_id, administrateur_id, ancien_statut, nouveau_statut, motif)
        VALUES (?, NULL, ?, 'EN_EXAMEN', 'Demande soumise par le vendeur')
    """, (user["id"], statut_actuel))

    conn.commit()
    conn.close()

    flash("Votre demande d'examen pour la certification AgriPrix a été transmise à l'administration.", "success")
    return redirect(url_for("vendeur_reputation"))


# ============================================================
# 7. ESPACE ACHETEUR (FAVORIS, DEMANDES, CONSULTATIONS)
# ============================================================

@app.route("/acheteur/dashboard")
@role_required("acheteur")
def acheteur_dashboard():
    """Tableau de bord de l'acheteur."""
    user = get_current_user()
    conn = get_db_connection()

    nb_favoris = conn.execute(
        "SELECT COUNT(*) FROM favoris WHERE acheteur_id = ?", (user["id"],)
    ).fetchone()[0]
    nb_demandes = conn.execute(
        "SELECT COUNT(*) FROM contacts WHERE acheteur_id = ?", (user["id"],)
    ).fetchone()[0]
    nb_reponses = conn.execute(
        "SELECT COUNT(*) FROM contacts WHERE acheteur_id = ? AND statut = 'REPONDU'", (user["id"],)
    ).fetchone()[0]
    nb_produits_marche = conn.execute(
        "SELECT COUNT(*) FROM produits WHERE statut = 'PUBLIEE'"
    ).fetchone()[0]

    favoris_recents = conn.execute("""
        SELECT p.*, u.nom as vendeur_nom, u.prenom as vendeur_prenom
        FROM favoris f
        JOIN produits p ON f.produit_id = p.id
        JOIN utilisateurs u ON p.vendeur_id = u.id
        WHERE f.acheteur_id = ? AND p.statut = 'PUBLIEE'
        ORDER BY f.date_ajout DESC
        LIMIT 4
    """, (user["id"],)).fetchall()

    demandes_recentes = conn.execute("""
        SELECT c.*, p.nom as produit_nom, u.nom as vendeur_nom, u.prenom as vendeur_prenom
        FROM contacts c
        JOIN produits p ON c.produit_id = p.id
        JOIN utilisateurs u ON c.vendeur_id = u.id
        WHERE c.acheteur_id = ?
        ORDER BY COALESCE(c.date_mise_a_jour, c.date_creation) DESC
        LIMIT 4
    """, (user["id"],)).fetchall()

    dernieres_consultations = conn.execute("""
        SELECT p.*, u.nom as vendeur_nom, u.prenom as vendeur_prenom,
               u.verifie as vendeur_verifie, co.date_consultation
        FROM consultations co
        JOIN produits p ON co.produit_id = p.id
        JOIN utilisateurs u ON p.vendeur_id = u.id
        WHERE co.utilisateur_id = ? AND p.statut = 'PUBLIEE'
        ORDER BY co.date_consultation DESC
        LIMIT 4
    """, (user["id"],)).fetchall()

    conn.close()

    return render_template(
        "acheteur/dashboard.html",
        nb_favoris=nb_favoris,
        nb_demandes=nb_demandes,
        nb_reponses=nb_reponses,
        nb_produits_marche=nb_produits_marche,
        favoris_recents=favoris_recents,
        demandes_recentes=demandes_recentes,
        dernieres_consultations=dernieres_consultations,
    )


@app.route("/acheteur/favoris")
@role_required("acheteur")
def acheteur_favoris():
    """Liste de tous les produits enregistrés dans les favoris."""
    user = get_current_user()
    conn = get_db_connection()
    favoris = conn.execute("""
        SELECT p.*, u.nom as vendeur_nom, u.prenom as vendeur_prenom,
               u.nom_commercial as vendeur_commercial, u.verifie as vendeur_verifie, f.date_ajout
        FROM favoris f
        JOIN produits p ON f.produit_id = p.id
        JOIN utilisateurs u ON p.vendeur_id = u.id
        WHERE f.acheteur_id = ? AND p.statut = 'PUBLIEE'
        ORDER BY f.date_ajout DESC
    """, (user["id"],)).fetchall()
    conn.close()

    return render_template("acheteur/favoris.html", favoris=favoris)


@app.route("/acheteur/demandes")
@app.route("/acheteur/conversations")
@role_required("acheteur")
def acheteur_demandes():
    """Historique des demandes et conversations avec les producteurs."""
    user = get_current_user()
    conn = get_db_connection()
    demandes = conn.execute("""
        SELECT c.*, p.nom as produit_nom, p.prix as produit_prix, p.unite as produit_unite,
               u.nom as vendeur_nom, u.prenom as vendeur_prenom, u.telephone as vendeur_telephone,
               u.afficher_telephone as vendeur_afficher_tel,
               (SELECT COUNT(*) FROM messages m WHERE m.contact_id = c.id) as nb_reponses
        FROM contacts c
        JOIN produits p ON c.produit_id = p.id
        JOIN utilisateurs u ON c.vendeur_id = u.id
        WHERE c.acheteur_id = ?
        ORDER BY COALESCE(c.date_mise_a_jour, c.date_creation) DESC
    """, (user["id"],)).fetchall()
    conn.close()

    return render_template("acheteur/demandes.html", demandes=demandes)


@app.route("/acheteur/contacter/<int:produit_id>", methods=["POST"])
@role_required("acheteur")
def acheteur_contacter(produit_id):
    """Envoie une demande de mise en relation au producteur (sans diminuer le stock)."""
    user = get_current_user()
    nom_acheteur = request.form.get("nom_acheteur", "").strip() or f"{user['prenom']} {user['nom']}"
    quantite_raw = request.form.get("quantite_recherchee", "").strip()
    unite_recherchee = request.form.get("unite_recherchee", "").strip()
    message = request.form.get("message", "").strip()
    telephone_contact = request.form.get("telephone_contact", "").strip()

    if not message:
        flash("Veuillez rédiger un message à l'attention du producteur.", "danger")
        return redirect(url_for("produit_detail", produit_id=produit_id))

    quantite_recherchee = None
    if quantite_raw:
        try:
            quantite_recherchee = float(quantite_raw)
            if quantite_recherchee <= 0:
                raise ValueError()
        except ValueError:
            flash("La quantité recherchée doit être un nombre positif.", "danger")
            return redirect(url_for("produit_detail", produit_id=produit_id))

    conn = get_db_connection()
    produit = conn.execute(
        "SELECT vendeur_id, nom, unite FROM produits WHERE id = ? AND statut = 'PUBLIEE'",
        (produit_id,)
    ).fetchone()

    if not produit:
        conn.close()
        flash("Annonce introuvable ou indisponible.", "danger")
        return redirect(url_for("marketplace"))

    if not unite_recherchee:
        unite_recherchee = produit["unite"]

    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO contacts (
            acheteur_id, vendeur_id, produit_id, nom_acheteur,
            quantite_recherchee, unite_recherchee, message, telephone_contact, statut
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'NON_LU')
    """, (
        user["id"], produit["vendeur_id"], produit_id, nom_acheteur,
        quantite_recherchee, unite_recherchee, message, telephone_contact
    ))
    contact_id = cursor.lastrowid
    conn.commit()
    conn.close()

    flash(f"Votre demande pour '{produit['nom']}' a été transmise au producteur !", "success")
    return redirect(url_for("conversation_detail", contact_id=contact_id))


@app.route("/api/favoris/toggle/<int:produit_id>", methods=["POST"])
@role_required("acheteur")
def api_favoris_toggle(produit_id):
    """Ajoute ou retire un produit des favoris de l'acheteur (sans doublon)."""
    user = get_current_user()
    conn = get_db_connection()
    existant = conn.execute(
        "SELECT id FROM favoris WHERE acheteur_id = ? AND produit_id = ?",
        (user["id"], produit_id)
    ).fetchone()

    if existant:
        conn.execute("DELETE FROM favoris WHERE id = ?", (existant["id"],))
        conn.commit()
        conn.close()
        return jsonify({"succes": True, "action": "supprime", "message": "Retiré des favoris"})
    else:
        conn.execute(
            "INSERT OR IGNORE INTO favoris (acheteur_id, produit_id) VALUES (?, ?)",
            (user["id"], produit_id)
        )
        conn.commit()
        conn.close()
        return jsonify({"succes": True, "action": "ajoute", "message": "Ajouté aux favoris"})


# ============================================================
# 8. ESPACE ADMINISTRATEUR (VALIDATION, MODÉRATION, SIGNALEMENTS, AUDIT)
# ============================================================

@app.route("/admin/dashboard")
@role_required("admin")
def admin_dashboard():
    """Tableau de bord administrateur avec statistiques complètes de la marketplace."""
    conn = get_db_connection()

    total_utilisateurs = conn.execute("SELECT COUNT(*) FROM utilisateurs").fetchone()[0]
    total_vendeurs = conn.execute("SELECT COUNT(*) FROM utilisateurs WHERE role = 'vendeur'").fetchone()[0]
    vendeurs_verifies = conn.execute("SELECT COUNT(*) FROM utilisateurs WHERE role = 'vendeur' AND verifie = 1").fetchone()[0]
    total_acheteurs = conn.execute("SELECT COUNT(*) FROM utilisateurs WHERE role = 'acheteur'").fetchone()[0]
    total_annonces = conn.execute("SELECT COUNT(*) FROM produits").fetchone()[0]
    annonces_publiees = conn.execute("SELECT COUNT(*) FROM produits WHERE statut = 'PUBLIEE'").fetchone()[0]
    annonces_en_attente = conn.execute("SELECT COUNT(*) FROM produits WHERE statut = 'EN_ATTENTE'").fetchone()[0]
    annonces_vendues = conn.execute("SELECT COUNT(*) FROM produits WHERE statut = 'VENDUE'").fetchone()[0]
    signalements_ouverts = conn.execute("SELECT COUNT(*) FROM signalements WHERE statut = 'OUVERT'").fetchone()[0]
    total_contacts = conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]

    derniers_utilisateurs = conn.execute("""
        SELECT * FROM utilisateurs
        ORDER BY date_creation DESC
        LIMIT 5
    """).fetchall()

    dernieres_annonces = conn.execute("""
        SELECT p.*, u.nom as vendeur_nom, u.prenom as vendeur_prenom
        FROM produits p
        JOIN utilisateurs u ON p.vendeur_id = u.id
        ORDER BY CASE WHEN p.statut = 'EN_ATTENTE' THEN 0 ELSE 1 END, p.date_publication DESC
        LIMIT 6
    """).fetchall()

    journal_recent = conn.execute("""
        SELECT j.*, u.nom as admin_nom, u.prenom as admin_prenom
        FROM journal_admin j
        JOIN utilisateurs u ON j.administrateur_id = u.id
        ORDER BY j.date_action DESC
        LIMIT 5
    """).fetchall()

    conn.close()

    return render_template(
        "admin/dashboard.html",
        total_utilisateurs=total_utilisateurs,
        total_vendeurs=total_vendeurs,
        vendeurs_verifies=vendeurs_verifies,
        total_acheteurs=total_acheteurs,
        total_annonces=total_annonces,
        annonces_actives=annonces_publiees,
        annonces_publiees=annonces_publiees,
        annonces_en_attente=annonces_en_attente,
        annonces_vendues=annonces_vendues,
        signalements_ouverts=signalements_ouverts,
        total_contacts=total_contacts,
        derniers_utilisateurs=derniers_utilisateurs,
        dernieres_annonces=dernieres_annonces,
        journal_recent=journal_recent,
    )


@app.route("/admin/utilisateurs")
@role_required("admin")
def admin_utilisateurs():
    """Gestion, suspension et vérification des profils utilisateurs."""
    role_filtre = request.args.get("role", "")
    conn = get_db_connection()
    if role_filtre:
        utilisateurs = conn.execute(
            "SELECT * FROM utilisateurs WHERE role = ? ORDER BY date_creation DESC",
            (role_filtre,)
        ).fetchall()
    else:
        utilisateurs = conn.execute(
            "SELECT * FROM utilisateurs ORDER BY date_creation DESC"
        ).fetchall()
    conn.close()

    return render_template("admin/utilisateurs.html", utilisateurs=utilisateurs, role_filtre=role_filtre)


@app.route("/admin/utilisateurs/<int:user_id>/toggle", methods=["POST"])
@role_required("admin")
def admin_utilisateur_toggle(user_id):
    """Suspend ou réactive un compte utilisateur."""
    current_admin = get_current_user()
    if user_id == current_admin["id"]:
        flash("Vous ne pouvez pas suspendre votre propre compte administrateur.", "danger")
        return redirect(url_for("admin_utilisateurs"))

    conn = get_db_connection()
    user = conn.execute("SELECT id, nom, prenom, statut FROM utilisateurs WHERE id = ?", (user_id,)).fetchone()
    if not user:
        conn.close()
        flash("Utilisateur introuvable.", "danger")
        return redirect(url_for("admin_utilisateurs"))

    nouveau_statut = "suspendu" if user["statut"] == "actif" else "actif"
    conn.execute("UPDATE utilisateurs SET statut = ? WHERE id = ?", (nouveau_statut, user_id))
    conn.commit()
    conn.close()

    journaliser_action(
        current_admin["id"],
        f"Changement statut utilisateur -> {nouveau_statut}",
        f"Utilisateur #{user_id} ({user['prenom']} {user['nom']})"
    )

    flash(f"Le compte de {user['prenom']} {user['nom']} est maintenant {nouveau_statut}.", "info")
    return redirect(url_for("admin_utilisateurs"))


@app.route("/admin/utilisateurs/<int:user_id>/verifier", methods=["POST"])
@role_required("admin")
def admin_utilisateur_verifier(user_id):
    """Attribue ou retire le badge 'Producteur vérifié' après vérification réelle."""
    current_admin = get_current_user()
    conn = get_db_connection()
    user = conn.execute(
        "SELECT id, nom, prenom, role, verifie FROM utilisateurs WHERE id = ?", (user_id,)
    ).fetchone()

    if not user or user["role"] != "vendeur":
        conn.close()
        flash("Seul un compte producteur/vendeur peut être vérifié.", "danger")
        return redirect(url_for("admin_utilisateurs"))

    nouveau_verifie = 0 if user["verifie"] else 1
    conn.execute(
        "UPDATE utilisateurs SET verifie = ?, date_verification = CASE WHEN ? = 1 THEN CURRENT_TIMESTAMP ELSE NULL END WHERE id = ?",
        (nouveau_verifie, nouveau_verifie, user_id)
    )
    conn.commit()
    conn.close()

    action = "Vérification profil producteur (badge attribué)" if nouveau_verifie else "Retrait badge producteur vérifié"
    journaliser_action(current_admin["id"], action, f"Vendeur #{user_id} ({user['prenom']} {user['nom']})")

    flash(f"{action} pour {user['prenom']} {user['nom']}.", "success" if nouveau_verifie else "info")
    return redirect(url_for("admin_utilisateurs"))


@app.route("/admin/annonces")
@role_required("admin")
def admin_annonces():
    """Consultation, validation, refus et modération de l'ensemble des annonces."""
    statut_filtre = request.args.get("statut", "").strip().upper()
    conn = get_db_connection()
    query = """
        SELECT p.*, u.nom as vendeur_nom, u.prenom as vendeur_prenom, u.telephone as vendeur_tel
        FROM produits p
        JOIN utilisateurs u ON p.vendeur_id = u.id
    """
    params = []
    if statut_filtre in STATUTS_ANNONCE:
        query += " WHERE p.statut = ?"
        params.append(statut_filtre)
    query += " ORDER BY CASE WHEN p.statut = 'EN_ATTENTE' THEN 0 ELSE 1 END, p.date_publication DESC"

    annonces = conn.execute(query, params).fetchall()
    conn.close()

    return render_template("admin/annonces.html", annonces=annonces, statut_filtre=statut_filtre)


@app.route("/admin/annonces/<int:produit_id>/valider", methods=["POST"])
@role_required("admin")
def admin_annonce_valider(produit_id):
    """Valide une annonce en attente et la publie sur la Marketplace."""
    current_admin = get_current_user()
    conn = get_db_connection()
    produit = conn.execute("SELECT id, nom FROM produits WHERE id = ?", (produit_id,)).fetchone()
    if not produit:
        conn.close()
        flash("Annonce introuvable.", "danger")
        return redirect(url_for("admin_annonces"))

    conn.execute(
        "UPDATE produits SET statut = 'PUBLIEE', motif_refus = '', date_modification = CURRENT_TIMESTAMP WHERE id = ?",
        (produit_id,)
    )
    conn.commit()
    conn.close()

    journaliser_action(current_admin["id"], "Validation annonce -> PUBLIEE", f"Produit #{produit_id} ({produit['nom']})")
    flash(f"L'annonce '{produit['nom']}' a été validée et publiée.", "success")
    return redirect(url_for("admin_annonces"))


@app.route("/admin/annonces/<int:produit_id>/refuser", methods=["POST"])
@role_required("admin")
def admin_annonce_refuser(produit_id):
    """Refuse une annonce avec un motif obligatoire communiqué au vendeur."""
    current_admin = get_current_user()
    motif = request.form.get("motif_refus", "").strip()
    if not motif:
        flash("Veuillez indiquer un motif de refus pour informer le vendeur.", "danger")
        return redirect(url_for("admin_annonces"))

    conn = get_db_connection()
    produit = conn.execute("SELECT id, nom FROM produits WHERE id = ?", (produit_id,)).fetchone()
    if not produit:
        conn.close()
        flash("Annonce introuvable.", "danger")
        return redirect(url_for("admin_annonces"))

    conn.execute(
        "UPDATE produits SET statut = 'REFUSEE', motif_refus = ?, date_modification = CURRENT_TIMESTAMP WHERE id = ?",
        (motif, produit_id)
    )
    conn.commit()
    conn.close()

    journaliser_action(
        current_admin["id"],
        f"Refus annonce ({motif[:80]})",
        f"Produit #{produit_id} ({produit['nom']})"
    )
    flash(f"L'annonce '{produit['nom']}' a été refusée.", "warning")
    return redirect(url_for("admin_annonces"))


@app.route("/admin/annonces/<int:produit_id>/toggle", methods=["POST"])
@role_required("admin")
def admin_annonce_toggle(produit_id):
    """Suspend ou réactive une annonce selon les règles de modération."""
    current_admin = get_current_user()
    conn = get_db_connection()
    produit = conn.execute("SELECT id, nom, statut FROM produits WHERE id = ?", (produit_id,)).fetchone()
    if not produit:
        conn.close()
        flash("Annonce introuvable.", "danger")
        return redirect(url_for("admin_annonces"))

    nouveau_statut = "SUSPENDUE" if produit["statut"] == "PUBLIEE" else "PUBLIEE"
    conn.execute(
        "UPDATE produits SET statut = ?, date_modification = CURRENT_TIMESTAMP WHERE id = ?",
        (nouveau_statut, produit_id)
    )
    conn.commit()
    conn.close()

    journaliser_action(
        current_admin["id"],
        f"Modération statut annonce -> {nouveau_statut}",
        f"Produit #{produit_id} ({produit['nom']})"
    )

    flash(f"L'annonce #{produit_id} est maintenant {nouveau_statut}.", "info")
    return redirect(url_for("admin_annonces"))


@app.route("/admin/annonces/<int:produit_id>/supprimer", methods=["POST"])
@role_required("admin")
def admin_annonce_supprimer(produit_id):
    """Supprime définitivement une annonce inappropriée."""
    current_admin = get_current_user()
    conn = get_db_connection()
    produit = conn.execute("SELECT id, nom FROM produits WHERE id = ?", (produit_id,)).fetchone()
    if not produit:
        conn.close()
        flash("Annonce introuvable.", "danger")
        return redirect(url_for("admin_annonces"))

    conn.execute("DELETE FROM produits WHERE id = ?", (produit_id,))
    conn.commit()
    conn.close()

    journaliser_action(
        current_admin["id"],
        "Suppression définitive de l'annonce",
        f"Produit #{produit_id} ({produit['nom']})"
    )

    flash(f"L'annonce '{produit['nom']}' a été supprimée.", "info")
    return redirect(url_for("admin_annonces"))


@app.route("/admin/signalements")
@role_required("admin")
def admin_signalements():
    """Liste et modération des signalements soumis par les utilisateurs."""
    statut_filtre = request.args.get("statut", "").strip().upper()
    conn = get_db_connection()
    query = """
        SELECT s.*, p.nom as produit_nom, p.statut as produit_statut,
               u.nom as auteur_nom, u.prenom as auteur_prenom,
               uv.nom as vendeur_nom, uv.prenom as vendeur_prenom
        FROM signalements s
        JOIN produits p ON s.produit_id = p.id
        JOIN utilisateurs uv ON p.vendeur_id = uv.id
        LEFT JOIN utilisateurs u ON s.utilisateur_id = u.id
    """
    params = []
    if statut_filtre in ("OUVERT", "TRAITE", "REJETE"):
        query += " WHERE s.statut = ?"
        params.append(statut_filtre)
    query += " ORDER BY CASE WHEN s.statut = 'OUVERT' THEN 0 ELSE 1 END, s.date_creation DESC"

    signalements = conn.execute(query, params).fetchall()
    conn.close()

    return render_template("admin/signalements.html", signalements=signalements, statut_filtre=statut_filtre)


@app.route("/admin/signalements/<int:signalement_id>/traiter", methods=["POST"])
@role_required("admin")
def admin_signalement_traiter(signalement_id):
    """Traite un signalement (rejeter, traiter, ou suspendre l'annonce concernée)."""
    current_admin = get_current_user()
    action = request.form.get("action", "traiter").strip()
    decision = request.form.get("decision_admin", "").strip()

    conn = get_db_connection()
    sig = conn.execute(
        "SELECT s.*, p.nom as produit_nom FROM signalements s JOIN produits p ON s.produit_id = p.id WHERE s.id = ?",
        (signalement_id,)
    ).fetchone()

    if not sig:
        conn.close()
        flash("Signalement introuvable.", "danger")
        return redirect(url_for("admin_signalements"))

    if action == "rejeter":
        nouveau_statut = "REJETE"
        note = decision or "Signalement jugé non fondé."
        log_action = "Signalement rejeté"
    elif action == "suspendre_annonce":
        nouveau_statut = "TRAITE"
        note = decision or "Annonce suspendue suite au signalement."
        conn.execute("UPDATE produits SET statut = 'SUSPENDUE' WHERE id = ?", (sig["produit_id"],))
        log_action = "Signalement traité + suspension annonce"
    else:
        nouveau_statut = "TRAITE"
        note = decision or "Signalement traité par l'administration."
        log_action = "Signalement traité"

    conn.execute("""
        UPDATE signalements
        SET statut = ?, decision_admin = ?, traite_par = ?, date_traitement = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (nouveau_statut, note, current_admin["id"], signalement_id))
    conn.commit()
    conn.close()

    journaliser_action(
        current_admin["id"],
        log_action,
        f"Signalement #{signalement_id} sur Produit #{sig['produit_id']} ({sig['produit_nom']})"
    )

    flash("Le signalement a été traité avec succès.", "success")
    return redirect(url_for("admin_signalements"))


@app.route("/admin/certifications")
@role_required("admin")
def admin_certifications():
    """Rubrique 'Certification des vendeurs' dans l'espace administrateur."""
    statut_filtre = request.args.get("statut", "").strip().upper()
    conn = get_db_connection()

    vendeurs_rows = conn.execute("""
        SELECT id, nom, prenom, email, telephone, nom_commercial, region, departement,
               statut, statut_certification, date_certification, motif_certification, date_creation
        FROM utilisateurs
        WHERE role = 'vendeur'
        ORDER BY CASE statut_certification
            WHEN 'EN_EXAMEN' THEN 0
            WHEN 'ELIGIBLE' THEN 1
            WHEN 'CERTIFIE' THEN 2
            WHEN 'SUSPENDU' THEN 3
            WHEN 'REFUSE' THEN 4
            ELSE 5
        END, date_creation DESC
    """).fetchall()

    vendeurs = []
    for v in vendeurs_rows:
        statut_sync, rep = synchroniser_eligibilite(v["id"], conn=conn)
        item = dict(v)
        item["statut_certification"] = statut_sync
        item["reputation"] = rep
        if not statut_filtre or statut_filtre not in STATUTS_CERTIFICATION or item["statut_certification"] == statut_filtre:
            vendeurs.append(item)

    conn.close()
    return render_template("admin/certifications.html", vendeurs=vendeurs, statut_filtre=statut_filtre)


@app.route("/admin/certifications/<int:vendeur_id>")
@role_required("admin")
def admin_certification_detail(vendeur_id):
    """Fiche détaillée d'un vendeur pour examen de certification."""
    conn = get_db_connection()
    vendeur = conn.execute("""
        SELECT * FROM utilisateurs WHERE id = ? AND role = 'vendeur'
    """, (vendeur_id,)).fetchone()

    if not vendeur:
        conn.close()
        flash("Vendeur introuvable.", "danger")
        return redirect(url_for("admin_certifications"))

    statut_sync, reputation = synchroniser_eligibilite(vendeur_id, conn=conn)
    vendeur = dict(vendeur)
    vendeur["statut_certification"] = statut_sync

    avis = conn.execute("""
        SELECT e.*, u.prenom as acheteur_prenom, u.nom as acheteur_nom, p.nom as produit_nom
        FROM evaluations_vendeurs e
        JOIN utilisateurs u ON e.acheteur_id = u.id
        JOIN produits p ON e.produit_id = p.id
        WHERE e.vendeur_id = ?
        ORDER BY e.date_publication DESC
    """, (vendeur_id,)).fetchall()

    signalements = conn.execute("""
        SELECT s.*, p.nom as produit_nom
        FROM signalements s
        JOIN produits p ON s.produit_id = p.id
        WHERE p.vendeur_id = ?
        ORDER BY s.date_creation DESC
    """, (vendeur_id,)).fetchall()

    demandes = conn.execute("""
        SELECT d.*, u.prenom as admin_prenom, u.nom as admin_nom
        FROM demandes_certification d
        LEFT JOIN utilisateurs u ON d.traite_par = u.id
        WHERE d.vendeur_id = ?
        ORDER BY d.date_demande DESC
    """, (vendeur_id,)).fetchall()

    historique = conn.execute("""
        SELECT h.*, u.prenom as admin_prenom, u.nom as admin_nom
        FROM historique_certification h
        LEFT JOIN utilisateurs u ON h.administrateur_id = u.id
        WHERE h.vendeur_id = ?
        ORDER BY h.date_action DESC
    """, (vendeur_id,)).fetchall()

    conn.close()

    return render_template(
        "admin/certification_detail.html",
        vendeur=vendeur,
        reputation=reputation,
        avis=avis,
        signalements=signalements,
        demandes=demandes,
        historique=historique,
    )


@app.route("/admin/certifications/<int:vendeur_id>/decision", methods=["POST"])
@role_required("admin")
def admin_certification_decision(vendeur_id):
    """Applique et journalise une décision administrative de certification."""
    current_admin = get_current_user()
    action = request.form.get("action", "").strip().lower()
    motif = request.form.get("motif", "").strip()

    actions_map = {
        "examiner": ("EN_EXAMEN", 0, False),
        "certifier": ("CERTIFIE", 1, False),
        "refuser": ("REFUSE", 0, True),
        "suspendre": ("SUSPENDU", 0, True),
        "reactiver": ("CERTIFIE", 1, False),
    }

    if action not in actions_map:
        flash("Action de certification invalide.", "danger")
        return redirect(url_for("admin_certification_detail", vendeur_id=vendeur_id))

    nouveau_statut, verifie_val, motif_obligatoire = actions_map[action]
    if motif_obligatoire and not motif:
        flash("Un motif est obligatoire pour refuser ou suspendre une certification.", "danger")
        return redirect(url_for("admin_certification_detail", vendeur_id=vendeur_id))

    conn = get_db_connection()
    vendeur = conn.execute(
        "SELECT id, nom, prenom, statut_certification FROM utilisateurs WHERE id = ? AND role = 'vendeur'",
        (vendeur_id,)
    ).fetchone()

    if not vendeur:
        conn.close()
        flash("Vendeur introuvable.", "danger")
        return redirect(url_for("admin_certifications"))

    ancien_statut = vendeur["statut_certification"] or "NON_CERTIFIE"

    if nouveau_statut == "CERTIFIE":
        conn.execute("""
            UPDATE utilisateurs
            SET statut_certification = 'CERTIFIE', verifie = 1,
                date_certification = CURRENT_TIMESTAMP,
                date_verification = CURRENT_TIMESTAMP,
                motif_certification = ''
            WHERE id = ?
        """, (vendeur_id,))
        conn.execute("""
            UPDATE demandes_certification
            SET statut = 'APPROUVEE', motif_decision = ?, traite_par = ?, date_decision = CURRENT_TIMESTAMP
            WHERE vendeur_id = ? AND statut IN ('EN_ATTENTE', 'EN_EXAMEN')
        """, (motif or "Certification accordée par l'administration.", current_admin["id"], vendeur_id))
    elif nouveau_statut == "EN_EXAMEN":
        conn.execute(
            "UPDATE utilisateurs SET statut_certification = 'EN_EXAMEN' WHERE id = ?",
            (vendeur_id,)
        )
        conn.execute("""
            UPDATE demandes_certification
            SET statut = 'EN_EXAMEN', traite_par = ?
            WHERE vendeur_id = ? AND statut = 'EN_ATTENTE'
        """, (current_admin["id"], vendeur_id))
    elif nouveau_statut == "REFUSE":
        conn.execute("""
            UPDATE utilisateurs
            SET statut_certification = 'REFUSE', verifie = 0, motif_certification = ?
            WHERE id = ?
        """, (motif, vendeur_id))
        conn.execute("""
            UPDATE demandes_certification
            SET statut = 'REFUSEE', motif_decision = ?, traite_par = ?, date_decision = CURRENT_TIMESTAMP
            WHERE vendeur_id = ? AND statut IN ('EN_ATTENTE', 'EN_EXAMEN')
        """, (motif, current_admin["id"], vendeur_id))
    elif nouveau_statut == "SUSPENDU":
        conn.execute("""
            UPDATE utilisateurs
            SET statut_certification = 'SUSPENDU', verifie = 0, motif_certification = ?
            WHERE id = ?
        """, (motif, vendeur_id))

    # Historique dédié des certifications
    conn.execute("""
        INSERT INTO historique_certification (vendeur_id, administrateur_id, ancien_statut, nouveau_statut, motif)
        VALUES (?, ?, ?, ?, ?)
    """, (vendeur_id, current_admin["id"], ancien_statut, nouveau_statut, motif))

    conn.commit()
    conn.close()

    # Journal global d'administration
    detail_motif = f" | Motif : {motif}" if motif else ""
    journaliser_action(
        current_admin["id"],
        f"Certification {ancien_statut} -> {nouveau_statut}{detail_motif}",
        f"Vendeur #{vendeur_id} ({vendeur['prenom']} {vendeur['nom']})"
    )

    flash(f"Décision enregistrée : {vendeur['prenom']} {vendeur['nom']} est maintenant {nouveau_statut}.", "success")
    return redirect(url_for("admin_certification_detail", vendeur_id=vendeur_id))


@app.route("/admin/journal")
@role_required("admin")
def admin_journal():
    """Consulte le journal d'audit des actions administratives."""
    conn = get_db_connection()
    logs = conn.execute("""
        SELECT j.*, u.nom as admin_nom, u.prenom as admin_prenom, u.email as admin_email
        FROM journal_admin j
        JOIN utilisateurs u ON j.administrateur_id = u.id
        ORDER BY j.date_action DESC
        LIMIT 100
    """).fetchall()
    conn.close()

    return render_template("admin/journal.html", logs=logs)


# ============================================================
# LANCEMENT DE L'APPLICATION
# ============================================================

if __name__ == "__main__":
    logger.info("Démarrage de la plateforme AgriPrix sur http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False)
