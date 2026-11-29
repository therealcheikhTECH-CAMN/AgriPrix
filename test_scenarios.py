"""
============================================================
AGRIPRIX - SUITE DE VALIDATION COMPLÈTE (15 SCÉNARIOS)
============================================================
Vérifie rigoureusement l'ensemble des 15 scénarios obligatoires demandés.
"""

import json
from app import app
from db import get_db_connection

def executer_tests():
    print("=" * 70)
    print("DÉMARRAGE DES TESTS AGRIPRIX (15 SCÉNARIOS OBLIGATOIRES)")
    print("=" * 70)

    client = app.test_client()

    # ------------------------------------------------------------
    # Scénario 1 : Un visiteur non connecté accède à l'accueil
    # ------------------------------------------------------------
    resp = client.get("/")
    assert resp.status_code == 200, f"Erreur code {resp.status_code}"
    html = resp.get_data(as_text=True)
    assert "AgriPrix" in html
    assert "intelligence artificielle" in html.lower() or "machine learning" in html.lower()
    assert "Marketplace" in html
    assert "Estimer les prix" in html
    assert "Explorer les produits" in html
    print("[Scénario 1] Visiteur non connecté accède à l'accueil : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 2 : Un visiteur non connecté utilise la prédiction des prix
    # ------------------------------------------------------------
    # Page GET
    resp = client.get("/estimation")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Estimation intelligente des prix" in html
    assert "Calculer les prix" in html

    # Calcul POST sans aucune session / compte
    payload = {
        "produit": "Oignon",
        "region": "Dakar",
        "marche": "Marché Sandaga",
        "periode_agricole": "Saison sèche",
        "annee": 2024,
        "mois": 3
    }
    resp = client.post("/api/predict", data=json.dumps(payload), content_type="application/json")
    assert resp.status_code == 200
    data = json.loads(resp.get_data(as_text=True))
    assert data["succes"] is True
    assert data["resultats"]["prix_detail"] > 0
    assert data["resultats"]["prix_gros"] > 0
    print(f"[Scénario 2] Prédiction sans compte (Gros: {data['resultats']['prix_gros_format']} F, Détail: {data['resultats']['prix_detail_format']} F) : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 3 : Un visiteur non connecté consulte la marketplace
    # ------------------------------------------------------------
    resp = client.get("/marketplace")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Marketplace Agricole" in html
    assert "FCFA" in html

    # Consultation de la fiche d'un produit
    resp = client.get("/marketplace/produit/1")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Oignons violets" in html or "Détail" in html
    print("[Scénario 3] Visiteur non connecté consulte la marketplace et les fiches : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 4 : Un paysan crée un compte et se connecte
    # ------------------------------------------------------------
    vendeur_email = "test.paysan@agriprix.sn"
    # Nettoyage préalable si déjà présent
    conn = get_db_connection()
    conn.execute("DELETE FROM utilisateurs WHERE email = ?", (vendeur_email,))
    conn.commit()
    conn.close()

    vendeur_data = {
        "nom": "Ba",
        "prenom": "Oumar",
        "email": vendeur_email,
        "telephone": "775551234",
        "role": "vendeur",
        "region": "Thiès",
        "departement": "Tivaouane",
        "commune": "Mont Rolland",
        "mot_de_passe": "Paysan2026!",
        "confirmation": "Paysan2026!"
    }
    resp = client.post("/inscription", data=vendeur_data, follow_redirects=True)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Oumar" in html
    assert "Espace Paysan / Vendeur" in html

    # Vérification de connexion avec session active
    with client.session_transaction() as sess:
        assert sess.get("user_role") == "vendeur"
        assert sess.get("user_email") == vendeur_email
    print("[Scénario 4] Inscription et connexion automatique d'un paysan : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 5 : Un paysan publie un produit
    # ------------------------------------------------------------
    produit_data = {
        "nom": "Piments frais de Mont Rolland",
        "categorie": "Légumes",
        "description": "Piments forts de première récolte, très parfumés.",
        "quantite": "200",
        "unite": "kg",
        "prix": "1500",
        "region": "Thiès",
        "departement": "Tivaouane",
        "commune": "Mont Rolland",
        "telephone_contact": "775551234"
    }
    resp = client.post("/vendeur/produits/ajouter", data=produit_data, follow_redirects=True)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Piments frais de Mont Rolland" in html

    conn = get_db_connection()
    nouveau_prod = conn.execute("SELECT id, nom, prix, vendeur_id FROM produits WHERE nom = ?", ("Piments frais de Mont Rolland",)).fetchone()
    conn.close()
    assert nouveau_prod is not None
    prod_id = nouveau_prod["id"]
    print(f"[Scénario 5] Publication d'un produit par le paysan (ID #{prod_id}) : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 6 : Un paysan modifie uniquement ses propres annonces
    # ------------------------------------------------------------
    # Modification de son propre produit
    modif_data = dict(produit_data)
    modif_data["prix"] = "1750"
    modif_data["description"] = "Piments forts mis à jour avec nouveau tarif."
    resp = client.post(f"/vendeur/produits/modifier/{prod_id}", data=modif_data, follow_redirects=True)
    assert resp.status_code == 200
    assert "mise à jour avec succès" in resp.get_data(as_text=True)

    # Tentative d'accès / modification du produit d'un AUTRE vendeur (ex: produit #1 d'un autre vendeur)
    resp_autre = client.get("/vendeur/produits/modifier/1", follow_redirects=True)
    html_autre = resp_autre.get_data(as_text=True)
    assert "introuvable" in html_autre or "autorisation" in html_autre
    print("[Scénario 6] Modification de ses propres annonces et blocage sur celles des autres : SUCCÈS")

    # Déconnexion du paysan
    client.get("/deconnexion")

    # ------------------------------------------------------------
    # Scénario 7 : Un acheteur crée un compte et se connecte
    # ------------------------------------------------------------
    acheteur_email = "test.acheteur@agriprix.sn"
    conn = get_db_connection()
    conn.execute("DELETE FROM utilisateurs WHERE email = ?", (acheteur_email,))
    conn.commit()
    conn.close()

    acheteur_data = {
        "nom": "Sow",
        "prenom": "Aminata",
        "email": acheteur_email,
        "telephone": "781112233",
        "role": "acheteur",
        "region": "Dakar",
        "departement": "Pikine",
        "commune": "Pikine Nord",
        "mot_de_passe": "Acheteur2026!",
        "confirmation": "Acheteur2026!"
    }
    resp = client.post("/inscription", data=acheteur_data, follow_redirects=True)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Aminata" in html
    assert "Espace Acheteur" in html
    print("[Scénario 7] Inscription et connexion d'un acheteur : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 8 : Un acheteur consulte les produits et contacte un vendeur
    # ------------------------------------------------------------
    contact_data = {
        "message": "Bonjour, je souhaite acheter 50 kg de piment pour mon restaurant à Dakar. Pouvez-vous livrer ?",
        "telephone_contact": "781112233"
    }
    resp = client.post(f"/acheteur/contacter/{prod_id}", data=contact_data, follow_redirects=True)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "transmise au producteur" in html

    # Vérification dans la base
    conn = get_db_connection()
    msg = conn.execute("SELECT * FROM contacts WHERE produit_id = ?", (prod_id,)).fetchone()
    conn.close()
    assert msg is not None
    assert "restaurant à Dakar" in msg["message"]
    print("[Scénario 8] Consultation et transmission de contact au vendeur : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 9 : Un acheteur ne peut pas accéder au tableau de bord vendeur
    # ------------------------------------------------------------
    resp = client.get("/vendeur/dashboard", follow_redirects=True)
    html = resp.get_data(as_text=True)
    assert "Accès refusé" in html
    assert "Mon Espace Acheteur" in html or "Espace Acheteur" in html
    print("[Scénario 9] Blocage d'un acheteur tentant d'accéder à l'espace vendeur : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 10 : Un vendeur ne peut pas accéder au tableau de bord administrateur
    # ------------------------------------------------------------
    client.get("/deconnexion")
    # Connexion en tant que paysan
    client.post("/connexion", data={"identifiant": vendeur_email, "mot_de_passe": "Paysan2026!"}, follow_redirects=True)
    
    resp = client.get("/admin/dashboard", follow_redirects=True)
    html = resp.get_data(as_text=True)
    assert "Accès refusé" in html
    print("[Scénario 10] Blocage d'un vendeur tentant d'accéder à l'espace administrateur : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 11 : Un utilisateur ne peut pas créer un compte administrateur par inscription publique
    # ------------------------------------------------------------
    client.get("/deconnexion")
    pirate_data = {
        "nom": "Hacker",
        "prenom": "Infiltrator",
        "email": "hacker@test.sn",
        "telephone": "770001122",
        "role": "admin",  # Tentative illégale
        "region": "Dakar",
        "departement": "Dakar",
        "mot_de_passe": "Piratage2026!",
        "confirmation": "Piratage2026!"
    }
    resp = client.post("/inscription", data=pirate_data, follow_redirects=True)
    html = resp.get_data(as_text=True)
    assert "non autorisée" in html or "Rôle invalide" in html

    conn = get_db_connection()
    hacker = conn.execute("SELECT * FROM utilisateurs WHERE email = 'hacker@test.sn'").fetchone()
    conn.close()
    assert hacker is None, "ERREUR : Un compte pirate a été créé !"
    print("[Scénario 11] Protection absolue contre l'inscription d'un compte administrateur : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 12 : Un administrateur peut gérer les utilisateurs et les annonces
    # ------------------------------------------------------------
    # Connexion avec le compte admin officiel
    resp = client.post("/connexion", data={"identifiant": "admin@agriprix.sn", "mot_de_passe": "AdminAgriPrix2026!"}, follow_redirects=True)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Panneau d'Administration" in html

    # Gestion utilisateur : modération / suspension d'un compte
    conn = get_db_connection()
    cible_user = conn.execute("SELECT id FROM utilisateurs WHERE email = ?", (vendeur_email,)).fetchone()
    conn.close()
    resp_toggle = client.post(f"/admin/utilisateurs/{cible_user['id']}/toggle", follow_redirects=True)
    assert resp_toggle.status_code == 200
    assert "suspendu" in resp_toggle.get_data(as_text=True)

    # Gestion annonce : modération / désactivation annonce
    resp_annonce_toggle = client.post(f"/admin/annonces/{prod_id}/toggle", follow_redirects=True)
    assert resp_annonce_toggle.status_code == 200
    assert "inactif" in resp_annonce_toggle.get_data(as_text=True)

    # Réactivation pour laisser l'état propre
    client.post(f"/admin/utilisateurs/{cible_user['id']}/toggle", follow_redirects=True)
    client.post(f"/admin/annonces/{prod_id}/toggle", follow_redirects=True)

    # Vérification du journal d'audit
    resp_journal = client.get("/admin/journal")
    assert resp_journal.status_code == 200
    html_journal = resp_journal.get_data(as_text=True)
    assert "Modération statut annonce" in html_journal
    print("[Scénario 12] L'administrateur gère les utilisateurs, annonces et journal d'audit : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 13 : La déconnexion fonctionne
    # ------------------------------------------------------------
    resp = client.get("/deconnexion", follow_redirects=True)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "déconnecté avec succès" in html
    with client.session_transaction() as sess:
        assert sess.get("user_id") is None
    print("[Scénario 13] Déconnexion complète de la session : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 14 : Les deux modèles de prédiction fonctionnent toujours
    # ------------------------------------------------------------
    test_ml_cases = [
        {"produit": "Oignon", "region": "Dakar", "marche": "Marché Sandaga", "periode": "Saison sèche", "annee": 2024, "mois": 3},
        {"produit": "Tomate", "region": "Thiès", "marche": "Marché central de Thiès", "periode": "Hivernage", "annee": 2025, "mois": 8},
        {"produit": "Riz local", "region": "Saint-Louis", "marche": "Marché Sor", "periode": "Saison sèche", "annee": 2025, "mois": 5},
    ]

    for c in test_ml_cases:
        p_res = client.post("/api/predict", data=json.dumps({
            "produit": c["produit"],
            "region": c["region"],
            "marche": c["marche"],
            "periode_agricole": c["periode"],
            "annee": c["annee"],
            "mois": c["mois"]
        }), content_type="application/json")
        assert p_res.status_code == 200
        p_data = json.loads(p_res.get_data(as_text=True))
        assert p_data["succes"] is True
        assert p_data["resultats"]["prix_detail"] > 0
        assert p_data["resultats"]["prix_gros"] > 0
        print(f"   -> ML check: {c['produit']} à {c['region']} -> Gros: {p_data['resultats']['prix_gros_format']} F, Détail: {p_data['resultats']['prix_detail_format']} F")
    print("[Scénario 14] Les deux modèles Random Forest existants fonctionnent parfaitement : SUCCÈS")

    # ------------------------------------------------------------
    # Scénario 15 : La prédiction reste utilisable sans compte
    # ------------------------------------------------------------
    # Vérification explicite : aucune session, aucun cookie d'authentification
    with client.session_transaction() as sess:
        assert len(sess) == 0

    resp_public_est = client.get("/estimation")
    assert resp_public_est.status_code == 200
    assert "Outil public gratuit — Accessible sans inscription" in resp_public_est.get_data(as_text=True)

    resp_predict = client.post("/estimation", data={
        "produit": "Arachide",
        "region": "Kaolack",
        "marche": "Marché central de Kaolack",
        "periode_agricole": "Hivernage",
        "annee": "2024",
        "mois": "10"
    })
    assert resp_predict.status_code == 200
    html_pred = resp_predict.get_data(as_text=True)
    assert "Résultats de l'estimation" in html_pred
    assert "Prix de gros estimé" in html_pred
    assert "Prix de détail estimé" in html_pred
    assert "Avertissement important" in html_pred
    print("[Scénario 15] Prédiction 100% accessible en libre-service sans compte : SUCCÈS")

    print("=" * 70)
    print("TOUS LES 15 SCÉNARIOS ONT ÉTÉ VALIDÉS AVEC SUCCÈS SANS AUCUNE ERREUR !")
    print("=" * 70)

if __name__ == "__main__":
    executer_tests()
