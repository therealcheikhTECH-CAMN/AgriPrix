"""
============================================================
AGRIPRIX - TESTS RÉPUTATION & CERTIFICATION (14 SCÉNARIOS)
============================================================
Exécute réellement les 14 scénarios obligatoires de la section 11
puis nettoie uniquement les comptes de test temporaires.
"""

import json
import re
from app import app
from db import get_db_connection
from reputation import calculer_reputation_vendeur, synchroniser_eligibilite

app.config["PROPAGATE_EXCEPTIONS"] = True


def get_csrf(client, url="/connexion"):
    r = client.get(url)
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', r.get_data(as_text=True))
    assert m, f"CSRF absent sur {url}"
    return m.group(1)


def inscrire(prenom, nom, email, tel, role):
    c = app.test_client()
    tok = get_csrf(c, "/inscription")
    r = c.post("/inscription", data={
        "csrf_token": tok, "prenom": prenom, "nom": nom, "email": email,
        "telephone": tel, "role": role, "region": "Thiès",
        "departement": "Thiès", "commune": "Thiès",
        "mot_de_passe": "TestCert2026!", "confirmation": "TestCert2026!"
    }, follow_redirects=True)
    assert r.status_code == 200
    return c


def login(email, mdp):
    c = app.test_client()
    tok = get_csrf(c, "/connexion")
    r = c.post("/connexion", data={"csrf_token": tok, "identifiant": email, "mot_de_passe": mdp})
    assert r.status_code == 302, f"Échec login {email}: {r.status_code}"
    return c


