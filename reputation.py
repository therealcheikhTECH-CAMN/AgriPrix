"""
============================================================
AGRIPRIX - MODULE RÉPUTATION & CERTIFICATION (reputation.py)
============================================================
Calcul côté serveur de la réputation des vendeurs, contrôle
d'éligibilité des avis et synchronisation du statut ELIGIBLE.
La certification définitive (CERTIFIE) reste strictement
une décision manuelle de l'administrateur.
"""

from db import get_db_connection

# Seuils initiaux d'éligibilité à l'examen de certification
SEUIL_AVIS_DISTINCTS = 5
SEUIL_NOTE_MOYENNE = 4.0
SEUIL_POURCENTAGE_POSITIFS = 80.0
MAX_SIGNALEMENTS_OUVERTS = 0


def calculer_reputation_vendeur(vendeur_id: int, conn=None) -> dict:
    """Calcule les statistiques complètes de réputation et d'éligibilité d'un vendeur."""
    fermer = False
    if conn is None:
        conn = get_db_connection()
        fermer = True

    avis = conn.execute("""
        SELECT id, acheteur_id, note_globale, note_engagements, note_qualite,
               note_disponibilite, note_communication, date_publication
        FROM evaluations_vendeurs
        WHERE vendeur_id = ?
        ORDER BY date_publication DESC
    """, (vendeur_id,)).fetchall()

    nb_signalements_ouverts = conn.execute("""
        SELECT COUNT(*)
        FROM signalements s
        JOIN produits p ON s.produit_id = p.id
        WHERE p.vendeur_id = ? AND s.statut = 'OUVERT'
    """, (vendeur_id,)).fetchone()[0]

    nb_avis = len(avis)
    repartition = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}

    if nb_avis > 0:
        acheteurs_distincts = {a["acheteur_id"] for a in avis}
        nb_acheteurs_distincts = len(acheteurs_distincts)

        somme_globale = sum(a["note_globale"] for a in avis)
        note_moyenne = round(somme_globale / nb_avis, 2)

        nb_positifs = sum(1 for a in avis if a["note_globale"] >= 4)
        nb_neutres = sum(1 for a in avis if a["note_globale"] == 3)
        nb_negatifs = sum(1 for a in avis if a["note_globale"] <= 2)
        pct_positifs = round((nb_positifs / nb_avis) * 100.0, 1)

        for a in avis:
            repartition[a["note_globale"]] = repartition.get(a["note_globale"], 0) + 1

        moyennes_criteres = {
            "engagements": round(sum(a["note_engagements"] for a in avis) / nb_avis, 2),
            "qualite": round(sum(a["note_qualite"] for a in avis) / nb_avis, 2),
            "disponibilite": round(sum(a["note_disponibilite"] for a in avis) / nb_avis, 2),
            "communication": round(sum(a["note_communication"] for a in avis) / nb_avis, 2),
        }

        # Évolution mensuelle des évaluations (6 derniers mois avec activité)
        evo_rows = conn.execute("""
            SELECT strftime('%Y-%m', date_publication) as mois,
                   COUNT(*) as nb,
                   ROUND(AVG(note_globale), 2) as moyenne
            FROM evaluations_vendeurs
            WHERE vendeur_id = ?
            GROUP BY strftime('%Y-%m', date_publication)
            ORDER BY mois DESC
            LIMIT 6
        """, (vendeur_id,)).fetchall()
        evolution = [dict(r) for r in reversed(evo_rows)]
    else:
        nb_acheteurs_distincts = 0
        note_moyenne = 0.0
        nb_positifs = 0
        nb_neutres = 0
        nb_negatifs = 0
        pct_positifs = 0.0
        moyennes_criteres = {
            "engagements": 0.0,
            "qualite": 0.0,
            "disponibilite": 0.0,
            "communication": 0.0,
        }
        evolution = []

    critere_avis = nb_acheteurs_distincts >= SEUIL_AVIS_DISTINCTS
    critere_note = nb_avis > 0 and note_moyenne >= SEUIL_NOTE_MOYENNE
    critere_positifs = nb_avis > 0 and pct_positifs >= SEUIL_POURCENTAGE_POSITIFS
    critere_signalements = nb_signalements_ouverts <= MAX_SIGNALEMENTS_OUVERTS

    est_eligible = critere_avis and critere_note and critere_positifs and critere_signalements

    criteres_eligibilite = [
        {
            "label": f"Au moins {SEUIL_AVIS_DISTINCTS} avis provenant d'acheteurs distincts",
            "atteint": critere_avis,
            "actuel": f"{nb_acheteurs_distincts} / {SEUIL_AVIS_DISTINCTS}",
        },
        {
            "label": f"Note moyenne supérieure ou égale à {SEUIL_NOTE_MOYENNE:.0f}/5",
            "atteint": critere_note,
            "actuel": f"{note_moyenne:.2f} / 5" if nb_avis > 0 else "Aucun avis",
        },
        {
            "label": f"Au moins {SEUIL_POURCENTAGE_POSITIFS:.0f} % d'avis positifs (4 et 5 étoiles)",
            "atteint": critere_positifs,
            "actuel": f"{pct_positifs:.1f} %" if nb_avis > 0 else "0 %",
        },
        {
            "label": "Aucun signalement grave non résolu",
            "atteint": critere_signalements,
            "actuel": f"{nb_signalements_ouverts} ouvert(s)",
        },
    ]

    if fermer:
        conn.close()

    return {
        "nb_avis": nb_avis,
        "nb_acheteurs_distincts": nb_acheteurs_distincts,
        "note_moyenne": note_moyenne,
        "nb_positifs": nb_positifs,
        "pct_positifs": pct_positifs,
        "nb_neutres": nb_neutres,
        "nb_negatifs": nb_negatifs,
        "repartition_etoiles": repartition,
        "moyennes_criteres": moyennes_criteres,
        "nb_signalements_ouverts": nb_signalements_ouverts,
        "evolution": evolution,
        "criteres_eligibilite": criteres_eligibilite,
        "est_eligible": est_eligible,
    }


