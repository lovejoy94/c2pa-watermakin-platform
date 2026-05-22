"use strict";

// =============================================================
// result.js — Affichage des résultats d'analyse MediaTrust
// Lit le résultat depuis localStorage (écrit par script.js)
// =============================================================


// =============================================================
// LECTURE DU RÉSULTAT DEPUIS LOCALSTORAGE
// =============================================================

const resultData = JSON.parse(localStorage.getItem("lastAnalysisResult"));

// Si aucun résultat trouvé, redirection vers l'accueil
if (!resultData) {
    alert("Aucun résultat d'analyse trouvé.");
    window.location.href = "/";
}

// Extraction des champs du résultat
const fichier    = resultData.original_filename || resultData.fichier || "Fichier inconnu";
const typeMedia   = resultData.type_media     || "inconnu";
const score       = parseInt(resultData.score) || 0;
const label       = resultData.label          || "—";
const certified   = resultData.c2pa_certified === true;
const hasManifest = resultData.has_manifest   === true;
const watermark   = resultData.watermark_found === true;
const aiGenerated = resultData.ai_generated   === true;
const modified    = resultData.modified       === true;
const sha256      = resultData.sha256         || "—";
const date        = resultData.date_analyse   || new Date().toLocaleString();

// tools_used est un tableau — on le joint en string pour l'affichage
const toolsUsed = Array.isArray(resultData.tools_used) && resultData.tools_used.length
    ? resultData.tools_used.join(", ")
    : "Inconnu";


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
// BADGE D'AUTHENTICITÉ
// =============================================================

const authBadge = document.getElementById("authBadge");

if (authBadge) {
    if (score >= 80) {
        authBadge.textContent = "✔ Média authentique";
        authBadge.classList.add("success");
    } else if (score >= 50) {
        authBadge.textContent = "⚠ Média suspect";
        authBadge.classList.add("warning");
    } else {
        authBadge.textContent = "❌ Média non fiable";
        authBadge.classList.add("danger");
    }
}


// =============================================================
// OUTILS DÉTECTÉS
// =============================================================

const toolUsedEl = document.getElementById("toolUsedVal");
if (toolUsedEl) {
    toolUsedEl.textContent = toolsUsed;
}


// =============================================================
// ICÔNE ET INFOS FICHIER
// =============================================================

// Détermine l'icône selon le type de média
let mediaIcon = "📄";
if      (typeMedia.includes("image"))                           mediaIcon = "🖼️";
else if (typeMedia.includes("video"))                           mediaIcon = "🎬";
else if (typeMedia.includes("audio"))                           mediaIcon = "🎵";
else if (typeMedia.includes("document") || typeMedia.includes("pdf")) mediaIcon = "📄";

const fileIconEl = document.getElementById("fileIcon");
if (fileIconEl) fileIconEl.textContent = mediaIcon;

document.getElementById("fileName").textContent = fichier;
document.getElementById("fileMeta").textContent = `Type : ${typeMedia}`;


// =============================================================
// SCORE ET BARRE DE PROGRESSION
// =============================================================

// Couleur et emoji selon le score
const color = score >= 80 ? "var(--green)" : score >= 50 ? "var(--orange)" : "var(--red)";
const emoji = score >= 80 ? "✅" : score >= 50 ? "⚠️" : "❌";

const scoreValueEl   = document.getElementById("scoreValue");
const scoreMessageEl = document.getElementById("scoreMessage");

if (scoreValueEl) {
    scoreValueEl.textContent = `${score}%`;
    scoreValueEl.style.color = color;
}

if (scoreMessageEl) {
    scoreMessageEl.textContent = `${emoji} ${label}`;
    scoreMessageEl.style.color = color;
}

// Animation de la barre de progression
setTimeout(() => {
    const scoreBar = document.getElementById("scoreBar");
    if (scoreBar) {
        scoreBar.style.width      = `${score}%`;
        scoreBar.style.background = color;
    }
}, 100);


// =============================================================
// HELPER : affichage booléen avec classes CSS
// =============================================================

/**
 * Met à jour un élément avec un texte et une classe selon une valeur booléenne.
 * @param {string} id - ID de l'élément DOM
 * @param {boolean} val - Valeur booléenne
 * @param {string} trueText - Texte si vrai
 * @param {string} falseText - Texte si faux
 * @param {string} trueClass - Classe CSS si vrai
 * @param {string} falseClass - Classe CSS si faux
 */
