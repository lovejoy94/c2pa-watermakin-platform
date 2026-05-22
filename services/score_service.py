# ================================================================
# FICHIER  : services/score_service.py
# ROLE     : Calcule le score de confiance final (0 à 100)
# PORT     : 5001
# LANCER   : uvicorn services.score_service:app --port 5001 --reload
# TESTER   : http://localhost:5001/docs
# ================================================================

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import Optional, List
import uvicorn

# ================================================================
# CONFIGURATION
# ================================================================

app = FastAPI(
    title="Score Service",
    description="Calcule le score de confiance d'un média analysé",
    version="1.2.0"
)

# ================================================================
# MODÈLES DE DONNÉES (Pydantic)
# ================================================================

class HashResult(BaseModel):
    """Résultat du hash_service"""
    success: bool = False
    sha256: str = ""
    already_known: bool = False
    modified: bool = False
    error: Optional[str] = None


class C2PAResult(BaseModel):
    """
    Résultat du c2pa_service.
    c2pa_certified aligné avec ce que retourne le c2pa_service.
    """
    success: bool = False
    has_manifest: bool = False
    c2pa_certified: bool = False
    ai_generated: bool = False
    modifications: List[str] = Field(default_factory=list)
    error: Optional[str] = None


class WatermarkResult(BaseModel):
    """Résultat du watermark_service"""
    success: bool = False
    watermark_found: bool = False
    confidence: int = 0
    error: Optional[str] = None


class SignatureResult(BaseModel):
    """Résultat du hash_service /sign"""
    success: bool = False
    signature_valid: bool = False
    signature_algorithm: Optional[str] = None
    signed_by: Optional[str] = None
    signed_at: Optional[str] = None
    error: Optional[str] = None


class AnalysisRequest(BaseModel):
    """Données envoyées par main.py"""
    fichier: str
    hash: HashResult
    c2pa: C2PAResult
    watermark: WatermarkResult
    signature: SignatureResult


# ================================================================
# CALCUL DU SCORE
# ================================================================

def calculer_score(hash_res, c2pa_res, wm_res, signature_res):
    """
    Barème :
        Hash valide           → +35
        C2PA certifié         → +30
        C2PA présent          → +15
        Watermark détecté     → +20
        Signature RSA         → +15
    Total max : 100

    IMPORTANT : chaque critère est évalué indépendamment (if, pas elif)
    pour que tous les points s'accumulent correctement.
    """

    score = 0
    details = []
    risks = []

    # ============================================================
    # HASH — +35 pts
    # ============================================================
    if hash_res.error:
        details.append("Hash indisponible (0pt)")
        risks.append("Service hash indisponible")
    elif not hash_res.modified:
        score += 35
        details.append("Hash valide (+35pts)")
    else:
        details.append("Fichier modifié (0pt)")
        risks.append("Intégrité du fichier compromise")

    # ============================================================
    # C2PA — +30 pts (certifié) ou +15 pts (présent non certifié)
    # ============================================================
    if c2pa_res.error:
        details.append("C2PA indisponible (0pt)")
        risks.append("Service C2PA indisponible")
    elif c2pa_res.has_manifest and c2pa_res.c2pa_certified:
        score += 30
        details.append("C2PA certifié (+30pts)")
    elif c2pa_res.has_manifest:
        score += 15
        details.append("C2PA présent non certifié (+15pts)")
        risks.append("Manifeste C2PA non validé cryptographiquement")
    else:
        details.append("Pas de C2PA (0pt)")
        risks.append("Aucune certification C2PA")

    # ============================================================
    # WATERMARK — +20 pts
    # ============================================================
    if wm_res.error:
        details.append("Watermark indisponible (0pt)")
        risks.append("Service watermark indisponible")
    elif wm_res.watermark_found:
        score += 20
        details.append("Watermark détecté (+20pts)")
    else:
        details.append("Pas de watermark (0pt)")
        risks.append("Aucun watermark détecté")

    # ============================================================
    # SIGNATURE RSA — +15 pts
    # ============================================================
    if signature_res.error:
        details.append("Signature RSA indisponible (0pt)")
        risks.append("Signature RSA non vérifiée")
    elif signature_res.success:
        score += 15
        details.append("Signature RSA générée/vérifiée (+15pts)")
    else:
        details.append("Signature RSA absente (0pt)")
        risks.append("Aucune signature RSA")

    # ============================================================
    # SCORE FINAL
    # ============================================================
    score = max(0, min(100, score))

    if score >= 70:
        label    = "Fiable"
        color    = "green"
        decision = "FIABLE"
    elif score >= 40:
        label    = "Douteux"
        color    = "orange"
        decision = "À VÉRIFIER"
    else:
        label    = "Faible"
        color    = "red"
        decision = "NON FIABLE"

    return {
        "score":    score,
        "label":    label,
        "color":    color,
        "decision": decision,
        "risks":    risks,
        "details":  details,
    }


# ================================================================
# ROUTES
# ================================================================

@app.post("/score")
async def calculate_score(data: AnalysisRequest):
    """
    Route principale : reçoit les résultats et retourne le score.
    """
    result = calculer_score(
        data.hash,
        data.c2pa,
        data.watermark,
        data.signature
    )

    return JSONResponse({
        "success":  True,
        "fichier":  data.fichier,
        "score":    result["score"],
        "label":    result["label"],
        "color":    result["color"],
        "decision": result["decision"],
        "risks":    result["risks"],
        "details":  result["details"],
    })


@app.get("/health")
async def health():
    """Vérifie que le service fonctionne."""
    return {
        "service": "score_service",
        "status":  "ok",
        "port":    5001
    }


# ================================================================
# LANCEMENT
# ================================================================

if __name__ == "__main__":

    print("=" * 45)
    print(" Score Service démarré")
    print(" URL  : http://localhost:5001")
    print(" Docs : http://localhost:5001/docs")
    print("=" * 45)

    uvicorn.run(
        "services.score_service:app",
        host="0.0.0.0",
        port=5001,
        reload=True
    )