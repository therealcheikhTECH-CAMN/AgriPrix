"""
============================================================
AGRIPRIX - SCRIPT D'INITIALISATION DES DONNÉES DE DÉMONSTRATION
============================================================
Usage :
    python creer_donnees_demo.py

IMPORTANT :
- Ce script est strictement destiné aux tests locaux.
- Il est 100% non destructif et idempotent : il ne supprime
  jamais d'utilisateurs ou de données existantes et évite
  les doublons à chaque exécution.
- Les mots de passe sont hachés via auth.hacher_mot_de_passe().
"""

from db import get_db_connection, init_db
from auth import hacher_mot_de_passe

COMPTES_DEMO = [
    {
        "profil": "Administrateur",
        "prenom": "Administrateur",
        "nom": "AgriPrix",
        "email": "admin.demo@agriprix.sn",
        "telephone": "+221770001000",
        "mot_de_passe": "AdminDemo#2026!",
        "role": "admin",
        "region": "Dakar",
        "departement": "Dakar",
        "commune": "Plateau",
        "nom_commercial": "",
        "presentation": "Compte administrateur de démonstration locale.",
        "verifie": 0,
        "afficher_telephone": 0,
    },
    {
        "profil": "Vendeur 1",
        "prenom": "Mamadou",
        "nom": "Diallo",
        "email": "vendeur1.demo@agriprix.sn",
        "telephone": "+221771112233",
        "mot_de_passe": "Vendeur1#2026!",
        "role": "vendeur",
        "region": "Thiès",
        "departement": "Thiès",
        "commune": "Notto Gouye Diama",
        "nom_commercial": "Ferme Maraîchère Diallo",
        "presentation": "Producteur d'oignons, pommes de terre et mil dans la zone des Niayes et le bassin arachidier.",
        "verifie": 1,
        "afficher_telephone": 1,
    },
    {
        "profil": "Vendeur 2",
        "prenom": "Awa",
        "nom": "Ndiaye",
        "email": "vendeur2.demo@agriprix.sn",
        "telephone": "+221782223344",
        "mot_de_passe": "Vendeur2#2026!",
        "role": "vendeur",
        "region": "Saint-Louis",
        "departement": "Dagana",
        "commune": "Ross Béthio",
        "nom_commercial": "Coopérative Agricole Awa Ndiaye",
        "presentation": "Spécialisée dans le riz local de la vallée, le maïs jaune et les tomates fraîches.",
        "verifie": 0,
        "afficher_telephone": 1,
    },
    {
        "profil": "Acheteur 1",
        "prenom": "Fatou",
        "nom": "Diop",
        "email": "acheteur1.demo@agriprix.sn",
        "telephone": "+221763334455",
        "mot_de_passe": "Acheteur1#2026!",
        "role": "acheteur",
        "region": "Dakar",
        "departement": "Dakar",
        "commune": "Mermoz-Sacré-Cœur",
        "nom_commercial": "",
        "presentation": "",
        "verifie": 0,
        "afficher_telephone": 0,
    },
    {
        "profil": "Acheteur 2",
        "prenom": "Ibrahima",
        "nom": "Fall",
        "email": "acheteur2.demo@agriprix.sn",
        "telephone": "+221704445566",
        "mot_de_passe": "Acheteur2#2026!",
        "role": "acheteur",
        "region": "Thiès",
        "departement": "Mbour",
        "commune": "Saly",
        "nom_commercial": "",
        "presentation": "",
        "verifie": 0,
        "afficher_telephone": 0,
    },
]