function boolVal(id, val, trueText, falseText, trueClass, falseClass) {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = val ? trueText : falseText;
    el.className   = `value ${val ? trueClass : falseClass}`;
}


// =============================================================
// DÉTAILS DE L'ANALYSE
// =============================================================

boolVal("certifiedVal", certified,   "✅ Certifié",     "❌ Non certifié",  "ok",   "bad");
boolVal("manifestVal",  hasManifest, "✅ Présent",       "❌ Absent",         "ok",   "bad");
boolVal("watermarkVal", watermark,   "✅ Détecté",       "⚠️ Non détecté",   "ok",   "warn");
boolVal("aiVal",        aiGenerated, "⚠️ Détectée",     "✅ Non détectée",  "warn", "ok");
boolVal("modifiedVal",  modified,    "❌ Modifié",       "✅ Intact",         "bad",  "ok");

document.getElementById("dateVal").textContent = date;

// SHA256 tronqué à 32 caractères pour la lisibilité
const sha256El = document.getElementById("sha256Val");
if (sha256El) {
    sha256El.textContent = sha256 !== "—"
        ? sha256.substring(0, 32) + "..."
        : "Non disponible";
}


// =============================================================
// BOUTON WATERMARK INLINE (si watermark absent)
// =============================================================

const watermarkAction = document.getElementById("watermarkAction");

if (!watermark && watermarkAction) {
    watermarkAction.innerHTML = `
        <button class="btn-primary" id="applyWatermarkBtn">
            🔒 Appliquer un watermark
        </button>
    `;

    document.getElementById("applyWatermarkBtn").addEventListener("click", async () => {
        try {
            const response = await fetch("/protect-media", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    fichier:    fichier,
                    type_media: typeMedia,
                    action:     "watermark"
                })
            });

            const data = await response.json();

            if (data.success) {
                window.open(data.download_url, "_blank");
            } else {
                alert(data.error || "Erreur watermark");
            }

        } catch (error) {
            console.error("Erreur /protect-media :", error);
            alert("Erreur serveur");
        }
    });
}


// =============================================================
// BOUTONS DE PROTECTION (C2PA / Watermark / Les deux)
// =============================================================

const protectionActions = document.getElementById("protectionActions");

if (protectionActions) {

    // Pas de boutons si le type média est inconnu
    if (typeMedia === "unknown" || typeMedia === "inconnu") {
        protectionActions.innerHTML = "<p>Type média non supporté pour la protection.</p>";

    } else {
        let buttons = "";

        if (!certified && !watermark) {
            buttons += `
                <button class="btn-primary" id="certifyAndWatermarkBtn">
                    🛡 Certifier C2PA + Ajouter Watermark
                </button>
            `;
        } else if (!certified) {
            buttons += `
                <button class="btn-primary" id="certifyBtn">
                    🛡 Certifier avec C2PA
                </button>
            `;
        } else if (!watermark) {
            buttons += `
                <button class="btn-primary" id="watermarkBtn">
                    🔏 Ajouter Watermark
                </button>
            `;
        }

        protectionActions.innerHTML = buttons;
    }
}


// =============================================================
// FONCTION DE PROTECTION GÉNÉRIQUE
// =============================================================

/**
 * Envoie une requête de protection au backend.
 * @param {"watermark"|"certify"|"certify_and_watermark"} actionType
 */
async function protectMedia(actionType) {
    try {
        const response = await fetch("/protect-media", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                fichier:    fichier,
                type_media: typeMedia,
                action:     actionType
            })
        });

        const data = await response.json();

        if (!data.success) {
            alert(data.error || "Erreur lors de la protection du média");
            return;
        }

        // Ouvre le fichier protégé dans un nouvel onglet
        window.open(data.download_url, "_blank");

    } catch (error) {
        console.error("Erreur /protect-media :", error);
        alert("Erreur serveur");
    }
}


// =============================================================
// LISTENERS DES BOUTONS DE PROTECTION
// =============================================================

const certifyBtn             = document.getElementById("certifyBtn");
const watermarkBtn           = document.getElementById("watermarkBtn");
const certifyAndWatermarkBtn = document.getElementById("certifyAndWatermarkBtn");

if (certifyBtn) {
    certifyBtn.addEventListener("click", () => protectMedia("certify"));
}

if (watermarkBtn) {
    watermarkBtn.addEventListener("click", () => protectMedia("watermark"));
}

if (certifyAndWatermarkBtn) {
    certifyAndWatermarkBtn.addEventListener("click", () => protectMedia("certify_and_watermark"));
}