def synchroniser_eligibilite(vendeur_id: int, conn=None) -> tuple:
    """
    Met à jour uniquement la transition NON_CERTIFIE <-> ELIGIBLE selon les critères.
    Ne bascule JAMAIS automatiquement en CERTIFIE.
    Retourne (statut_certification_actuel, stats_reputation).
    """
    fermer = False
    if conn is None:
        conn = get_db_connection()
        fermer = True

    row = conn.execute(
        "SELECT role, statut_certification FROM utilisateurs WHERE id = ?",
        (vendeur_id,)
    ).fetchone()

    stats = calculer_reputation_vendeur(vendeur_id, conn=conn)
    if not row or row["role"] != "vendeur":
        if fermer:
            conn.close()
        return ("NON_CERTIFIE", stats)

    statut_actuel = row["statut_certification"] or "NON_CERTIFIE"
    nouveau_statut = statut_actuel

    if statut_actuel == "NON_CERTIFIE" and stats["est_eligible"]:
        nouveau_statut = "ELIGIBLE"
    elif statut_actuel == "ELIGIBLE" and not stats["est_eligible"]:
        nouveau_statut = "NON_CERTIFIE"

    if nouveau_statut != statut_actuel:
        conn.execute(
            "UPDATE utilisateurs SET statut_certification = ? WHERE id = ?",
            (nouveau_statut, vendeur_id)
        )
        conn.commit()

    if fermer:
        conn.close()

    return (nouveau_statut, stats)


def contact_est_eligible_evaluation(contact, acheteur_id: int, conn=None) -> tuple:
    """
    Vérifie côté serveur si un échange est éligible à une évaluation par cet acheteur.
    Retourne (est_eligible: bool, raison_blocage: str).
    """
    if not contact:
        return (False, "Échange introuvable.")
    if contact["acheteur_id"] != acheteur_id:
        return (False, "Seul l'acheteur ayant participé à cet échange peut l'évaluer.")
    if contact["vendeur_id"] == acheteur_id:
        return (False, "Un vendeur ne peut pas évaluer son propre profil.")

    fermer = False
    if conn is None:
        conn = get_db_connection()
        fermer = True

    deja_evalue = conn.execute(
        "SELECT id FROM evaluations_vendeurs WHERE contact_id = ?",
        (contact["id"],)
    ).fetchone()
    if deja_evalue:
        if fermer:
            conn.close()
        return (False, "Vous avez déjà publié une évaluation pour cet échange.")

    # Vérifier qu'un échange réel a eu lieu (lu/répondu par le vendeur ou transaction déclarée)
    a_reponse_vendeur = conn.execute(
        "SELECT 1 FROM messages WHERE contact_id = ? AND expediteur_id = ? LIMIT 1",
        (contact["id"], contact["vendeur_id"])
    ).fetchone() is not None

    statut_ok = contact["statut"] in ("LU", "REPONDU", "ARCHIVE")
    tx_declaree = bool(contact["transaction_declaree_acheteur"]) or bool(contact["transaction_declaree_vendeur"])

    if fermer:
        conn.close()

    if not (a_reponse_vendeur or statut_ok or tx_declaree):
        return (
            False,
            "Cet échange n'est pas encore éligible : attendez que le vendeur consulte ou réponde à votre demande, ou déclarez la transaction réalisée."
        )

    return (True, "")


def type_experience_pour_contact(contact) -> str:
    """
    Distingue clairement une transaction déclarée réalisée par les deux parties
    d'un simple échange acheteur/vendeur.
    """
    if contact["transaction_declaree_acheteur"] and contact["transaction_declaree_vendeur"]:
        return "TRANSACTION_DECLAREE"
    return "ECHANGE"
