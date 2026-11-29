"""
============================================================
AGRIPRIX - MODULE BASE DE DONNÉES SQLITE (db.py)
============================================================
Gestion des connexions, schémas relationnels, migrations non
destructives et données initiales.
"""

import sqlite3
from pathlib import Path
from werkzeug.security import generate_password_hash
import logging

logger = logging.getLogger("AgriPrix.DB")

DB_PATH = Path(__file__).resolve().parent / "agriprix.db"

# Régions du Sénégal pour validation
REGIONS_SENEGAL = [
    "Dakar",
    "Diourbel",
    "Fatick",
    "Kaffrine",
    "Kaolack",
    "Kédougou",
    "Kolda",
    "Louga",
    "Matam",
    "Saint-Louis",
    "Sédhiou",
    "Tambacounda",
    "Thiès",
    "Ziguinchor",
]

CATEGORIES_PRODUITS = [
    "Céréales",
    "Légumes",
    "Légumineuses",
    "Fruits",
    "Tubercules",
    "Oléagineux",
    "Autres",
]

UNITES_MESURE = [
    "Kilogramme",
    "Sac",
    "Tonne",
    "Litre",
    "Unité",
    "Autre",
]

STATUTS_ANNONCE = [
    "EN_ATTENTE",
    "PUBLIEE",
    "REFUSEE",
    "SUSPENDUE",
    "VENDUE",
    "EXPIREE",
]

STATUTS_MESSAGE = [
    "NON_LU",
    "LU",
    "REPONDU",
    "ARCHIVE",
]

STATUTS_CERTIFICATION = [
    "NON_CERTIFIE",
    "ELIGIBLE",
    "EN_EXAMEN",
    "CERTIFIE",
    "REFUSE",
    "SUSPENDU",
]

MOTIFS_SIGNALEMENT = [
    "Prix trompeur ou incohérent",
    "Produit indisponible ou annonce expirée",
    "Informations inexactes ou suspectes",
    "Contenu inapproprié ou hors sujet agricole",
    "Doublon ou spam",
    "Autre motif",
]


