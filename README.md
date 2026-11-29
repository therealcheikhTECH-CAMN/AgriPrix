# AgriPrix — Plateforme Agricole & Prédiction des Prix au Sénégal

**AgriPrix** est une plateforme web dédiée aux acteurs agricoles du Sénégal (producteurs, commerçants, grossistes et acheteurs). Elle réunit en un seul outil :

1. **Un moteur public d'estimation des prix agricoles par Machine Learning** (prix de gros et prix de détail en FCFA/kg), **accessible gratuitement sans inscription ni connexion**.
2. **Une marketplace de petites annonces agricoles avec mise en relation directe** (sans paiement en ligne ni commission), complétée par une messagerie privée, un système de réputation et une certification administrative des vendeurs.

---

## 1. Problématique agricole ciblée au Sénégal

Sur les marchés agricoles sénégalais (zone des Niayes, vallée du fleuve Sénégal, bassin arachidier, Casamance), les producteurs et acheteurs font face à deux difficultés majeures :
- **Asymétrie d'information sur les prix** : les cours varient fortement selon la région, le marché, la saison (*hivernage* vs *saison sèche*) et le mois de l'année.
- **Accès direct au marché** : les paysans peinent à rendre leurs récoltes visibles à l'échelle nationale sans passer par des intermédiaires coûteux.

**AgriPrix** répond à ces deux enjeux en donnant des repères de prix indicatifs (gros et détail) et en permettant une prise de contact directe, transparente et sécurisée entre producteurs et acheteurs.

---

## 2. Fonctionnalités principales