def executer_tests():
    print("=" * 72)
    print("TESTS RÉPUTATION & CERTIFICATION DES VENDEURS (14 SCÉNARIOS)")
    print("=" * 72)

    test_emails = [
        "cert.vendeur@agriprix.sn",
        "cert.ach1@agriprix.sn",
        "cert.ach2@agriprix.sn",
        "cert.ach3@agriprix.sn",
        "cert.ach4@agriprix.sn",
        "cert.ach5@agriprix.sn",
        "cert.ach6@agriprix.sn",
    ]
    conn = get_db_connection()
    for em in test_emails:
        conn.execute("DELETE FROM utilisateurs WHERE email = ?", (em,))
    conn.commit()
    conn.close()

    # Création d'un vendeur de test + 6 acheteurs de test
    c_vendeur = inscrire("Modou", "Ndiaye", "cert.vendeur@agriprix.sn", "779900001", "vendeur")
    acheteurs = [
        inscrire(f"Acheteur{i}", "Test", f"cert.ach{i}@agriprix.sn", f"78990000{i}", "acheteur")
        for i in range(1, 7)
    ]
    c_admin = login("admin.demo@agriprix.sn", "AdminDemo#2026!")

    conn = get_db_connection()
    vendeur_id = conn.execute("SELECT id FROM utilisateurs WHERE email = 'cert.vendeur@agriprix.sn'").fetchone()["id"]
    # Publier une annonce directement PUBLIEE pour ce vendeur de test
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO produits (vendeur_id, nom, categorie, description, quantite, unite, prix,
                              region, departement, commune, lieu_disponibilite, image, telephone_contact, statut)
        VALUES (?, 'Oignon Test Certification', 'Légumes', 'Lot test', 500, 'Kilogramme', 450,
                'Thiès', 'Thiès', 'Thiès', 'Marché Thiès', 'default_product.svg', '779900001', 'PUBLIEE')
    """, (vendeur_id,))
    prod_id = cur.lastrowid
    conn.commit()
    conn.close()

    # ------------------------------------------------------------
    # Test 2 : Un utilisateur sans échange éligible ne peut pas publier un avis
    # (Acheteur 1 envoie un message encore NON_LU -> pas encore éligible)
    # ------------------------------------------------------------
    tok_a1 = get_csrf(acheteurs[0], f"/marketplace/produit/{prod_id}")
    acheteurs[0].post(f"/acheteur/contacter/{prod_id}", data={
        "csrf_token": tok_a1, "nom_acheteur": "Acheteur1 Test",
        "quantite_recherchee": "50", "unite_recherchee": "Kilogramme",
        "message": "Bonjour, intéressé par 50 kg."
    }, follow_redirects=True)

    conn = get_db_connection()
    c1_id = conn.execute("SELECT id FROM contacts WHERE produit_id = ? ORDER BY id DESC LIMIT 1", (prod_id,)).fetchone()["id"]
    conn.close()

    # Acheteur 1 tente d'évaluer alors que le vendeur n'a pas encore lu/répondu
    r_non_elig = acheteurs[0].get(f"/messages/{c1_id}/evaluer", follow_redirects=True)
    assert "pas encore éligible" in r_non_elig.get_data(as_text=True)

    # Acheteur 6 (qui n'a aucun échange) tente d'évaluer c1_id
    r_intrus = acheteurs[5].get(f"/messages/{c1_id}/evaluer", follow_redirects=True)
    assert "Seul l" in r_intrus.get_data(as_text=True) or "Accès refusé" in r_intrus.get_data(as_text=True)
    print("[Test 02] Utilisateur sans échange éligible bloqué : SUCCÈS")

    # ------------------------------------------------------------
    # Test 4 : Un vendeur ne peut pas s'évaluer lui-même
    # ------------------------------------------------------------
    r_self = c_vendeur.get(f"/messages/{c1_id}/evaluer", follow_redirects=True)
    assert "Accès refusé" in r_self.get_data(as_text=True)
    print("[Test 04] Un vendeur ne peut pas s'évaluer lui-même : SUCCÈS")

    # ------------------------------------------------------------
    # Test 1 : Un acheteur peut évaluer un vendeur après un échange éligible
    # ------------------------------------------------------------
    # Le vendeur ouvre & répond -> échange devient éligible
    c_vendeur.get(f"/messages/{c1_id}")
    tok_v = get_csrf(c_vendeur, f"/messages/{c1_id}")
    c_vendeur.post(f"/messages/{c1_id}/repondre", data={"csrf_token": tok_v, "contenu": "Disponible demain matin !"}, follow_redirects=True)

    # Les deux parties déclarent la transaction réalisée
    c_vendeur.post(f"/messages/{c1_id}/declarer-transaction", data={"csrf_token": tok_v}, follow_redirects=True)
    tok_a1 = get_csrf(acheteurs[0], f"/messages/{c1_id}")
    acheteurs[0].post(f"/messages/{c1_id}/declarer-transaction", data={"csrf_token": tok_a1}, follow_redirects=True)

    # Acheteur 1 publie son évaluation (5/5)
    tok_a1 = get_csrf(acheteurs[0], f"/messages/{c1_id}/evaluer")
    r_ev1 = acheteurs[0].post(f"/messages/{c1_id}/evaluer", data={
        "csrf_token": tok_a1, "note_globale": "5", "note_engagements": "5",
        "note_qualite": "5", "note_disponibilite": "5", "note_communication": "5",
        "commentaire": "Excellent producteur, oignons très propres et ponctuel !"
    }, follow_redirects=True)
    assert r_ev1.status_code == 200
    assert "évaluation a bien été publiée" in r_ev1.get_data(as_text=True)
    print("[Test 01] Acheteur évalue le vendeur après échange éligible : SUCCÈS")

    # ------------------------------------------------------------
    # Test 3 : Un acheteur ne peut pas évaluer plusieurs fois la même expérience
    # ------------------------------------------------------------
    r_dup = acheteurs[0].post(f"/messages/{c1_id}/evaluer", data={
        "csrf_token": tok_a1, "note_globale": "1", "note_engagements": "1",
        "note_qualite": "1", "note_disponibilite": "1", "note_communication": "1",
        "commentaire": "Doublon"
    }, follow_redirects=True)
    assert "déjà publié une évaluation" in r_dup.get_data(as_text=True)
    print("[Test 03] Blocage de la double évaluation d'une même expérience : SUCCÈS")

    # ------------------------------------------------------------
    # Tests 5, 6, 7 : Ajout de 4 autres acheteurs distincts (notes: 5, 4, 4, 4)
    # -> Total = 5 avis distincts, moyenne = (5+5+4+4+4)/5 = 4.40, 100% positifs, 0 signalement
    # -> Statut passe automatiquement à ELIGIBLE (JAMAIS CERTIFIE !)
    # ------------------------------------------------------------
    notes_suivantes = [5, 4, 4, 4]
    for idx, note in enumerate(notes_suivantes, start=1):
        ach = acheteurs[idx]
        tok_a = get_csrf(ach, f"/marketplace/produit/{prod_id}")
        ach.post(f"/acheteur/contacter/{prod_id}", data={
            "csrf_token": tok_a, "nom_acheteur": f"Acheteur{idx+1} Test",
            "message": f"Demande de test #{idx+1}"
        }, follow_redirects=True)
        conn = get_db_connection()
        cid = conn.execute("SELECT id FROM contacts WHERE produit_id = ? ORDER BY id DESC LIMIT 1", (prod_id,)).fetchone()["id"]
        conn.close()
        # Le vendeur ouvre la conversation -> passe à LU (éligible)
        c_vendeur.get(f"/messages/{cid}")
        tok_a = get_csrf(ach, f"/messages/{cid}/evaluer")
        r_ev = ach.post(f"/messages/{cid}/evaluer", data={
            "csrf_token": tok_a, "note_globale": str(note), "note_engagements": str(note),
            "note_qualite": str(note), "note_disponibilite": str(note), "note_communication": str(note),
            "commentaire": f"Bon échange #{idx+1}"
        }, follow_redirects=True)
        assert r_ev.status_code == 200

    rep = calculer_reputation_vendeur(vendeur_id)
    assert rep["nb_avis"] == 5
    assert rep["nb_acheteurs_distincts"] == 5
    assert rep["note_moyenne"] == 4.4, f"Attendu 4.4, reçu {rep['note_moyenne']}"
    assert rep["pct_positifs"] == 100.0
    assert rep["est_eligible"] is True
    print(f"[Test 05 & 06] Moyenne calculée ({rep['note_moyenne']}/5) et seuil d'éligibilité détecté : SUCCÈS")

    conn = get_db_connection()
    st_cert = conn.execute("SELECT statut_certification, verifie FROM utilisateurs WHERE id = ?", (vendeur_id,)).fetchone()
    conn.close()
    assert st_cert["statut_certification"] == "ELIGIBLE"
    assert st_cert["verifie"] == 0

    # Vérifier que le badge public n'apparaît PAS pour un vendeur simplement ELIGIBLE
    r_pub_elig = app.test_client().get(f"/producteur/{vendeur_id}")
    assert "Vendeur certifié AgriPrix" not in r_pub_elig.get_data(as_text=True)
    # Et le vendeur voit le message de félicitations sur /vendeur/reputation
    r_vrep = c_vendeur.get("/vendeur/reputation")
    assert "Félicitations" in r_vrep.get_data(as_text=True)
    print("[Test 07] Vendeur éligible passe à ELIGIBLE et n'est PAS certifié automatiquement : SUCCÈS")

    # ------------------------------------------------------------
    # Test 11 : Un vendeur ne peut pas modifier son statut de certification
    # ------------------------------------------------------------
    tok_v = get_csrf(c_vendeur, "/vendeur/reputation")
    r_hack = c_vendeur.post(f"/admin/certifications/{vendeur_id}/decision", data={
        "csrf_token": tok_v, "action": "certifier"
    }, follow_redirects=True)
    assert "Accès refusé" in r_hack.get_data(as_text=True)
    print("[Test 11] Vendeur bloqué s'il tente de modifier son statut de certification : SUCCÈS")

    # Le vendeur soumet légitimement son dossier -> passe à EN_EXAMEN
    r_dem = c_vendeur.post("/vendeur/reputation/demander-certification", data={
        "csrf_token": tok_v, "message_vendeur": "Merci d'examiner mon dossier."
    }, follow_redirects=True)
    assert "transmise à l" in r_dem.get_data(as_text=True)

    # ------------------------------------------------------------
    # Test 9 : L'administrateur peut refuser une demande avec motif
    # ------------------------------------------------------------
    tok_adm = get_csrf(c_admin, f"/admin/certifications/{vendeur_id}")
    # Refus sans motif -> bloqué
    r_no_motif = c_admin.post(f"/admin/certifications/{vendeur_id}/decision", data={
        "csrf_token": tok_adm, "action": "refuser", "motif": ""
    }, follow_redirects=True)
    assert "motif est obligatoire" in r_no_motif.get_data(as_text=True)

    # Refus avec motif -> REFUSE
    r_ref = c_admin.post(f"/admin/certifications/{vendeur_id}/decision", data={
        "csrf_token": tok_adm, "action": "refuser", "motif": "Pièces complémentaires attendues."
    }, follow_redirects=True)
    assert "REFUSE" in r_ref.get_data(as_text=True)
    print("[Test 09] Administrateur refuse une demande avec motif obligatoire : SUCCÈS")

    # ------------------------------------------------------------
    # Tests 8 & 12 : L'administrateur examine et certifie -> badge public visible !
    # ------------------------------------------------------------
    c_admin.post(f"/admin/certifications/{vendeur_id}/decision", data={
        "csrf_token": tok_adm, "action": "examiner", "motif": "Réexamen complet."
    }, follow_redirects=True)
    r_cert = c_admin.post(f"/admin/certifications/{vendeur_id}/decision", data={
        "csrf_token": tok_adm, "action": "certifier", "motif": "Excellente réputation confirmée."
    }, follow_redirects=True)
    assert "CERTIFIE" in r_cert.get_data(as_text=True)

    r_pub_cert = app.test_client().get(f"/producteur/{vendeur_id}")
    html_pub = r_pub_cert.get_data(as_text=True)
    assert "Vendeur certifié AgriPrix" in html_pub
    assert "examen administratif fondé sur sa réputation" in html_pub
    print("[Test 08 & 12] Administrateur certifie le vendeur -> badge public affiché : SUCCÈS")

    # ------------------------------------------------------------
    # Test 10 : L'administrateur suspend puis réactive la certification
    # ------------------------------------------------------------
    r_susp = c_admin.post(f"/admin/certifications/{vendeur_id}/decision", data={
        "csrf_token": tok_adm, "action": "suspendre", "motif": "Vérification temporaire."
    }, follow_redirects=True)
    assert "SUSPENDU" in r_susp.get_data(as_text=True)
    # Badge public disparu pendant la suspension
    assert "Vendeur certifié AgriPrix" not in app.test_client().get(f"/producteur/{vendeur_id}").get_data(as_text=True)

    r_reac = c_admin.post(f"/admin/certifications/{vendeur_id}/decision", data={
        "csrf_token": tok_adm, "action": "reactiver", "motif": "Situation clarifiée."
    }, follow_redirects=True)
    assert "CERTIFIE" in r_reac.get_data(as_text=True)
    assert "Vendeur certifié AgriPrix" in app.test_client().get(f"/producteur/{vendeur_id}").get_data(as_text=True)
    print("[Test 10] Suspension et réactivation de la certification : SUCCÈS")

    # ------------------------------------------------------------
    # Test 13 : Les avis restent visibles après déconnexion et reconnexion
    # ------------------------------------------------------------
    acheteurs[0].get("/deconnexion")
    c_relog = login("cert.ach1@agriprix.sn", "TestCert2026!")
    html_after = c_relog.get(f"/producteur/{vendeur_id}").get_data(as_text=True)
    assert "Excellent producteur, oignons très propres et ponctuel !" in html_after
    assert "4.40 / 5" in html_after
    print("[Test 13] Persistance des avis après déconnexion et reconnexion : SUCCÈS")

    # ------------------------------------------------------------
    # Test 14 : Isolation des rôles respectée + ML public intact
    # ------------------------------------------------------------
    assert acheteurs[1].get("/vendeur/reputation").status_code == 302
    assert acheteurs[1].get("/admin/certifications").status_code == 302
    assert c_vendeur.get("/admin/certifications").status_code == 302

    r_ml = app.test_client().post("/api/predict", data=json.dumps({
        "produit": "Oignon", "region": "Dakar", "marche": "Marché Sandaga",
        "periode_agricole": "Saison sèche", "annee": 2024, "mois": 3
    }), content_type="application/json")
    assert r_ml.status_code == 200 and json.loads(r_ml.get_data(as_text=True))["succes"] is True
    print("[Test 14] Isolation des rôles et préservation du module ML : SUCCÈS")

    # Nettoyage des comptes temporaires de test (données de démo intactes)
    conn = get_db_connection()
    for em in test_emails:
        conn.execute("DELETE FROM utilisateurs WHERE email = ?", (em,))
    conn.commit()
    conn.close()

    print("=" * 72)
    print("TOUS LES 14 SCÉNARIOS RÉPUTATION & CERTIFICATION ONT RÉUSSI !")
    print("=" * 72)


if __name__ == "__main__":
    executer_tests()
