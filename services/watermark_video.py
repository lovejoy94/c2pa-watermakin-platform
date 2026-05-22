# ================================================================
# FICHIER  : services/watermark_video.py
# ROLE     : Microservice watermark vidéo robuste
# PORT     : 5005
# LANCER   : python -m uvicorn services.watermark_video:app --port 5005 --reload
# ================================================================

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import JSONResponse
import shutil
import os
import uuid
import cv2
import hashlib
import json
from datetime import datetime
import numpy as np

app = FastAPI(
    title="Watermark Video Service",
    description="Ajoute et détecte une signature invisible dans une vidéo",
    version="2.3.0"
)

UPLOAD_FOLDER = "uploads"
OUTPUT_FOLDER = "outputs"

SECRET_KEY = os.getenv("WATERMARK_SECRET_KEY", "C2PA-GROUPE7-SECRET-KEY")

# FIX #3 : limite de taille upload (700 Mo)
MAX_UPLOAD_SIZE_BYTES = 700 * 1024 * 1024

SIGNATURE_PREFIX = "C2PAWM"
START_MARKER = "START_C2PAWM::"
END_MARKER = "::END_C2PAWM"


# ================================================================
# UTILITAIRES
# ================================================================

def safe_cleanup(*paths) -> None:
    """Supprime proprement une liste de fichiers temporaires."""
    for path in paths:
        if not path:
            continue
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception as e:
            print(f"[CLEANUP] Impossible de supprimer {path}: {e}")


def compute_sha256(filepath: str) -> str:
    """Calcule le hash SHA-256 d'un fichier par chunks."""
    h = hashlib.sha256()
    with open(filepath, "rb") as file:
        while True:
            chunk = file.read(8192)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def sign_payload(payload: dict) -> str:
    """Signe un payload JSON avec la clé secrète."""
    data = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256((data + SECRET_KEY).encode()).hexdigest()


def text_to_bits(text: str) -> str:
    """Convertit un texte en chaîne de bits."""
    return "".join(format(ord(c), "08b") for c in text)


def bits_to_text(bits: str) -> str:
    """Convertit une chaîne de bits en texte."""
    chars = []
    for i in range(0, len(bits), 8):
        byte = bits[i:i + 8]
        if len(byte) == 8:
            chars.append(chr(int(byte, 2)))
    return "".join(chars)


def build_watermark_payload(sha256_before: str) -> str:
    """
    Crée un watermark signé contenant :
    - identifiant projet
    - identifiant média
    - hash original
    - date
    - émetteur
    - signature cryptographique
    """
    payload = {
        "project": "C2PA-GROUPE7",
        "media_id": str(uuid.uuid4()),
        "sha256_original": sha256_before,
        "created_at": datetime.now().isoformat(),
        "issuer": "C2PA-Service-Groupe7"
    }

    signature = sign_payload(payload)

    package = {
        "prefix": SIGNATURE_PREFIX,
        "payload": payload,
        "signature": signature
    }

    json_data = json.dumps(package, separators=(",", ":"), ensure_ascii=False)
    return f"{START_MARKER}{json_data}{END_MARKER}"


def verify_watermark_package(text: str) -> dict | None:
    """
    Extrait et vérifie le watermark signé.
    Retourne le package si valide, None sinon.
    """
    try:
        start = text.find(START_MARKER)
        end   = text.find(END_MARKER)

        if start == -1 or end == -1:
            return None

        json_text = text[start + len(START_MARKER):end]
        package   = json.loads(json_text)

        if package.get("prefix") != SIGNATURE_PREFIX:
            return None

        payload           = package.get("payload", {})
        signature         = package.get("signature", "")
        expected_signature = sign_payload(payload)

        if signature != expected_signature:
            return None

        return package

    except Exception:
        return None


# ================================================================
# UPLOAD SÉCURISÉ
# ================================================================