### Module d'estimation des prix par IA (100 % public)
- Accessible librement sur `/estimation` (et via l'API `/api/predict`) **sans création de compte**.
- Repose sur deux modèles `RandomForestRegressor` pré-entraînés (`modele_prix_gros.joblib` et `modele_prix_detail.joblib`).
- Utilise exactement les **6 variables d'entraînement** : `produit`, `region`, `marche`, `periode_agricole`, `annee`, `mois`.
- Filtrage dynamique des marchés correspondant à la région sélectionnée (14 régions, 16 produits agricoles).
- Bouton *« Comparer avec l'estimation IA »* intégré aux fiches produits de la marketplace.
- Avertissement transparent rappelant que les estimations reposent sur des données d'entraînement principalement simulées et ne constituent pas des cotations officielles.

### Marketplace de petites annonces agricoles (sans paiement en ligne)
- **Consultation publique** : recherche texte, filtres combinables côté serveur (catégorie, région, département, commune, fourchette de prix), tri (date / prix croissant & décroissant) et pagination.
- **Cycle de vie complet des annonces** : `EN_ATTENTE`, `PUBLIEE`, `REFUSEE` (avec motif communiqué au vendeur), `SUSPENDUE`, `VENDUE`, `EXPIREE`. Seules les annonces `PUBLIEE` sont visibles publiquement.
- **Mise en relation directe** : formulaire *« Contacter le vendeur »* (quantité recherchée, unité, message, téléphone facultatif), messagerie privée sécurisée (`NON_LU`, `LU`, `REPONDU`, `ARCHIVE`), lien WhatsApp encodé **uniquement** si le vendeur autorise la visibilité de son numéro.
- **Aucun paiement en ligne ni panier** : les parties organisent elles-mêmes la livraison et le règlement ; envoyer un message ne diminue jamais automatiquement le stock.

### Système de réputation et certification administrative
- **Évaluations fiables** : réservées aux acheteurs authentifiés ayant eu un échange éligible (1 seul avis par échange, auto-évaluation impossible).
- **5 critères sur 5 étoiles** : respect des engagements, qualité des produits, disponibilité, communication, satisfaction générale + commentaire.
- **Distinction claire** : chaque avis indique s'il porte sur un *échange vérifié* ou sur une *transaction déclarée réalisée par les deux parties*.
- **Seuils d'éligibilité à l'examen** : au moins 5 avis d'acheteurs distincts, note moyenne ≥ 4/5, ≥ 80 % d'avis positifs (4-5 ★), aucun signalement grave ouvert.
- **Décision humaine obligatoire** : l'atteinte des seuils passe le vendeur au statut `ELIGIBLE` (jamais `CERTIFIE` automatiquement). Seul l'administrateur peut attribuer, refuser (motif obligatoire), suspendre (motif obligatoire) ou réactiver le badge public **« Vendeur certifié AgriPrix »**.

### Espaces par rôle & sécurité
- **Paysan / Vendeur** : tableau de bord complet, publication/édition/pause/vente/suppression de ses propres annonces, gestion de son profil public et confidentialité, messagerie reçue, rubrique *Ma réputation*.
- **Acheteur** : tableau de bord, favoris (sans doublon), conversations, dernières consultations, évaluations.
- **Administrateur** : validation/refus d'annonces avec motif, modération des signalements, gestion/suspension des utilisateurs, examen et certification des vendeurs, journal d'audit complet (`journal_admin` et `historique_certification`).
- **Sécurité** : hachage `scrypt` (Werkzeug), contrôle strict des rôles côté serveur (`@login_required`, `@role_required`), protection CSRF par session, requêtes SQL paramétrées, validation des images téléversées, impossibilité de créer un compte `admin` par inscription publique.

---

## 3. Architecture et structure du projet

```text
AgriPrix/
├── app.py                              # Application Flask (routes publiques, auth, marketplace, messagerie, admin, API ML)
├── db.py                               # Connexion SQLite, schéma relationnel et migrations non destructives
├── auth.py                             # Hachage scrypt, contrôle d'accès par rôle, validateurs et protection CSRF
├── reputation.py                       # Calcul de la réputation vendeur et règles d'éligibilité à la certification
├── creer_admin.py                      # Création/réinitialisation contrôlée d'un administrateur en CLI
├── creer_donnees_demo.py               # Script idempotent d'initialisation des comptes et données de démonstration
├── entrainement_agriprix.py            # Script d'entraînement des modèles RandomForest (référence ML)
├── prediction_agriprix.py              # Script CLI de prédiction (référence ML)
├── agriprix_dataset_enrichi_CDH.csv    # Jeu de données de référence (produits, régions, marchés, périodes)
├── agriprix.db                         # Base SQLite de démonstration locale (aucune donnée personnelle réelle)
├── modeles_agriprix/
│   ├── modele_prix_detail.joblib       # Modèle RandomForest prix de détail (~125 Mo — Git LFS)
│   ├── modele_prix_gros.joblib         # Modèle RandomForest prix de gros (~124 Mo — Git LFS)
│   ├── evaluation_prix_detail.csv
│   ├── evaluation_prix_gros.csv
│   └── rapport_entrainement.json
├── templates/                          # Templates Jinja2 (accueil, estimation, marketplace, espaces rôles, messagerie)
├── static/
│   ├── css/                            # style.css, ui.css, polish.css
│   ├── js/                             # app.js (prédiction), ui.js (interactions)
│   ├── img/                            # Photographies agricoles (accueil et produits)
│   └── uploads/produits/               # Images téléversées + default_product.svg
├── test_verification.py                # Validation des deux modèles Machine Learning
├── test_scenarios.py                   # Validation des 15 scénarios plateforme initiale
├── test_marketplace_v2.py              # Validation des 20 scénarios marketplace petites annonces
├── test_reputation_certification.py    # Validation des 14 scénarios réputation & certification
├── requirements.txt
├── .gitignore
├── .gitattributes
└── README.md
```

---

## 4. Technologies utilisées

- **Backend** : Python 3, Flask 3.1, Werkzeug (sécurité & hachage `scrypt`), SQLite 3
- **Machine Learning** : scikit-learn (`RandomForestRegressor`), pandas, numpy, joblib
- **Frontend** : HTML5 / Jinja2, CSS3 responsive (charte vert agricole, blanc, beige clair), JavaScript vanilla

---

## 5. Installation et lancement en local

### Prérequis
- Python 3.10+ recommandé
- Git (et Git LFS si les modèles `.joblib` sont suivis via LFS)

### Étapes d'installation

```bash
# 1. Cloner le dépôt
git clone <URL_DU_DEPOT_PRIVE>
cd AgriPrix

# 2. (Si Git LFS est utilisé) Récupérer les modèles Joblib
git lfs pull

# 3. Créer et activer un environnement virtuel
python -m venv .venv
# Windows (PowerShell) :
.venv\Scripts\Activate.ps1
# Linux / macOS :
source .venv/bin/activate

# 4. Installer les dépendances
pip install -r requirements.txt

# 5. (Optionnel) Si les fichiers .joblib ne sont pas présents localement, les générer :
# python entrainement_agriprix.py

# 6. Initialiser la base de démonstration (non destructif et idempotent)
python creer_donnees_demo.py

# 7. Lancer l'application
python app.py
```

Ouvrez ensuite **[http://127.0.0.1:5000](http://127.0.0.1:5000)** dans votre navigateur.

---

## 6. Comptes de démonstration (tests locaux uniquement)

> **Important :** ces comptes sont exclusivement destinés aux tests et à la revue locale. Ne jamais les utiliser tels quels en production.

| Profil | Nom | Email | Mot de passe (local) | Rôle |
| :--- | :--- | :--- | :--- | :---: |
| **Administrateur** | Administrateur AgriPrix | `admin.demo@agriprix.sn` | `AdminDemo#2026!` | `admin` |
| **Vendeur 1** | Mamadou Diallo | `vendeur1.demo@agriprix.sn` | `Vendeur1#2026!` | `vendeur` |
| **Vendeur 2** | Awa Ndiaye | `vendeur2.demo@agriprix.sn` | `Vendeur2#2026!` | `vendeur` |
| **Acheteur 1** | Fatou Diop | `acheteur1.demo@agriprix.sn` | `Acheteur1#2026!` | `acheteur` |
| **Acheteur 2** | Ibrahima Fall | `acheteur2.demo@agriprix.sn` | `Acheteur2#2026!` | `acheteur` |

---

## 7. Exécution des tests automatisés

```bash
python test_verification.py
python test_marketplace_v2.py
python test_reputation_certification.py
```

---

## 8. Limites connues du prototype

- **Données ML principalement simulées** : les estimations de prix constituent des repères indicatifs pédagogiques et non des cotations officielles.
- **Notifications e-mail / SMS** : les alertes et la récupération de mot de passe fonctionnent via l'interface interne (aucun serveur SMTP ou passerelle SMS n'est encore connecté).
- **Expiration automatique des annonces (`EXPIREE`)** : le statut est géré en base et dans l'interface, mais aucune tâche planifiée quotidienne n'est encore configurée pour basculer automatiquement les annonces expirées.
- **Déploiement production** : en production, remplacer la clé secrète par défaut via la variable d'environnement `AGRIPRIX_SECRET_KEY`, utiliser un serveur WSGI (Gunicorn / Waitress) derrière HTTPS et prévoir un stockage persistant pour les médias téléversés.