def get_db_connection():
    """Crée une connexion SQLite avec support des dictionnaires et contraintes FK."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _table_columns(conn, table_name):
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}


def _table_sql(conn, table_name):
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
    ).fetchone()
    return row["sql"] if row and row["sql"] else ""


def migrer_db():
    """
    Applique les évolutions de schéma de manière 100% non destructive
    et idempotente sur la base existante.
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Évolution de la table utilisateurs
    cols_users = _table_columns(conn, "utilisateurs")
    ajouts_users = [
        ("nom_commercial", "TEXT DEFAULT ''"),
        ("presentation", "TEXT DEFAULT ''"),
        ("verifie", "INTEGER NOT NULL DEFAULT 0"),
        ("date_verification", "DATETIME"),
        ("afficher_telephone", "INTEGER NOT NULL DEFAULT 1"),
        ("statut_certification", "TEXT NOT NULL DEFAULT 'NON_CERTIFIE'"),
        ("date_certification", "DATETIME"),
        ("motif_certification", "TEXT DEFAULT ''"),
    ]
    nouvelle_col_cert = "statut_certification" not in cols_users
    for col, col_def in ajouts_users:
        if col not in cols_users:
            cursor.execute(f"ALTER TABLE utilisateurs ADD COLUMN {col} {col_def}")
            logger.info("Migration utilisateurs : colonne '%s' ajoutée.", col)
    if nouvelle_col_cert:
        # Synchronisation initiale non destructive des vendeurs déjà vérifiés par l'admin
        cursor.execute("""
            UPDATE utilisateurs
            SET statut_certification = 'CERTIFIE',
                date_certification = COALESCE(date_verification, CURRENT_TIMESTAMP)
            WHERE role = 'vendeur' AND verifie = 1
        """)

    # 2. Évolution de la table produits (statuts étendus + nouveaux champs)
    sql_produits = _table_sql(conn, "produits")
    cols_produits = _table_columns(conn, "produits")

    if "'PUBLIEE'" not in sql_produits:
        logger.info("Migration non destructive de la table 'produits' vers les nouveaux statuts...")
        cursor.execute("PRAGMA foreign_keys = OFF")
        cursor.execute("""
            CREATE TABLE produits_v2 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vendeur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
                nom TEXT NOT NULL,
                categorie TEXT NOT NULL,
                description TEXT DEFAULT '',
                quantite REAL NOT NULL,
                unite TEXT NOT NULL,
                unite_autre TEXT DEFAULT '',
                prix REAL NOT NULL,
                region TEXT NOT NULL,
                departement TEXT NOT NULL,
                commune TEXT DEFAULT '',
                lieu_disponibilite TEXT DEFAULT '',
                image TEXT DEFAULT 'default_product.svg',
                telephone_contact TEXT DEFAULT '',
                statut TEXT NOT NULL DEFAULT 'EN_ATTENTE' CHECK(statut IN ('EN_ATTENTE', 'PUBLIEE', 'REFUSEE', 'SUSPENDUE', 'VENDUE', 'EXPIREE')),
                motif_refus TEXT DEFAULT '',
                date_publication DATETIME DEFAULT CURRENT_TIMESTAMP,
                date_modification DATETIME DEFAULT CURRENT_TIMESTAMP,
                date_expiration DATETIME
            )
        """)
        cursor.execute("""
            INSERT INTO produits_v2 (
                id, vendeur_id, nom, categorie, description, quantite, unite,
                prix, region, departement, commune, image, telephone_contact,
                statut, date_publication, date_modification
            )
            SELECT
                id, vendeur_id, nom, categorie, description, quantite, unite,
                prix, region, departement, commune, image, telephone_contact,
                CASE
                    WHEN statut = 'actif' THEN 'PUBLIEE'
                    WHEN statut = 'inactif' THEN 'SUSPENDUE'
                    WHEN statut IN ('EN_ATTENTE', 'PUBLIEE', 'REFUSEE', 'SUSPENDUE', 'VENDUE', 'EXPIREE') THEN statut
                    ELSE 'EN_ATTENTE'
                END,
                date_publication, date_publication
            FROM produits
        """)
        cursor.execute("DROP TABLE produits")
        cursor.execute("ALTER TABLE produits_v2 RENAME TO produits")
        cursor.execute("PRAGMA foreign_keys = ON")
        logger.info("Migration 'produits' terminée sans perte de données.")
    else:
        # Vérifier colonnes optionnelles au cas où
        ajouts_produits = [
            ("unite_autre", "TEXT DEFAULT ''"),
            ("lieu_disponibilite", "TEXT DEFAULT ''"),
            ("motif_refus", "TEXT DEFAULT ''"),
            ("date_modification", "DATETIME"),
            ("date_expiration", "DATETIME"),
        ]
        for col, col_def in ajouts_produits:
            if col not in cols_produits:
                cursor.execute(f"ALTER TABLE produits ADD COLUMN {col} {col_def}")

    # 3. Évolution de la table contacts (statuts NON_LU/LU/REPONDU/ARCHIVE + champs demande)
    sql_contacts = _table_sql(conn, "contacts")
    cols_contacts = _table_columns(conn, "contacts")

    if "'NON_LU'" not in sql_contacts:
        logger.info("Migration non destructive de la table 'contacts' vers les nouveaux statuts...")
        cursor.execute("PRAGMA foreign_keys = OFF")
        cursor.execute("""
            CREATE TABLE contacts_v2 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                acheteur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
                vendeur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
                produit_id INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
                nom_acheteur TEXT DEFAULT '',
                quantite_recherchee REAL,
                unite_recherchee TEXT DEFAULT '',
                message TEXT NOT NULL,
                telephone_contact TEXT DEFAULT '',
                statut TEXT NOT NULL DEFAULT 'NON_LU' CHECK(statut IN ('NON_LU', 'LU', 'REPONDU', 'ARCHIVE')),
                date_creation DATETIME DEFAULT CURRENT_TIMESTAMP,
                date_mise_a_jour DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            INSERT INTO contacts_v2 (
                id, acheteur_id, vendeur_id, produit_id, message,
                telephone_contact, statut, date_creation, date_mise_a_jour
            )
            SELECT
                id, acheteur_id, vendeur_id, produit_id, message,
                telephone_contact,
                CASE
                    WHEN statut = 'en_attente' THEN 'NON_LU'
                    WHEN statut = 'repondu' THEN 'REPONDU'
                    WHEN statut = 'archive' THEN 'ARCHIVE'
                    WHEN statut IN ('NON_LU', 'LU', 'REPONDU', 'ARCHIVE') THEN statut
                    ELSE 'NON_LU'
                END,
                date_creation, date_creation
            FROM contacts
        """)
        cursor.execute("DROP TABLE contacts")
        cursor.execute("ALTER TABLE contacts_v2 RENAME TO contacts")
        cursor.execute("PRAGMA foreign_keys = ON")
        logger.info("Migration 'contacts' terminée sans perte de données.")
    else:
        ajouts_contacts = [
            ("nom_acheteur", "TEXT DEFAULT ''"),
            ("quantite_recherchee", "REAL"),
            ("unite_recherchee", "TEXT DEFAULT ''"),
            ("date_mise_a_jour", "DATETIME"),
        ]
        for col, col_def in ajouts_contacts:
            if col not in cols_contacts:
                cursor.execute(f"ALTER TABLE contacts ADD COLUMN {col} {col_def}")

    # 4. Nouvelles tables : images_produits, messages, signalements, consultations
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS images_produits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            produit_id INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
            nom_fichier TEXT NOT NULL,
            ordre INTEGER NOT NULL DEFAULT 0,
            date_ajout DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
            expediteur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
            contenu TEXT NOT NULL,
            date_envoi DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS signalements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            produit_id INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
            utilisateur_id INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
            motif TEXT NOT NULL,
            details TEXT DEFAULT '',
            statut TEXT NOT NULL DEFAULT 'OUVERT' CHECK(statut IN ('OUVERT', 'TRAITE', 'REJETE')),
            decision_admin TEXT DEFAULT '',
            traite_par INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
            date_creation DATETIME DEFAULT CURRENT_TIMESTAMP,
            date_traitement DATETIME
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS consultations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
            produit_id INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
            date_consultation DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(utilisateur_id, produit_id)
        )
    """)

    # 5. Colonnes de déclaration de transaction sur contacts (sans paiement en ligne)
    cols_contacts_now = _table_columns(conn, "contacts")
    for col, col_def in [
        ("transaction_declaree_acheteur", "INTEGER NOT NULL DEFAULT 0"),
        ("transaction_declaree_vendeur", "INTEGER NOT NULL DEFAULT 0"),
        ("date_transaction_declaree", "DATETIME"),
    ]:
        if col not in cols_contacts_now:
            cursor.execute(f"ALTER TABLE contacts ADD COLUMN {col} {col_def}")
            logger.info("Migration contacts : colonne '%s' ajoutée.", col)

    # 6. Tables Réputation & Certification des vendeurs
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS evaluations_vendeurs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contact_id INTEGER NOT NULL UNIQUE REFERENCES contacts(id) ON DELETE CASCADE,
            produit_id INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
            acheteur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
            vendeur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
            type_experience TEXT NOT NULL DEFAULT 'ECHANGE' CHECK(type_experience IN ('ECHANGE', 'TRANSACTION_DECLAREE')),
            note_globale INTEGER NOT NULL CHECK(note_globale BETWEEN 1 AND 5),
            note_engagements INTEGER NOT NULL CHECK(note_engagements BETWEEN 1 AND 5),
            note_qualite INTEGER NOT NULL CHECK(note_qualite BETWEEN 1 AND 5),
            note_disponibilite INTEGER NOT NULL CHECK(note_disponibilite BETWEEN 1 AND 5),
            note_communication INTEGER NOT NULL CHECK(note_communication BETWEEN 1 AND 5),
            commentaire TEXT DEFAULT '',
            date_publication DATETIME DEFAULT CURRENT_TIMESTAMP,
            CHECK(acheteur_id != vendeur_id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS demandes_certification (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vendeur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
            statut TEXT NOT NULL DEFAULT 'EN_ATTENTE' CHECK(statut IN ('EN_ATTENTE', 'EN_EXAMEN', 'APPROUVEE', 'REFUSEE')),
            note_moyenne_snapshot REAL DEFAULT 0,
            nb_avis_snapshot INTEGER DEFAULT 0,
            pct_positifs_snapshot REAL DEFAULT 0,
            message_vendeur TEXT DEFAULT '',
            motif_decision TEXT DEFAULT '',
            traite_par INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
            date_demande DATETIME DEFAULT CURRENT_TIMESTAMP,
            date_decision DATETIME
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS historique_certification (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vendeur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
            administrateur_id INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
            ancien_statut TEXT NOT NULL,
            nouveau_statut TEXT NOT NULL,
            motif TEXT DEFAULT '',
            date_action DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Index utiles pour la performance des filtres Marketplace, messagerie et réputation
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_produits_statut ON produits(statut)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_produits_region ON produits(region)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_produits_categorie ON produits(categorie)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_contacts_acheteur ON contacts(acheteur_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_contacts_vendeur ON contacts(vendeur_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_contact ON messages(contact_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_signalements_statut ON signalements(statut)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_eval_vendeur ON evaluations_vendeurs(vendeur_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_eval_acheteur ON evaluations_vendeurs(acheteur_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_demandes_cert_vendeur ON demandes_certification(vendeur_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_hist_cert_vendeur ON historique_certification(vendeur_id)")

    conn.commit()
    conn.close()


def init_db():
    """Initialise le schéma de base de données, applique les migrations et crée le compte admin si absent."""
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Table Utilisateurs
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS utilisateurs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            prenom TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL COLLATE NOCASE,
            telephone TEXT NOT NULL,
            mot_de_passe_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('vendeur', 'acheteur', 'admin')),
            region TEXT NOT NULL,
            departement TEXT NOT NULL,
            commune TEXT DEFAULT '',
            nom_commercial TEXT DEFAULT '',
            presentation TEXT DEFAULT '',
            verifie INTEGER NOT NULL DEFAULT 0,
            date_verification DATETIME,
            afficher_telephone INTEGER NOT NULL DEFAULT 1,
            statut TEXT NOT NULL DEFAULT 'actif' CHECK(statut IN ('actif', 'suspendu')),
            date_creation DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 2. Table Produits (Marketplace de petites annonces)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS produits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vendeur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
            nom TEXT NOT NULL,
            categorie TEXT NOT NULL,
            description TEXT DEFAULT '',
            quantite REAL NOT NULL,
            unite TEXT NOT NULL,
            unite_autre TEXT DEFAULT '',
            prix REAL NOT NULL,
            region TEXT NOT NULL,
            departement TEXT NOT NULL,
            commune TEXT DEFAULT '',
            lieu_disponibilite TEXT DEFAULT '',
            image TEXT DEFAULT 'default_product.svg',
            telephone_contact TEXT DEFAULT '',
            statut TEXT NOT NULL DEFAULT 'EN_ATTENTE' CHECK(statut IN ('EN_ATTENTE', 'PUBLIEE', 'REFUSEE', 'SUSPENDUE', 'VENDUE', 'EXPIREE')),
            motif_refus TEXT DEFAULT '',
            date_publication DATETIME DEFAULT CURRENT_TIMESTAMP,
            date_modification DATETIME DEFAULT CURRENT_TIMESTAMP,
            date_expiration DATETIME
        )
    """)

    # 3. Table Favoris
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS favoris (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            acheteur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
            produit_id INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
            date_ajout DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(acheteur_id, produit_id)
        )
    """)

    # 4. Table Contacts / Demandes
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            acheteur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
            vendeur_id INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
            produit_id INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
            nom_acheteur TEXT DEFAULT '',
            quantite_recherchee REAL,
            unite_recherchee TEXT DEFAULT '',
            message TEXT NOT NULL,
            telephone_contact TEXT DEFAULT '',
            statut TEXT NOT NULL DEFAULT 'NON_LU' CHECK(statut IN ('NON_LU', 'LU', 'REPONDU', 'ARCHIVE')),
            date_creation DATETIME DEFAULT CURRENT_TIMESTAMP,
            date_mise_a_jour DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 5. Table Journal Administrateur
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS journal_admin (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            administrateur_id INTEGER NOT NULL REFERENCES utilisateurs(id),
            action TEXT NOT NULL,
            cible TEXT NOT NULL,
            date_action DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()

    # Exécuter les migrations non destructives si la base existait déjà
    migrer_db()

    # Initialisation contrôlée du compte administrateur et des données de démo si base vide
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM utilisateurs WHERE role = 'admin'")
    admin_existant = cursor.fetchone()
    if not admin_existant:
        logger.info("Création contrôlée du compte administrateur initial...")
        mdp_hash = generate_password_hash("AdminAgriPrix2026!", method="scrypt")
        cursor.execute("""
            INSERT INTO utilisateurs (nom, prenom, email, telephone, mot_de_passe_hash, role, region, departement, commune, statut)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            "Direction",
            "Administrateur",
            "admin@agriprix.sn",
            "+221770000000",
            mdp_hash,
            "admin",
            "Dakar",
            "Dakar",
            "Plateau",
            "actif"
        ))
        conn.commit()

    cursor.execute("SELECT COUNT(*) as nb FROM utilisateurs WHERE role = 'vendeur'")
    if cursor.fetchone()["nb"] == 0:
        logger.info("Insertion de données initiales réalistes pour la marketplace...")
        mdp_vendeur = generate_password_hash("Passer123!", method="scrypt")

        cursor.execute("""
            INSERT INTO utilisateurs (nom, prenom, email, telephone, mot_de_passe_hash, role, region, departement, commune, nom_commercial, presentation, verifie, statut)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'actif')
        """, (
            "Diallo", "Mamadou", "mamadou.diallo@agriprix.sn", "+221771234567",
            mdp_vendeur, "vendeur", "Thiès", "Thiès", "Notto Gouye Diama",
            "Ferme des Niayes Diallo", "Producteur maraîcher depuis 12 ans dans la zone des Niayes."
        ))
        vendeur1_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO utilisateurs (nom, prenom, email, telephone, mot_de_passe_hash, role, region, departement, commune, nom_commercial, presentation, verifie, statut)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'actif')
        """, (
            "Sarr", "Awa", "awa.sarr@agriprix.sn", "+221782345678",
            mdp_vendeur, "vendeur", "Saint-Louis", "Dagana", "Ross Béthio",
            "Coopérative Rizicole du Fleuve", "Riz local étuvé et patates douces cultivés dans la vallée du fleuve Sénégal."
        ))
        vendeur2_id = cursor.lastrowid

        mdp_acheteur = generate_password_hash("Passer123!", method="scrypt")
        cursor.execute("""
            INSERT INTO utilisateurs (nom, prenom, email, telephone, mot_de_passe_hash, role, region, departement, commune, statut)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            "Ndiaye", "Fatou", "fatou.ndiaye@agriprix.sn", "+221763456789",
            mdp_acheteur, "acheteur", "Dakar", "Dakar", "Almadies", "actif"
        ))

        annonces_initiales = [
            (
                vendeur1_id, "Oignons violets de Galmi", "Légumes",
                "Oignons bien séchés de qualité supérieure, récoltés dans la zone des Niayes. Conservation optimale.",
                1500, "Kilogramme", 450, "Thiès", "Thiès", "Notto Gouye Diama", "Marché central de Thiès", "default_product.svg", "+221771234567"
            ),
            (
                vendeur1_id, "Tomates fraîches plein champ", "Légumes",
                "Tomates mûres de première fraîcheur, idéales pour grossistes et commerçants de marchés urbains.",
                800, "Kilogramme", 500, "Thiès", "Mbour", "Sindia", "Marché central de Mbour", "default_product.svg", "+221771234567"
            ),
            (
                vendeur2_id, "Riz blanc parfumé de la Vallée", "Céréales",
                "Riz sénégalais étuvé de la vallée du fleuve Sénégal, 100% naturel sans brisure.",
                50, "Sac", 18500, "Saint-Louis", "Dagana", "Ross Béthio", "Marché de Dagana", "default_product.svg", "+221782345678"
            ),
            (
                vendeur2_id, "Patate douce orange", "Tubercules",
                "Patate douce riche en vitamines, récoltée fraîchement, disponible en gros ou demi-gros.",
                1200, "Kilogramme", 350, "Saint-Louis", "Saint-Louis", "Gandon", "Marché Sor", "default_product.svg", "+221782345678"
            ),
        ]

        for a in annonces_initiales:
            cursor.execute("""
                INSERT INTO produits (vendeur_id, nom, categorie, description, quantite, unite, prix, region, departement, commune, lieu_disponibilite, image, telephone_contact, statut)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PUBLIEE')
            """, a)

        conn.commit()

    conn.close()


def journaliser_action(admin_id, action, cible):
    """Enregistre une action administrative dans le journal d'audit."""
    try:
        conn = get_db_connection()
        conn.execute("""
            INSERT INTO journal_admin (administrateur_id, action, cible)
            VALUES (?, ?, ?)
        """, (admin_id, action, cible))
        conn.commit()
        conn.close()
    except Exception as e:
        logger.error("Erreur lors de la journalisation admin : %s", str(e))