async def save_upload(media: UploadFile) -> tuple[str, str]:
    """
    Sauvegarde le fichier uploadé sur le disque.
    FIX #1 : UUID seul sans filename original dans le chemin.
    FIX #3 : vérification de la taille chunk par chunk (plus fiable que seek).
    """
    if not media.filename:
        raise HTTPException(status_code=400, detail="Aucun fichier envoyé")

    os.makedirs(UPLOAD_FOLDER, exist_ok=True)

    # FIX #1 : nom basé uniquement sur UUID + extension safe
    ext         = media.filename.rsplit(".", 1)[-1].lower() if "." in media.filename else "bin"
    unique_name = f"{uuid.uuid4()}.{ext}"
    filepath    = os.path.join(UPLOAD_FOLDER, unique_name)

    # FIX #3 : lecture chunk par chunk avec limite de taille
    total = 0
    try:
        with open(filepath, "wb") as f:
            while True:
                chunk = await media.read(65_536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPLOAD_SIZE_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Fichier trop volumineux. Maximum : {MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)} Mo"
                    )
                f.write(chunk)
    except HTTPException:
        safe_cleanup(filepath)
        raise

    return filepath, ext


# ================================================================
# WATERMARK — AJOUT
# ================================================================

def add_watermark(filepath: str) -> tuple[str | None, str | None]:
    """
    Ajoute un watermark invisible signé dans toutes les frames.
    FIX #2 : output_path basé sur UUID sans filename original.
    FIX #5 : retourne aussi un message d'erreur détaillé.

    Analyse toutes les frames (step=1) — comportement voulu.
    Codec FFV1 lossless en priorité, fallback MJPG.
    Sortie en AVI pour meilleure stabilité.
    """
    try:
        sha256_original = compute_sha256(filepath)

        cap    = cv2.VideoCapture(filepath)
        fps    = cap.get(cv2.CAP_PROP_FPS)
        width  = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        if width == 0 or height == 0:
            cap.release()
            return None, "Dimensions vidéo invalides (width=0 ou height=0)"

        if fps <= 0:
            fps = 25

        os.makedirs(OUTPUT_FOLDER, exist_ok=True)

        # FIX #2 : output_path sans filename original
        out_path = os.path.join(OUTPUT_FOLDER, f"wm_{uuid.uuid4()}.avi")

        # Tentative codec FFV1 lossless
        fourcc = cv2.VideoWriter_fourcc(*"FFV1")
        out    = cv2.VideoWriter(out_path, fourcc, fps, (width, height))

        # Fallback MJPG si FFV1 non disponible
        if not out.isOpened():
            fourcc = cv2.VideoWriter_fourcc(*"MJPG")
            out    = cv2.VideoWriter(out_path, fourcc, fps, (width, height))

        if not out.isOpened():
            cap.release()
            return None, "Impossible d'ouvrir le VideoWriter (FFV1 et MJPG indisponibles)"

        watermark_text    = build_watermark_payload(sha256_original)
        bits              = text_to_bits(watermark_text)
        frames_watermarked = 0

        # Analyse de toutes les frames (step=1 — comportement voulu)
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            blue    = frame[:, :, 0].flatten()
            max_bits = min(len(bits), len(blue))

            for i in range(max_bits):
                blue[i] = (blue[i] & 0xFE) | int(bits[i])

            frame[:, :, 0] = blue.reshape(frame[:, :, 0].shape)
            out.write(frame)
            frames_watermarked += 1

        cap.release()
        out.release()

        if frames_watermarked == 0:
            return None, "Aucune frame traitée — vidéo vide ou illisible"

        return out_path, None

    except Exception as e:
        return None, str(e)


# ================================================================
# WATERMARK — DÉTECTION
# ================================================================

def extract_watermark_from_frame(frame, max_chars: int = 2000) -> str:
    """Relit les bits cachés dans le canal bleu d'une frame."""
    blue       = frame[:, :, 0].flatten()
    bits_needed = min(max_chars * 8, len(blue))
    bits = "".join(str(blue[i] & 1) for i in range(bits_needed))
    return bits_to_text(bits)


