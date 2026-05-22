"use strict";

// =============================================================
// history.js — Historique des analyses MediaTrust
// Charge et affiche les analyses depuis /api/history
// =============================================================


// =============================================================
// MENU HAMBURGER
// =============================================================

const hamburger = document.getElementById("hamburger");
const navMenu   = document.getElementById("nav-menu");

if (hamburger && navMenu) {
    hamburger.addEventListener("click", () => {
        navMenu.classList.toggle("active");

        // FIX #1 : mise à jour de aria-expanded pour l'accessibilité
        const isOpen = navMenu.classList.contains("active");
        hamburger.setAttribute("aria-expanded", isOpen);
    });
}


// =============================================================
// RÉFÉRENCES DOM
// =============================================================

const historyList   = document.getElementById("historyList");
const historyLoader = document.getElementById("historyLoader");


// =============================================================
// CHARGEMENT HISTORIQUE
// =============================================================

async function loadHistory() {

    try {
        const response = await fetch("/api/history");

        if (!response.ok) {
            throw new Error("Erreur serveur");
        }

        const data = await response.json();

        // Masque le loader
        if (historyLoader) historyLoader.style.display = "none";

        historyList.innerHTML = "";

        // -----------------------------------------------------
        // AUCUNE ANALYSE
        // -----------------------------------------------------

        if (!data.analyses || data.analyses.length === 0) {
            historyList.innerHTML = `
                <div class="empty-history">
                    <h2>Aucune analyse trouvée</h2>
                    <p>Importez un fichier pour commencer.</p>
                </div>
            `;
            return;
        }

        // -----------------------------------------------------
        // AFFICHAGE DES ANALYSES
        // -----------------------------------------------------

        data.analyses.forEach(item => {

            const score = parseInt(item.score) || 0;

            const colorClass = score >= 80 ? "success"
                             : score >= 50 ? "warning"
                             : "danger";

            // Icône selon le type de média
            let mediaIcon = "📄";
            if      (item.type_media?.includes("image"))  mediaIcon = "🖼️";
            else if (item.type_media?.includes("video"))  mediaIcon = "🎬";
            else if (item.type_media?.includes("audio"))  mediaIcon = "🎵";

            // FIX #2 : tronquer le nom de fichier (UUID brut trop long)
            const nomAffiche = item.original_filename || item.fichier
                ? item.fichier.substring(0, 30) + "..."
                : item.fichier || "Fichier inconnu";

            // FIX #3 : affichage de tools_used (tableau)
            const toolsAffiche = Array.isArray(item.tools_used) && item.tools_used.length
                ? item.tools_used.join(", ")
                : "Aucun";

            const card = document.createElement("div");
            card.className = "history-modern-card";

            card.innerHTML = `

                <div class="card-top">
                    <h2>${mediaIcon} ${nomAffiche}</h2>
                    <span class="score ${colorClass}">${score}/100</span>
                </div>

                <div class="history-grid-modern">

                    <div class="history-box">
                        <span>TYPE</span>
                        <h3>${item.type_media || "inconnu"}</h3>
                    </div>

                    <div class="history-box">
                        <span>C2PA</span>
                        <h3 class="${item.c2pa_certified ? 'green' : 'red'}">
                            ${item.c2pa_certified ? '✔ Certifié' : '✖ Non certifié'}
                        </h3>
                    </div>

                    <div class="history-box">
                        <span>WATERMARK</span>
                        <h3 class="${item.watermark_found ? 'green' : 'orange'}">
                            ${item.watermark_found ? '✔ Détecté' : '⚠ Non détecté'}
                        </h3>
                    </div>

                    <div class="history-box">
                        <span>IA</span>
                        <h3 class="${item.ai_generated ? 'red' : 'green'}">
                            ${item.ai_generated ? '⚠ Détectée' : '✔ Non détectée'}
                        </h3>
                    </div>

                    <div class="history-box">
                        <span>INTÉGRITÉ</span>
                        <h3 class="${item.modified ? 'orange' : 'green'}">
                            ${item.modified ? '⚠ Suspecte' : '✔ Intact'}
                        </h3>
                    </div>

                    <div class="history-box">
                        <span>DATE</span>
                        <h3>
                            ${item.date_analyse
                                ? new Date(item.date_analyse).toLocaleString("fr-FR")
                                : "Date inconnue"}
                        </h3>
                    </div>

                    <!-- FIX #3 : affichage des outils détectés -->
                    <div class="history-box">
                        <span>OUTILS</span>
                        <h3>${toolsAffiche}</h3>
                    </div>

                </div>

                <div class="history-actions">
                    <a href="/report/${item.id}" target="_blank" class="btn-small">
                        📄 Rapport PDF
                    </a>
                </div>

            `;

            historyList.appendChild(card);
        });

    } catch (error) {
        console.error("Erreur chargement historique :", error);

        if (historyLoader) historyLoader.style.display = "none";

        // FIX #4 : historyList peut être null — vérification avant écriture
        if (historyList) {
            historyList.innerHTML = `
                <div class="empty-history error">
                    <h2>Erreur chargement</h2>
                    <p>Impossible de récupérer l'historique.</p>
                </div>
            `;
        }
    }
}


// =============================================================
// LANCEMENT
// FIX #4 : loadHistory() appelé uniquement si historyList existe
// =============================================================

if (historyList) {
    loadHistory();
} else {
    console.error("historyList introuvable — chargement annulé");
}