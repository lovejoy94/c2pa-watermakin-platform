// =============================================================
// script.js — Logique principale MediaTrust
// Gère : menu hamburger, import fichier, analyse, protection
// Option A : redirection vers /result après analyse
// =============================================================


// =============================================================
// MENU HAMBURGER
// =============================================================

const hamburger = document.getElementById("hamburger");
const navMenu   = document.getElementById("nav-menu");

if (hamburger && navMenu) {
    hamburger.addEventListener("click", () => {
        navMenu.classList.toggle("active");

        // Mise à jour de aria-expanded pour l'accessibilité
        const isOpen = navMenu.classList.contains("active");
        hamburger.setAttribute("aria-expanded", isOpen);
    });
}


// =============================================================
// RÉFÉRENCES DOM
// =============================================================

const importBtn  = document.getElementById("importBtn");
const fileInput  = document.getElementById("fileInput");
const fileInfo   = document.getElementById("fileInfo");
const analyzeBtn = document.getElementById("analyzeBtn");
const loader     = document.getElementById("loader");

// Cache en mémoire du dernier résultat d'analyse
window.lastAnalysisResult = null;


// =============================================================
// HELPERS UI
// =============================================================

/**
 * Affiche ou masque le loader.
 * @param {boolean} visible
 */
function setLoader(visible) {
    if (loader) loader.style.display = visible ? "block" : "none";
}


// =============================================================
// IMPORT FICHIER
// =============================================================

if (importBtn && fileInput) {

    // Ouvre le sélecteur de fichier au clic sur le bouton
    importBtn.addEventListener("click", () => {
        fileInput.click();
    });

    fileInput.addEventListener("change", () => {
        const file = fileInput.files[0];

        if (file) {
            // Affiche les infos du fichier sélectionné
            fileInfo.innerHTML = `
                <p><strong>Fichier :</strong> ${file.name}</p>
                <p><strong>Taille :</strong> ${(file.size / 1024).toFixed(2)} KB</p>
            `;

            // Affiche le bouton Analyser
            analyzeBtn.style.display = "inline-block";
            importBtn.style.display = "none"; 

            // Nettoyage du cache précédent à chaque nouveau fichier
            window.lastAnalysisResult = null;
            localStorage.removeItem("lastAnalysisResult");
        }
    });
}


// =============================================================
// ANALYSE
// =============================================================

if (analyzeBtn) {

    analyzeBtn.addEventListener("click", async () => {

        const file = fileInput.files[0];

        if (!file) {
            alert("Veuillez choisir un fichier d'abord.");
            return;
        }

        // Désactivation du bouton et masquage du bouton importer
        analyzeBtn.disabled = true;
        importBtn.style.display = "none";
       
        setLoader(true);

        const formData = new FormData();
        formData.append("media", file);

        try {
            const response = await fetch("/analyze", {
                method: "POST",
                body: formData
            });

            const data = await response.json();

            if (!response.ok || !data.success) {
                alert("Erreur analyse : " + (data.detail || data.error || "Erreur inconnue"));
                return;
            }

            console.log("Résultat analyse :", data);

            // Sauvegarde du résultat en mémoire et dans localStorage
            window.lastAnalysisResult = data;
            localStorage.setItem("lastAnalysisResult", JSON.stringify(data));

            // Redirection vers la page résultat
            // Le bouton importer reste caché — on quitte la page
            window.location.href = "/result";

        } catch (error) {
            console.error("Erreur fetch /analyze :", error);
            alert("Erreur de connexion avec le serveur FastAPI.");

            // Réafficher les boutons uniquement en cas d'erreur
            setLoader(false);
            analyzeBtn.disabled = false;
            importBtn.style.display = "inline-block";
        }
    });
}