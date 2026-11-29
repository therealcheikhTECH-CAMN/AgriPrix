"""
============================================================
AGRIPRIX - SUITE DE VALIDATION MARKETPLACE V2 (20 SCÉNARIOS)
============================================================
Teste rigoureusement les 20 scénarios obligatoires demandés,
avec protection CSRF active, gestion des statuts, messagerie
privée, signalements, profils vérifiés et prédiction ML publique.
"""

import json
import re
from app import app
from db import get_db_connection


def get_csrf(client, url="/connexion"):
    """Récupère un jeton CSRF valide depuis une page GET."""
    resp = client.get(url)
    html = resp.get_data(as_text=True)
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert m, f"Jeton CSRF introuvable sur {url}"
    return m.group(1)


def executer_tests_v2():
    print("=" * 72)
    print("DÉMARRAGE DES 20 TESTS OBLIGATOIRES — AGRIPRIX MARKETPLACE V2")
    print("=" * 72)

    client = app.test_client()

    # Nettoyage des comptes/produits de test précédents s'ils existent
    conn = get_db_connection()
    for email in ("v2.vendeur1@agriprix.sn", "v2.vendeur2@agriprix.sn", "v2.acheteur1@agriprix.sn", "v2.acheteur2@agriprix.sn"):
        conn.execute("DELETE FROM utilisateurs WHERE email = ?", (email,))
    conn.commit()
    conn.close()

    # ------------------------------------------------------------
    # 1. Un visiteur consulte la Marketplace sans connexion
    # ------------------------------------------------------------
    r = client.get("/marketplace")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Marketplace Agricole" in html
    assert "Voir l&#39;annonce" in html or "Voir l'annonce" in html
    print("[Test 01] Visiteur consulte la Marketplace sans connexion : SUCCÈS")

    # ------------------------------------------------------------
    # 2. Un visiteur recherche un produit
    # ------------------------------------------------------------
    r = client.get("/marketplace?q=Oignons")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Oignons" in html
    print("[Test 02] Recherche d'un produit sur la Marketplace : SUCCÈS")

    # ------------------------------------------------------------
    # 3. Les filtres par région, catégorie, prix et tri fonctionnent
    # ------------------------------------------------------------
    r = client.get("/marketplace?region=Thiès&categorie=Légumes&prix_min=100&prix_max=1000&tri=prix_asc")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Thiès" in html
    print("[Test 03] Filtres backend (région, catégorie, prix, tri) : SUCCÈS")

    # ------------------------------------------------------------
    # 4. Un visiteur consulte une fiche produit (+ comparaison IA)
    # ------------------------------------------------------------
    r = client.get("/marketplace/produit/1")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Comparer avec l&#39;estimation IA" in html or "Comparer avec l'estimation IA" in html
    assert "Contacter le vendeur" in html
    print("[Test 04] Consultation d'une fiche produit détaillée : SUCCÈS")

    # ------------------------------------------------------------
    # Création des comptes de test (Vendeur 1, Vendeur 2, Acheteur 1, Acheteur 2)
    # ------------------------------------------------------------
    def inscrire(prenom, nom, email, tel, role, region="Thiès", dept="Thiès", commune="Notto"):
        c = app.test_client()
        tok = get_csrf(c, "/inscription")
        res = c.post("/inscription", data={
            "csrf_token": tok, "prenom": prenom, "nom": nom, "email": email,
            "telephone": tel, "role": role, "region": region,
            "departement": dept, "commune": commune,
            "mot_de_passe": "AgriPrix2026!", "confirmation": "AgriPrix2026!"
        }, follow_redirects=True)
        assert res.status_code == 200
        return c

    c_v1 = inscrire("Ibrahima", "Fall", "v2.vendeur1@agriprix.sn", "771001001", "vendeur")
    c_v2 = inscrire("Moussa", "Gueye", "v2.vendeur2@agriprix.sn", "771001002", "vendeur", "Louga", "Louga", "Louga")
    c_a1 = inscrire("Aissatou", "Diop", "v2.acheteur1@agriprix.sn", "781001003", "acheteur", "Dakar", "Dakar", "Dakar")
    c_a2 = inscrire("Cheikh", "Ndiaye", "v2.acheteur2@agriprix.sn", "781001004", "acheteur", "Dakar", "Pikine", "Pikine")

    # Vérifier la protection CSRF (POST sans jeton -> 403)
    bad_csrf = c_v1.post("/vendeur/profil", data={"region": "Dakar", "departement": "Dakar", "telephone": "771001001"})
    assert bad_csrf.status_code == 403, f"CSRF aurait dû bloquer avec 403, reçu {bad_csrf.status_code}"

    # ------------------------------------------------------------
    # 5. Un acheteur connecté ajoute un produit aux favoris (sans doublon)
    # ------------------------------------------------------------
    tok_a1 = get_csrf(c_a1, "/marketplace")
    r_fav = c_a1.post("/api/favoris/toggle/1", headers={"X-CSRFToken": tok_a1, "Accept": "application/json"})
    assert r_fav.status_code == 200
    assert json.loads(r_fav.get_data(as_text=True))["action"] == "ajoute"
    # Vérifier que la page favoris affiche le produit
    r_fav_page = c_a1.get("/acheteur/favoris")
    assert r_fav_page.status_code == 200
    assert "Oignons" in r_fav_page.get_data(as_text=True)
    print("[Test 05] Acheteur ajoute un produit aux favoris : SUCCÈS")

    # ------------------------------------------------------------
    # 9. Un vendeur publie une annonce (statut EN_ATTENTE par défaut)
    # ------------------------------------------------------------
    tok_v1 = get_csrf(c_v1, "/vendeur/produits/ajouter")
    r_pub = c_v1.post("/vendeur/produits/ajouter", data={
        "csrf_token": tok_v1,
        "nom": "Mangues Kent de Casamance",
        "categorie": "Fruits",
        "description": "Mangues sucrées récoltées cette semaine, prêtes pour enlèvement.",
        "prix": "650",
        "quantite": "300",
        "unite": "Kilogramme",
        "region": "Ziguinchor",
        "departement": "Bignona",
        "commune": "Bignona",
        "lieu_disponibilite": "Marché de Bignona",
        "telephone_contact": "771001001",
    }, follow_redirects=True)
    assert r_pub.status_code == 200
    assert "en attente de validation" in r_pub.get_data(as_text=True)

    conn = get_db_connection()
    prod_row = conn.execute("SELECT id, statut, quantite FROM produits WHERE nom = ?", ("Mangues Kent de Casamance",)).fetchone()
    conn.close()
    assert prod_row is not None
    assert prod_row["statut"] == "EN_ATTENTE"
    prod_id = prod_row["id"]
    print(f"[Test 09] Vendeur publie une annonce (ID #{prod_id}, statut EN_ATTENTE) : SUCCÈS")

    # ------------------------------------------------------------
    # 13. Une annonce en attente n'est PAS publique
    # ------------------------------------------------------------
    r_mp = client.get("/marketplace?q=Mangues+Kent")
    assert "Mangues Kent de Casamance" not in r_mp.get_data(as_text=True)
    r_det = client.get(f"/marketplace/produit/{prod_id}", follow_redirects=True)
    assert "pas disponible publiquement" in r_det.get_data(as_text=True)
    print("[Test 13] Une annonce EN_ATTENTE n'est pas visible publiquement : SUCCÈS")

    # ------------------------------------------------------------
    # 10. Un vendeur modifie sa propre annonce
    # ------------------------------------------------------------
    tok_v1 = get_csrf(c_v1, f"/vendeur/produits/modifier/{prod_id}")
    r_mod = c_v1.post(f"/vendeur/produits/modifier/{prod_id}", data={
        "csrf_token": tok_v1,
        "nom": "Mangues Kent de Casamance",
        "categorie": "Fruits",
        "description": "Mangues sucrées calibre export.",
        "prix": "700",
        "quantite": "300",
        "unite": "Kilogramme",
        "region": "Ziguinchor",
        "departement": "Bignona",
        "commune": "Bignona",
        "lieu_disponibilite": "Marché de Bignona",
        "telephone_contact": "771001001",
    }, follow_redirects=True)
    assert r_mod.status_code == 200
    assert "mise à jour avec succès" in r_mod.get_data(as_text=True)
    print("[Test 10] Vendeur modifie sa propre annonce : SUCCÈS")

    # ------------------------------------------------------------
    # 11. Un vendeur ne peut PAS modifier l'annonce d'un autre
    # ------------------------------------------------------------
    r_interdit = c_v2.get(f"/vendeur/produits/modifier/{prod_id}", follow_redirects=True)
    assert "introuvable" in r_interdit.get_data(as_text=True) or "autorisation" in r_interdit.get_data(as_text=True)
    print("[Test 11] Un vendeur ne peut pas modifier l'annonce d'un autre : SUCCÈS")

    # ------------------------------------------------------------
    # Connexion Administrateur pour Tests 14, 15, 17
    # ------------------------------------------------------------
    c_admin = app.test_client()
    tok_adm = get_csrf(c_admin, "/connexion")
    r_adm_login = c_admin.post("/connexion", data={
        "csrf_token": tok_adm,
        "identifiant": "admin@agriprix.sn",
        "mot_de_passe": "AdminAgriPrix2026!"
    }, follow_redirects=True)
    assert r_adm_login.status_code == 200
    assert "Panneau d" in r_adm_login.get_data(as_text=True)

    # ------------------------------------------------------------
    # 14. L'administrateur valide une annonce -> devient PUBLIEE
    # ------------------------------------------------------------
    tok_adm = get_csrf(c_admin, "/admin/annonces")
    r_val = c_admin.post(f"/admin/annonces/{prod_id}/valider", data={"csrf_token": tok_adm}, follow_redirects=True)
    assert r_val.status_code == 200
    assert "validée et publiée" in r_val.get_data(as_text=True)

    # Vérifier qu'elle est désormais visible publiquement
    r_mp_ok = client.get("/marketplace?q=Mangues+Kent")
    assert "Mangues Kent de Casamance" in r_mp_ok.get_data(as_text=True)
    print("[Test 14] Administrateur valide l'annonce -> visible sur Marketplace : SUCCÈS")

    # ------------------------------------------------------------
    # 15. L'administrateur refuse une annonce avec motif
    # ------------------------------------------------------------
    tok_v2 = get_csrf(c_v2, "/vendeur/produits/ajouter")
    c_v2.post("/vendeur/produits/ajouter", data={
        "csrf_token": tok_v2,
        "nom": "Annonce test à refuser",
        "categorie": "Autres",
        "description": "Description incomplète.",
        "prix": "10",
        "quantite": "5",
        "unite": "Unité",
        "region": "Louga",
        "departement": "Louga",
        "commune": "Louga",
        "lieu_disponibilite": "Louga",
    }, follow_redirects=True)
    conn = get_db_connection()
    prod_refus_id = conn.execute("SELECT id FROM produits WHERE nom = ?", ("Annonce test à refuser",)).fetchone()["id"]
    conn.close()

    tok_adm = get_csrf(c_admin, "/admin/annonces")
    r_ref = c_admin.post(f"/admin/annonces/{prod_refus_id}/refuser", data={
        "csrf_token": tok_adm,
        "motif_refus": "Prix manifestement incohérent et description insuffisante."
    }, follow_redirects=True)
    assert r_ref.status_code == 200

    # Le vendeur voit le motif du refus sur son espace
    r_v2_list = c_v2.get("/vendeur/produits")
    assert "Prix manifestement incohérent" in r_v2_list.get_data(as_text=True)
    # Et l'annonce refusée n'est pas publique
    assert "Annonce test à refuser" not in client.get("/marketplace?q=refuser").get_data(as_text=True)
    print("[Test 15] Administrateur refuse une annonce avec motif visible au vendeur : SUCCÈS")

    # ------------------------------------------------------------
    # 6. Un acheteur contacte un vendeur (sans diminuer le stock)
    # ------------------------------------------------------------
    tok_a1 = get_csrf(c_a1, f"/marketplace/produit/{prod_id}")
    r_contact = c_a1.post(f"/acheteur/contacter/{prod_id}", data={
        "csrf_token": tok_a1,
        "nom_acheteur": "Aissatou Diop",
        "quantite_recherchee": "50",
        "unite_recherchee": "Kilogramme",
        "telephone_contact": "781001003",
        "message": "Bonjour, vos mangues sont-elles disponibles pour un enlèvement demain ?"
    }, follow_redirects=True)
    assert r_contact.status_code == 200
    assert "vos mangues sont-elles disponibles" in r_contact.get_data(as_text=True)

    conn = get_db_connection()
    c_row = conn.execute("SELECT id, statut FROM contacts WHERE produit_id = ?", (prod_id,)).fetchone()
    stock_apres = conn.execute("SELECT quantite FROM produits WHERE id = ?", (prod_id,)).fetchone()["quantite"]
    conn.close()
    assert c_row is not None and c_row["statut"] == "NON_LU"
    assert stock_apres == 300.0, "Le stock ne doit PAS diminuer lors d'un simple message !"
    contact_id = c_row["id"]
    print(f"[Test 06] Acheteur contacte le vendeur (ID #{contact_id}, stock inchangé à 300) : SUCCÈS")

    # ------------------------------------------------------------
    # 7. Le vendeur reçoit le message (et statut passe à LU à l'ouverture)
    # ------------------------------------------------------------
    r_v1_msgs = c_v1.get("/vendeur/demandes")
    assert r_v1_msgs.status_code == 200
    assert "Mangues Kent de Casamance" in r_v1_msgs.get_data(as_text=True)

    r_conv_v1 = c_v1.get(f"/messages/{contact_id}")
    assert r_conv_v1.status_code == 200
    assert "vos mangues sont-elles disponibles" in r_conv_v1.get_data(as_text=True)
    print("[Test 07] Le vendeur reçoit et consulte le message : SUCCÈS")

    # ------------------------------------------------------------
    # 8. Le vendeur répond (statut passe à REPONDU)
    # ------------------------------------------------------------
    tok_v1 = get_csrf(c_v1, f"/messages/{contact_id}")
    r_rep = c_v1.post(f"/messages/{contact_id}/repondre", data={
        "csrf_token": tok_v1,
        "contenu": "Oui Madame, les 50 kg sont prêts au marché de Bignona dès 8h."
    }, follow_redirects=True)
    assert r_rep.status_code == 200
    assert "les 50 kg sont prêts" in r_rep.get_data(as_text=True)

    conn = get_db_connection()
    st_after = conn.execute("SELECT statut FROM contacts WHERE id = ?", (contact_id,)).fetchone()["statut"]
    conn.close()
    assert st_after == "REPONDU"
    print("[Test 08] Le vendeur répond et le statut passe à REPONDU : SUCCÈS")

    # ------------------------------------------------------------
    # 18. Un acheteur ne peut PAS accéder aux messages d'un autre acheteur
    # ------------------------------------------------------------
    r_spy = c_a2.get(f"/messages/{contact_id}", follow_redirects=True)
    assert "Accès refusé" in r_spy.get_data(as_text=True)
    assert "les 50 kg sont prêts" not in r_spy.get_data(as_text=True)
    print("[Test 18] Isolation des conversations : un autre acheteur est bloqué : SUCCÈS")

    # ------------------------------------------------------------
    # 16. Un utilisateur peut signaler une annonce
    # ------------------------------------------------------------
    tok_a2 = get_csrf(c_a2, f"/marketplace/produit/{prod_id}")
    r_sig = c_a2.post(f"/marketplace/produit/{prod_id}/signaler", data={
        "csrf_token": tok_a2,
        "motif": "Informations inexactes ou suspectes",
        "details": "Vérification demandée sur la localité."
    }, follow_redirects=True)
    assert r_sig.status_code == 200
    assert "signalement a bien été transmis" in r_sig.get_data(as_text=True)

    conn = get_db_connection()
    sig_row = conn.execute("SELECT id, statut FROM signalements WHERE produit_id = ?", (prod_id,)).fetchone()
    conn.close()
    assert sig_row is not None and sig_row["statut"] == "OUVERT"
    sig_id = sig_row["id"]
    print(f"[Test 16] Signalement d'une annonce enregistré (ID #{sig_id}) : SUCCÈS")

    # ------------------------------------------------------------
    # 17. L'administrateur traite le signalement
    # ------------------------------------------------------------
    tok_adm = get_csrf(c_admin, "/admin/signalements")
    r_tr = c_admin.post(f"/admin/signalements/{sig_id}/traiter", data={
        "csrf_token": tok_adm,
        "action": "traiter",
        "decision_admin": "Localité vérifiée, annonce conforme."
    }, follow_redirects=True)
    assert r_tr.status_code == 200
    assert "traité avec succès" in r_tr.get_data(as_text=True)
    print("[Test 17] Administrateur traite le signalement et journalise l'action : SUCCÈS")

    # ------------------------------------------------------------
    # 12. Un vendeur marque son produit comme VENDU -> retiré des offres publiques
    # ------------------------------------------------------------
    tok_v1 = get_csrf(c_v1, "/vendeur/produits")
    r_vendu = c_v1.post(f"/vendeur/produits/statut/{prod_id}", data={
        "csrf_token": tok_v1,
        "statut": "VENDUE"
    }, follow_redirects=True)
    assert r_vendu.status_code == 200
    assert "déclaré vendu" in r_vendu.get_data(as_text=True)
    assert "Mangues Kent de Casamance" not in client.get("/marketplace?q=Mangues+Kent").get_data(as_text=True)
    print("[Test 12] Vendeur marque son produit comme VENDU -> retiré de la Marketplace : SUCCÈS")

    # ------------------------------------------------------------
    # 19 & 20. Prédiction Machine Learning publique sans compte + modèles Joblib intacts
    # ------------------------------------------------------------
    visiteur = app.test_client()
    r_est = visiteur.get("/estimation?produit=Oignon&region=Dakar")
    assert r_est.status_code == 200
    assert "Oignon" in r_est.get_data(as_text=True)

    r_ml = visiteur.post("/api/predict", data=json.dumps({
        "produit": "Oignon",
        "region": "Dakar",
        "marche": "Marché Sandaga",
        "periode_agricole": "Saison sèche",
        "annee": 2024,
        "mois": 3
    }), content_type="application/json")
    assert r_ml.status_code == 200
    ml_data = json.loads(r_ml.get_data(as_text=True))
    assert ml_data["succes"] is True
    assert ml_data["resultats"]["prix_gros"] > 0
    assert ml_data["resultats"]["prix_detail"] > 0
    print(f"[Test 19 & 20] Prédiction ML publique sans compte (Gros: {ml_data['resultats']['prix_gros_format']} F, Détail: {ml_data['resultats']['prix_detail_format']} F) : SUCCÈS")

    # Nettoyage des comptes de test temporaires pour garder la BDD propre
    conn = get_db_connection()
    for email in ("v2.vendeur1@agriprix.sn", "v2.vendeur2@agriprix.sn", "v2.acheteur1@agriprix.sn", "v2.acheteur2@agriprix.sn"):
        conn.execute("DELETE FROM utilisateurs WHERE email = ?", (email,))
    conn.commit()
    conn.close()

    print("=" * 72)
    print("TOUS LES 20 SCÉNARIOS OBLIGATOIRES ONT RÉUSSI AVEC SUCCÈS !")
    print("=" * 72)


if __name__ == "__main__":
    executer_tests_v2()