def detect_generic_platform_watermark(frame, filename: str = "") -> dict:
    """
    Détecte un watermark générique (plateforme, LSB, format vidéo).
    Analyse : nom de fichier, coins de l'image, format, LSB.
    """
    gray           = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    h, w           = gray.shape
    filename_lower = filename.lower()
    detections     = []

    # 1. Indices par nom de fichier
    keywords = {
        "tiktok": "TikTok",
        "facebook": "Facebook",
        "fb": "Facebook",
        "whatsapp": "WhatsApp",
        "wa": "WhatsApp",
        "instagram": "Instagram",
        "ig": "Instagram",
        "youtube": "YouTube",
        "yt": "YouTube",
        "capcut": "CapCut",
        "adobe": "Adobe/C2PA"
    }
    for key, label in keywords.items():
        if key in filename_lower:
            detections.append({
                "platform": label,
                "confidence": 50,
                "reason": f"Indice trouvé dans le nom du fichier : {key}"
            })

    # 2. Analyse des coins (watermarks visibles souvent placés dans les coins)
    zones = {
        "top_left":     gray[0:int(h*0.25), 0:int(w*0.25)],
        "top_right":    gray[0:int(h*0.25), int(w*0.75):w],
        "bottom_left":  gray[int(h*0.75):h, 0:int(w*0.25)],
        "bottom_right": gray[int(h*0.75):h, int(w*0.75):w],
    }
    global_edges = cv2.Canny(gray, 100, 200)
    global_ratio = cv2.countNonZero(global_edges) / global_edges.size

    for zone_name, zone in zones.items():
        edges      = cv2.Canny(zone, 100, 200)
        zone_ratio = cv2.countNonZero(edges) / edges.size
        if zone_ratio > global_ratio * 1.8:
            detections.append({
                "platform": "Watermark visuel probable",
                "confidence": 65,
                "reason": f"Forte densité de contours détectée dans la zone {zone_name}"
            })

    # 3. Format vertical typique TikTok / Shorts / Reels
    aspect_ratio = h / w if w != 0 else 0
    if aspect_ratio > 1.5:
        detections.append({
            "platform": "TikTok / Instagram Reels / YouTube Shorts",
            "confidence": 45,
            "reason": "Format vertical court détecté"
        })

    # 4. Résolution compressée typique WhatsApp / Facebook
    if w <= 1280 and h <= 1280:
        detections.append({
            "platform": "WhatsApp / Facebook probable",
            "confidence": 40,
            "reason": "Résolution compressée compatible avec partage réseau social"
        })

    # 5. Anomalie LSB générique
    blue  = frame[:, :, 0]
    lsb   = blue & 1
    ratio = float(np.sum(lsb)) / lsb.size
    if abs(ratio - 0.5) > 0.03:
        detections.append({
            "platform": "Watermark invisible générique",
            "confidence": 60,
            "reason": f"Anomalie statistique LSB détectée, ratio={ratio:.4f}"
        })

    if detections:
        best = max(detections, key=lambda x: x["confidence"])
        return {"found": True, "best_match": best, "all_matches": detections}

    return {"found": False, "best_match": None, "all_matches": []}


