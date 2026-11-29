/**
 * ============================================================
 * AGRIPRIX - LOGIQUE CLIENT (JAVASCRIPT)
 * Gestion interactive du formulaire et de la prédiction des prix
 * ============================================================
 */

document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("prediction-form");
    const submitBtn = document.getElementById("submit-btn");
    if (!form || !submitBtn) {
        return;
    }
    const regionSelect = document.getElementById("region");
    const marcheSelect = document.getElementById("marche");
    const produitSelect = document.getElementById("produit");
    const periodeSelect = document.getElementById("periode_agricole");
    const moisSelect = document.getElementById("mois");
    const anneeSelect = document.getElementById("annee");
    const btnText = submitBtn.querySelector(".btn-text");
    const btnIcon = submitBtn.querySelector(".btn-icon");
    const btnSpinner = submitBtn.querySelector(".btn-spinner");

    const errorBanner = document.getElementById("error-banner");
    const errorMessage = document.getElementById("error-message");
    const resultsContainer = document.getElementById("results-container");

    const valPrixGros = document.getElementById("val-prix-gros");
    const valPrixDetail = document.getElementById("val-prix-detail");

    const pillProduit = document.getElementById("res-pill-produit");
    const pillRegion = document.getElementById("res-pill-region");
    const pillMarche = document.getElementById("res-pill-marche");
    const pillDate = document.getElementById("res-pill-date");

    const config = window.AGRIPRIX_CONFIG || { marchesParRegion: {} };
    const marchesParRegion = config.marchesParRegion || {};

    /**
     * Met à jour dynamiquement la liste des marchés selon la région choisie
     */
    function actualiserMarches(regionSelectionnee, marchePreselectionne = "") {
        marcheSelect.innerHTML = "";

        if (!regionSelectionnee || !marchesParRegion[regionSelectionnee]) {
            const defOption = document.createElement("option");
            defOption.value = "";
            defOption.textContent = "Sélectionnez d'abord une région...";
            defOption.disabled = true;
            defOption.selected = true;
            marcheSelect.appendChild(defOption);
            marcheSelect.disabled = true;
            return;
        }

        const marches = marchesParRegion[regionSelectionnee];
        marcheSelect.disabled = false;

        const placeholder = document.createElement("option");
        placeholder.value = "";
        placeholder.textContent = "Sélectionnez un marché...";
        placeholder.disabled = true;
        if (!marchePreselectionne) placeholder.selected = true;
        marcheSelect.appendChild(placeholder);

        marches.forEach((m) => {
            const opt = document.createElement("option");
            opt.value = m;
            opt.textContent = m;
            if (marchePreselectionne && m === marchePreselectionne) {
                opt.selected = true;
            }
            marcheSelect.appendChild(opt);
        });

        // Si un seul marché existe pour cette région, le sélectionner par défaut
        if (marches.length === 1 && !marchePreselectionne) {
            marcheSelect.value = marches[0];
        }
    }

    // Écouteur de changement de région
    regionSelect.addEventListener("change", (e) => {
        actualiserMarches(e.target.value);
    });

    // Initialisation au chargement si une région est déjà pré-sélectionnée
    if (config.selectionActuelle && config.selectionActuelle.region) {
        actualiserMarches(
            config.selectionActuelle.region,
            config.selectionActuelle.marche
        );
    } else if (regionSelect.value) {
        actualiserMarches(regionSelect.value, marcheSelect.value);
    } else {
        marcheSelect.disabled = true;
    }

    /**
     * Affiche ou masque les erreurs
     */
    function afficherErreur(msg) {
        errorMessage.textContent = msg;
        errorBanner.classList.remove("hidden");
        errorBanner.scrollIntoView({ behavior: "smooth", block: "center" });
    }

    function masquerErreur() {
        errorBanner.classList.add("hidden");
        errorMessage.textContent = "";
    }

    /**
     * Gestion de l'état de chargement du bouton
     */
    function setBoutonChargement(actif) {
        if (actif) {
            submitBtn.disabled = true;
            btnText.textContent = "Calcul en cours...";
            btnIcon.classList.add("hidden");
            btnSpinner.classList.remove("hidden");
        } else {
            submitBtn.disabled = false;
            btnText.textContent = "Calculer les prix";
            btnIcon.classList.remove("hidden");
            btnSpinner.classList.add("hidden");
        }
    }

    /**
     * Soumission asynchrone du formulaire
     */
    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        masquerErreur();

        // Récupération des valeurs
        const payload = {
            produit: produitSelect.value,
            region: regionSelect.value,
            marche: marcheSelect.value,
            periode_agricole: periodeSelect.value,
            mois: parseInt(moisSelect.value, 10),
            annee: parseInt(anneeSelect.value, 10),
        };

        // Validation client
        if (!payload.produit || !payload.region || !payload.marche || !payload.periode_agricole) {
            afficherErreur("Veuillez sélectionner l'ensemble des informations requises.");
            return;
        }

        setBoutonChargement(true);

        try {
            const response = await fetch("/api/predict", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                body: JSON.stringify(payload),
            });

            const data = await response.json();

            if (!response.ok || !data.succes) {
                throw new Error(data.erreur || "Erreur lors du calcul de la prédiction.");
            }

            const res = data.resultats;

            // Mise à jour de l'affichage des prix
            valPrixGros.textContent = res.prix_gros_format;
            valPrixDetail.textContent = res.prix_detail_format;

            // Mise à jour des badges résumés
            pillProduit.textContent = res.parametres.produit;
            pillRegion.textContent = res.parametres.region;
            pillMarche.textContent = res.parametres.marche;
            pillDate.textContent = `${res.mois_nom} ${res.parametres.annee}`;

            // Révéler le bloc de résultats
            resultsContainer.classList.remove("hidden");

            // Défilement doux vers les résultats
            resultsContainer.scrollIntoView({ behavior: "smooth", block: "nearest" });

        } catch (err) {
            afficherErreur(err.message || "Une erreur inattendue est survenue.");
        } finally {
            setBoutonChargement(false);
        }
    });
});