def initialiser_donnees_demo():
    """Crée les comptes et données de démonstration sans doublon ni suppression."""
    # S'assurer que le schéma et les migrations non destructives sont à jour
    init_db()

    conn = get_db_connection()
    cursor = conn.cursor()

    rapport = {
        "comptes_crees": 0,
        "comptes_existants": 0,
        "annonces_creees": 0,
        "annonces_existantes": 0,
        "favoris_ajoutes": 0,
        "conversations_creees": 0,
        "signalements_crees": 0,
        "journaux_crees": 0,
    }

    # 1. Création idempotente des 5 comptes de démonstration
    user_ids = {}
    for c in COMPTES_DEMO:
        existant = cursor.execute(
            "SELECT id FROM utilisateurs WHERE email = ?", (c["email"],)
        ).fetchone()

        if existant:
            user_ids[c["email"]] = existant["id"]
            rapport["comptes_existants"] += 1
        else:
            mdp_hash = hacher_mot_de_passe(c["mot_de_passe"])
            cursor.execute("""
                INSERT INTO utilisateurs (
                    nom, prenom, email, telephone, mot_de_passe_hash, role,
                    region, departement, commune, nom_commercial, presentation,
                    verifie, afficher_telephone, statut
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'actif')
            """, (
                c["nom"], c["prenom"], c["email"], c["telephone"], mdp_hash, c["role"],
                c["region"], c["departement"], c["commune"], c["nom_commercial"],
                c["presentation"], c["verifie"], c["afficher_telephone"]
            ))
            user_ids[c["email"]] = cursor.lastrowid
            rapport["comptes_crees"] += 1

    admin_id = user_ids["admin.demo@agriprix.sn"]
    v1_id = user_ids["vendeur1.demo@agriprix.sn"]
    v2_id = user_ids["vendeur2.demo@agriprix.sn"]
    a1_id = user_ids["acheteur1.demo@agriprix.sn"]
    a2_id = user_ids["acheteur2.demo@agriprix.sn"]

    # 2. Création idempotente des annonces agricoles de démonstration
    annonces_demo = [
        {
            "vendeur_id": v2_id,
            "nom": "Riz local parfumé de Ross Béthio",
            "categorie": "Céréales",
            "description": "Riz blanc décortiqué et trié, récolte récente de la vallée du fleuve Sénégal. Disponible en sacs de 50 kg pour grossistes et détaillants.",
            "prix": 19000,
            "quantite": 120,
            "unite": "Sac",
            "region": "Saint-Louis",
            "departement": "Dagana",
            "commune": "Ross Béthio",
            "lieu_disponibilite": "Magasin coopérative Ross Béthio",
            "telephone_contact": "+221782223344",
            "statut": "PUBLIEE",
        },
        {
            "vendeur_id": v2_id,
            "nom": "Maïs jaune sec en grains",
            "categorie": "Céréales",
            "description": "Maïs jaune bien séché, faible taux d'humidité, adapté à la consommation humaine et à l'alimentation animale.",
            "prix": 280,
            "quantite": 2500,
            "unite": "Kilogramme",
            "region": "Kaolack",
            "departement": "Nioro du Rip",
            "commune": "Paoskoto",
            "lieu_disponibilite": "Marché de Nioro",
            "telephone_contact": "+221782223344",
            "statut": "PUBLIEE",
        },
        {
            "vendeur_id": v1_id,
            "nom": "Mil souna nettoyé du Sine",
            "categorie": "Céréales",
            "description": "Mil souna de première qualité, vanné et prêt pour la transformation ou la vente en gros.",
            "prix": 320,
            "quantite": 1800,
            "unite": "Kilogramme",
            "region": "Fatick",
            "departement": "Fatick",
            "commune": "Niakhar",
            "lieu_disponibilite": "Marché central de Fatick",
            "telephone_contact": "+221771112233",
            "statut": "EN_ATTENTE",
        },
        {
            "vendeur_id": v1_id,
            "nom": "Oignon local violet des Niayes",
            "categorie": "Légumes",
            "description": "Oignon violet calibre moyen à gros, bien ressuyé, bonne tenue au stockage. Enlèvement possible bord champ ou marché de Thiès.",
            "prix": 460,
            "quantite": 3000,
            "unite": "Kilogramme",
            "region": "Thiès",
            "departement": "Thiès",
            "commune": "Notto Gouye Diama",
            "lieu_disponibilite": "Marché central de Thiès",
            "telephone_contact": "+221771112233",
            "statut": "PUBLIEE",
        },
        {
            "vendeur_id": v1_id,
            "nom": "Pomme de terre fraîche de Lompoul",
            "categorie": "Tubercules",
            "description": "Pommes de terre récoltées dans les Niayes de Louga, peau fine et chair ferme. Annonce temporairement mise en pause en attendant le prochain lot.",
            "prix": 520,
            "quantite": 900,
            "unite": "Kilogramme",
            "region": "Louga",
            "departement": "Kébémer",
            "commune": "Lompoul",
            "lieu_disponibilite": "Marché central de Louga",
            "telephone_contact": "+221771112233",
            "statut": "SUSPENDUE",
        },
        {
            "vendeur_id": v2_id,
            "nom": "Tomate fraîche de saison",
            "categorie": "Légumes",
            "description": "Tomates rondes bien mûres et fermes, conditionnées en caisses ventilées pour préserver la fraîcheur pendant le transport.",
            "prix": 480,
            "quantite": 1100,
            "unite": "Kilogramme",
            "region": "Thiès",
            "departement": "Mbour",
            "commune": "Sindia",
            "lieu_disponibilite": "Marché central de Mbour",
            "telephone_contact": "+221782223344",
            "statut": "PUBLIEE",
        },
        {
            "vendeur_id": v2_id,
            "nom": "Tomate allongée Roma (lot à valider)",
            "categorie": "Légumes",
            "description": "Tomates allongées idéales pour la transformation en concentré ou la restauration collective. Lot fraîchement récolté.",
            "prix": 440,
            "quantite": 750,
            "unite": "Kilogramme",
            "region": "Saint-Louis",
            "departement": "Saint-Louis",
            "commune": "Gandon",
            "lieu_disponibilite": "Marché Sor",
            "telephone_contact": "+221782223344",
            "statut": "EN_ATTENTE",
        },
    ]

    produit_ids = {}
    for a in annonces_demo:
        existant = cursor.execute(
            "SELECT id FROM produits WHERE vendeur_id = ? AND nom = ?",
            (a["vendeur_id"], a["nom"])
        ).fetchone()

        if existant:
            produit_ids[a["nom"]] = existant["id"]
            rapport["annonces_existantes"] += 1
        else:
            cursor.execute("""
                INSERT INTO produits (
                    vendeur_id, nom, categorie, description, quantite, unite, prix,
                    region, departement, commune, lieu_disponibilite,
                    image, telephone_contact, statut
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'default_product.svg', ?, ?)
            """, (
                a["vendeur_id"], a["nom"], a["categorie"], a["description"],
                a["quantite"], a["unite"], a["prix"], a["region"],
                a["departement"], a["commune"], a["lieu_disponibilite"],
                a["telephone_contact"], a["statut"]
            ))
            produit_ids[a["nom"]] = cursor.lastrowid
            rapport["annonces_creees"] += 1

    id_riz = produit_ids["Riz local parfumé de Ross Béthio"]
    id_mais = produit_ids["Maïs jaune sec en grains"]
    id_oignon = produit_ids["Oignon local violet des Niayes"]
    id_tomate = produit_ids["Tomate fraîche de saison"]

    # 3. Favoris de démonstration (sans doublon)
    favoris_demo = [
        (a1_id, id_oignon),
        (a1_id, id_riz),
        (a2_id, id_riz),
        (a2_id, id_tomate),
    ]
    for acheteur_id, prod_id in favoris_demo:
        res = cursor.execute(
            "INSERT OR IGNORE INTO favoris (acheteur_id, produit_id) VALUES (?, ?)",
            (acheteur_id, prod_id)
        )
        if res.rowcount > 0:
            rapport["favoris_ajoutes"] += 1

    # 4. Conversations / messages de démonstration
    conversations_demo = [
        # Scénario A : Acheteur 1 demande le prix d'une annonce -> NON_LU (notification pour Vendeur 1)
        {
            "acheteur_id": a1_id,
            "vendeur_id": v1_id,
            "produit_id": id_oignon,
            "nom_acheteur": "Fatou Diop",
            "quantite_recherchee": 150,
            "unite_recherchee": "Kilogramme",
            "telephone_contact": "+221763334455",
            "message": "Bonjour M. Diallo, votre prix de 460 FCFA/kg pour l'oignon violet est-il négociable pour un achat de 150 kg ?",
            "statut": "NON_LU",
            "reponse": None,
        },
        # Scénario B : Acheteur 2 demande une quantité importante -> REPONDU par Vendeur 2
        {
            "acheteur_id": a2_id,
            "vendeur_id": v2_id,
            "produit_id": id_riz,
            "nom_acheteur": "Ibrahima Fall",
            "quantite_recherchee": 40,
            "unite_recherchee": "Sac",
            "telephone_contact": "+221704445566",
            "message": "Bonjour Mme Ndiaye, je représente un grossiste à Mbour et je recherche 40 sacs de riz local. Est-il possible de préparer le lot cette semaine ?",
            "statut": "REPONDU",
            "reponse": {
                "expediteur_id": v2_id,
                "contenu": "Bonjour M. Fall, oui les 40 sacs sont bien disponibles au magasin de Ross Béthio. Nous pouvons convenir d'un rendez-vous demain matin pour le contrôle qualité et le chargement.",
            },
        },
        # Scénario C : Acheteur 1 contacte Vendeur 2 sur les tomates -> LU
        {
            "acheteur_id": a1_id,
            "vendeur_id": v2_id,
            "produit_id": id_tomate,
            "nom_acheteur": "Fatou Diop",
            "quantite_recherchee": 80,
            "unite_recherchee": "Kilogramme",
            "telephone_contact": "+221763334455",
            "message": "Bonjour, vos tomates fraîches sont-elles disponibles dès demain matin au marché de Mbour ?",
            "statut": "LU",
            "reponse": None,
        },
    ]

    for conv in conversations_demo:
        existant = cursor.execute("""
            SELECT id FROM contacts
            WHERE acheteur_id = ? AND vendeur_id = ? AND produit_id = ? AND message = ?
        """, (conv["acheteur_id"], conv["vendeur_id"], conv["produit_id"], conv["message"])).fetchone()

        if not existant:
            cursor.execute("""
                INSERT INTO contacts (
                    acheteur_id, vendeur_id, produit_id, nom_acheteur,
                    quantite_recherchee, unite_recherchee, message,
                    telephone_contact, statut
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                conv["acheteur_id"], conv["vendeur_id"], conv["produit_id"],
                conv["nom_acheteur"], conv["quantite_recherchee"], conv["unite_recherchee"],
                conv["message"], conv["telephone_contact"], conv["statut"]
            ))
            contact_id = cursor.lastrowid
            if conv["reponse"]:
                cursor.execute("""
                    INSERT INTO messages (contact_id, expediteur_id, contenu)
                    VALUES (?, ?, ?)
                """, (contact_id, conv["reponse"]["expediteur_id"], conv["reponse"]["contenu"]))
            rapport["conversations_creees"] += 1

    # 5. Signalement de démonstration (OUVERT pour modération admin)
    sig_motif = "Prix trompeur ou incohérent"
    sig_details = "Signalement de démonstration : vérification souhaitée sur le prix au kilogramme annoncé."
    sig_existant = cursor.execute("""
        SELECT id FROM signalements
        WHERE produit_id = ? AND utilisateur_id = ? AND motif = ?
    """, (id_mais, a2_id, sig_motif)).fetchone()

    if not sig_existant:
        cursor.execute("""
            INSERT INTO signalements (produit_id, utilisateur_id, motif, details, statut)
            VALUES (?, ?, ?, ?, 'OUVERT')
        """, (id_mais, a2_id, sig_motif, sig_details))
        rapport["signalements_crees"] += 1

    # 6. Entrées de journal administrateur de démonstration
    journaux_demo = [
        ("Vérification profil producteur (badge attribué)", f"Vendeur #{v1_id} (Mamadou Diallo)"),
        ("Validation annonce -> PUBLIEE", f"Produit #{id_oignon} (Oignon local violet des Niayes)"),
    ]
    for action, cible in journaux_demo:
        j_existant = cursor.execute("""
            SELECT id FROM journal_admin
            WHERE administrateur_id = ? AND action = ? AND cible = ?
        """, (admin_id, action, cible)).fetchone()
        if not j_existant:
            cursor.execute("""
                INSERT INTO journal_admin (administrateur_id, action, cible)
                VALUES (?, ?, ?)
            """, (admin_id, action, cible))
            rapport["journaux_crees"] += 1

    conn.commit()
    conn.close()
    return rapport


if __name__ == "__main__":
    res = initialiser_donnees_demo()
    print("=" * 64)
    print("INITIALISATION DES DONNÉES DE DÉMONSTRATION AGRIPRIX TERMINÉE")
    print("=" * 64)
    print(f"Comptes créés         : {res['comptes_crees']} (déjà existants : {res['comptes_existants']})")
    print(f"Annonces créées       : {res['annonces_creees']} (déjà existantes : {res['annonces_existantes']})")
    print(f"Favoris ajoutés       : {res['favoris_ajoutes']}")
    print(f"Conversations créées  : {res['conversations_creees']}")
    print(f"Signalements créés    : {res['signalements_crees']}")
    print(f"Journaux admin créés  : {res['journaux_crees']}")