def analyze_video(filepath: str, filename: str) -> dict:
    """
    Analyse une vidéo et vérifie une signature watermark signée.
    Toutes les frames sont analysées (step=1 — comportement voulu).
    """
    result = {
        "success": True,
        "fichier": filename,
        "type_media": "video",
        "watermark_found": False,
        # FIX #4 : retour des deux clés pour compatibilité main.py
        "confidence": 0,
        "wm_confidence": 0,
        "watermark_type": None,
        "watermark_origin": "unknown",
        "detection_level": "none",
        "frames_analyzed": 0,
        "manifest_detected": False,
        "media_id": None,
        "frames_with_watermark": 0,
        "watermark_metadata": None,
        "details": [],
        "error": None
    }

    try:
        cap   = cv2.VideoCapture(filepath)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps   = cap.get(cv2.CAP_PROP_FPS)

        result["total_frames"] = total
        result["fps"]          = round(fps, 2)

        if total <= 0:
            result["details"].append("Vidéo illisible ou sans frame")
            cap.release()
            return result

        checked           = 0
        detected          = 0
        extracted_package = None

        # Analyse de toutes les frames (step=1 — comportement voulu)
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            extracted_text = extract_watermark_from_frame(frame)
            checked       += 1
            package        = verify_watermark_package(extracted_text)

            if package is not None:
                detected += 1
                if extracted_package is None:
                    extracted_package = package

        cap.release()

        result["frames_analyzed"]       = checked
        result["frames_with_watermark"] = detected

        if detected > 0:
            confidence = round((detected / checked) * 100)
            result.update({
                "watermark_found":  True,
                "confidence":       confidence,
                "wm_confidence":    confidence,   # FIX #4
                "watermark_type":   "invisible_lsb_signed_video",
                "watermark_origin": "system_signed",
                "detection_level":  "certain",
                "manifest_detected": True,
            })

            if extracted_package:
                payload              = extracted_package.get("payload", {})
                result["watermark_metadata"] = payload
                result["media_id"]   = payload.get("media_id")

            result["details"].append(
                f"Watermark signé valide détecté dans {detected}/{checked} frames"
            )
            result["details"].append(
                "Signature cryptographique vérifiée avec succès"
            )

        else:
            # Fallback : détection générique sur la première frame
            cap = cv2.VideoCapture(filepath)
            ret, sample_frame = cap.read()
            cap.release()

            if ret:
                generic = detect_generic_platform_watermark(sample_frame, filename)

                if generic["found"]:
                    confidence = generic["best_match"]["confidence"]
                    result.update({
                        "watermark_found":  True,
                        "confidence":       confidence,
                        "wm_confidence":    confidence,   # FIX #4
                        "watermark_type":   "external_platform_watermark",
                        "watermark_origin": generic["best_match"]["platform"],
                        "detection_level":  "probable",
                        "watermark_metadata": {
                            "type":       "generic_platform_suspected",
                            "best_match": generic["best_match"],
                            "all_matches": generic["all_matches"]
                        }
                    })
                    result["details"].append(
                        f"Watermark externe probable : {generic['best_match']['platform']}"
                    )
                    result["details"].append(generic["best_match"]["reason"])
                else:
                    result["details"].append(
                        "Aucun watermark signé ou externe probable détecté"
                    )

    except Exception as e:
        result["success"] = False
        result["error"]   = str(e)
        result["details"].append(f"Erreur analyse : {str(e)}")

    return result


# ================================================================
# ROUTES
# ================================================================

@app.post("/watermark-video/detect")
async def detect(media: UploadFile = File(...)):
    """Détecte la présence d'un watermark dans une vidéo."""
    # FIX #1 + #3 : upload sécurisé via save_upload
    filepath, ext = await save_upload(media)

    try:
        result = analyze_video(filepath, media.filename)
        return JSONResponse(result)
    finally:
        safe_cleanup(filepath)


@app.post("/watermark-video/add")
async def add_wm(media: UploadFile = File(...)):
    """Ajoute un watermark invisible signé dans toutes les frames d'une vidéo."""
    # FIX #1 + #3 : upload sécurisé via save_upload
    filepath, ext = await save_upload(media)

    try:
        # FIX #5 : add_watermark retourne maintenant (output, error_message)
        output, error_msg = add_watermark(filepath)

        if output:
            return JSONResponse({
                "success": True,
                "fichier": media.filename,
                "type_media": "video",
                "output": output,
                "download_url": "/" + output.replace("\\", "/"),
                "watermark_applied": True,
                "watermark_type": "invisible_lsb_signed_video",
                "watermark_origin": "system_signed",
                "detection_level": "certain",
                "details": [
                    "Watermark signé ajouté avec succès",
                    "Signature invisible intégrée dans toutes les frames",
                    "Sortie générée en AVI pour meilleure stabilité"
                ],
                "error": None
            })

        # FIX #5 : message d'erreur détaillé retourné au client
        return JSONResponse({
            "success": False,
            "fichier": media.filename,
            "type_media": "video",
            "output": None,
            "error": error_msg or "Échec ajout watermark"
        }, status_code=500)

    finally:
        safe_cleanup(filepath)


@app.get("/")
async def home():
    return {
        "service": "watermark_video",
        "message": "Watermark Video Service actif",
        "version": "2.3.0",
        "routes": {
            "health": "/health",
            "detect": "/watermark-video/detect",
            "add":    "/watermark-video/add",
            "docs":   "/docs"
        }
    }


@app.get("/health")
async def health():
    return {
        "service": "watermark_video",
        "status":  "ok",
        "port":    5005
    }


# ================================================================
# RUN
# ================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "services.watermark_video:app",
        host="0.0.0.0",
        port=5005,
        reload=True
    )