"""
============================================================
AGRIPRIX - SCRIPT CONTRÔLÉ DE CRÉATION D'ADMINISTRATEUR
============================================================
Ce script s'exécute uniquement côté serveur et permet de créer
ou réinitialiser un compte administrateur en toute sécurité.
Usage :
    python creer_admin.py [email] [mot_de_passe]
"""

import sys
from db import get_db_connection, init_db
from auth import hacher_mot_de_passe, valider_format_email

def creer_ou_mettre_a_jour_admin(email, mot_de_passe, nom="Super", prenom="Admin"):
    init_db()
    if not valider_format_email(email):
        print(f"Erreur : Email invalide '{email}'")
        return False
    if len(mot_de_passe) < 8:
        print("Erreur : Le mot de passe doit comporter au moins 8 caractères.")
        return False

    mdp_hash = hacher_mot_de_passe(mot_de_passe)
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM utilisateurs WHERE email = ?", (email,))
    existant = cursor.fetchone()

    if existant:
        cursor.execute("""
            UPDATE utilisateurs
            SET mot_de_passe_hash = ?, role = 'admin', statut = 'actif', nom = ?, prenom = ?
            WHERE id = ?
        """, (mdp_hash, nom, prenom, existant["id"]))
        print(f"Succès : Le compte {email} a été mis à jour avec le rôle 'admin'.")
    else:
        cursor.execute("""
            INSERT INTO utilisateurs (nom, prenom, email, telephone, mot_de_passe_hash, role, region, departement, commune, statut)
            VALUES (?, ?, ?, ?, ?, 'admin', 'Dakar', 'Dakar', 'Plateau', 'actif')
        """, (nom, prenom, email, "+221770000000", mdp_hash))
        print(f"Succès : Nouvel administrateur créé : {email}")

    conn.commit()
    conn.close()
    return True

if __name__ == "__main__":
    if len(sys.argv) >= 3:
        email_arg = sys.argv[1]
        mdp_arg = sys.argv[2]
        creer_ou_mettre_a_jour_admin(email_arg, mdp_arg)
    else:
        print("Initialisation avec les identifiants par défaut...")
        creer_ou_mettre_a_jour_admin("admin@agriprix.sn", "AdminAgriPrix2026!", "Direction", "Administrateur")
