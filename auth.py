"""
============================================================
AGRIPRIX - MODULE AUTHENTIFICATION & SÉCURITÉ (auth.py)
============================================================
Gestion des mots de passe, décorateurs de contrôle d'accès
et validation rigoureuse des rôles et formulaires.
"""

import re
import secrets
from functools import wraps
from flask import session, redirect, url_for, flash, request, abort
from werkzeug.security import generate_password_hash, check_password_hash
from db import get_db_connection

# Rôles publics autorisés à l'inscription (L'administrateur est STRICTEMENT EXCLU)
ROLES_INSCRIPTION_AUTORISES = {"vendeur", "acheteur"}


def generer_csrf_token() -> str:
    """Retourne le jeton CSRF de la session (en le créant si besoin)."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    return session["csrf_token"]


def verifier_csrf_token() -> bool:
    """Vérifie le jeton CSRF envoyé par formulaire ou en-tête X-CSRFToken."""
    session_token = session.get("csrf_token")
    if not session_token:
        return True
    submitted = request.form.get("csrf_token") or request.headers.get("X-CSRFToken") or ""
    return bool(submitted) and secrets.compare_digest(session_token, submitted)


def hacher_mot_de_passe(mot_de_passe: str) -> str:
    """Hache un mot de passe en utilisant scrypt sécurisé."""
    return generate_password_hash(mot_de_passe, method="scrypt")


def verifier_mot_de_passe(mot_de_passe: str, hash_stocke: str) -> bool:
    """Vérifie la correspondance d'un mot de passe avec son hash."""
    if not mot_de_passe or not hash_stocke:
        return False
    try:
        return check_password_hash(hash_stocke, mot_de_passe)
    except ValueError:
        return False


def valider_format_email(email: str) -> bool:
    """Valide la forme standard d'une adresse email."""
    if not email or len(email) > 254:
        return False
    regex = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    return re.match(regex, email.strip()) is not None


def valider_format_telephone(telephone: str) -> bool:
    """
    Valide un numéro de téléphone sénégalais ou international.
    Exemples acceptés : +221771234567, 771234567, 78..., 76..., 70..., 75..., 33...
    """
    if not telephone:
        return False
    chiffres = re.sub(r"[\s\-\.]", "", telephone)
    # Accepte indicatif +221 ou 00221 suivi de 9 chiffres, ou 9 chiffres directs
    regex = r"^(\+221|00221)?[37][0-9]{8}$"
    return re.match(regex, chiffres) is not None


def get_current_user():
    """
    Récupère l'utilisateur connecté depuis la base de données.
    Vérifie qu'il n'est pas suspendu. Déconnecte automatiquement si suspendu.
    """
    user_id = session.get("user_id")
    if not user_id:
        return None

    conn = get_db_connection()
    user = conn.execute(
        """SELECT id, nom, prenom, email, telephone, role, region, departement, commune,
                  nom_commercial, presentation, verifie, afficher_telephone,
                  statut_certification, date_certification, motif_certification,
                  statut, date_creation
           FROM utilisateurs WHERE id = ?""",
        (user_id,)
    ).fetchone()
    conn.close()

    if not user:
        session.clear()
        return None

    if user["statut"] == "suspendu":
        session.clear()
        return None

    return dict(user)


def login_required(view_func):
    """Décorateur exigeant une session connectée."""
    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        user = get_current_user()
        if not user:
            flash("Veuillez vous connecter pour accéder à cette page.", "warning")
            return redirect(url_for("connexion", next=request.path))
        return view_func(*args, **kwargs)
    return wrapped_view


def role_required(*allowed_roles):
    """
    Décorateur vérifiant que le rôle en session correspond aux rôles autorisés.
    Empêche les acheteurs d'accéder au vendeur, les vendeurs d'accéder à l'admin, etc.
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(*args, **kwargs):
            user = get_current_user()
            if not user:
                flash("Veuillez vous connecter pour accéder à cette page.", "warning")
                return redirect(url_for("connexion", next=request.path))

            user_role = user.get("role")
            if user_role not in allowed_roles:
                flash(
                    f"Accès refusé. Cette section est réservée aux profils : {', '.join(allowed_roles)}.",
                    "danger"
                )
                # Redirection vers l'espace légitime de l'utilisateur
                if user_role == "vendeur":
                    return redirect(url_for("vendeur_dashboard"))
                elif user_role == "acheteur":
                    return redirect(url_for("acheteur_dashboard"))
                elif user_role == "admin":
                    return redirect(url_for("admin_dashboard"))
                return redirect(url_for("index"))

            return view_func(*args, **kwargs)
        return wrapped_view
    return decorator
