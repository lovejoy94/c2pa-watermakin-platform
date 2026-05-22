"""
=============================================================================
FICHIER  : services/watermark_service.py
ROLE     : Microservice de watermarking image et audio
PORT     : 5002
LANCER   : python -m uvicorn services.watermark_service:app --port 5002 --reload
=============================================================================
"""

# ================================================================
# IMPORTS
# ================================================================
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import JSONResponse
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont
import os
import json
import uuid
import shutil
import hashlib

# Import optionnel : mutagen (métadonnées audio)
try:
    from mutagen.mp3 import MP3
    from mutagen.id3 import ID3, TIT2, TPE1, TXXX
    from mutagen.flac import FLAC
    from mutagen.oggvorbis import OggVorbis
    MUTAGEN_OK = True
except ImportError:
    MUTAGEN_OK = False

# Import optionnel : OpenCV + numpy (détection LSB image)
try:
    import numpy as np
    import cv2
    OPENCV_OK = True
except ImportError:
    OPENCV_OK = False

# ================================================================
# APPLICATION FASTAPI
# ================================================================
app = FastAPI(
    title="Watermark Service",
    description="Détecte et applique le watermark audio et image - Groupe 7",
    version="1.1.0"
)

# ================================================================
# CONSTANTES
# ================================================================
UPLOAD_FOLDER = "uploads"
OUTPUT_FOLDER = "outputs"

# FIX #4 : limite de taille upload (700 Mo)
MAX_SIZE = 700 * 1024 * 1024


# ================================================================
# FONCTIONS UTILITAIRES
# ================================================================

def safe_cleanup(*paths) -> None:
    """
    Supprime proprement une liste de fichiers temporaires.
    FIX #3 : filtre les valeurs None avant d'appeler os.path.exists.
    """
    for path in paths:
        # FIX #3 : ignore les chemins None
        if not path:
            continue
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception as e:
            print(f"[CLEANUP] Impossible de supprimer {path}: {e}")


def generate_manifest(media_type: str) -> dict:
    """
    Génère un manifeste C2PA standard avec ID unique et hash.
    """
    return {
        "manifest_id": "c2pa-" + hashlib.md5(str(datetime.now()).encode()).hexdigest()[:8],
        "creator": "C2PA-Service-Groupe7",
        "created_date": datetime.now().isoformat(),
        "media_type": media_type
    }


def calculate_hash(filepath: str) -> str:
    """
    Calcule le hash SHA-256 d'un fichier.
    FIX #5 : lecture par chunks pour éviter de saturer la RAM.
    """
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()


def read_external_manifest(manifest_path: str | None) -> dict | None:
    """Charge un manifeste C2PA depuis un fichier JSON externe."""
    if not manifest_path or not os.path.exists(manifest_path):
        return None
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


async def save_upload(media: UploadFile) -> tuple[str, str]:
    """
    Sauvegarde le fichier uploadé sur le disque.
    FIX #1 : UUID seul sans filename original dans le chemin.
    FIX #4 : vérification de la taille chunk par chunk.
    """
    if not media.filename:
        raise HTTPException(status_code=400, detail="Aucun fichier envoyé")

    os.makedirs(UPLOAD_FOLDER, exist_ok=True)

    # FIX #1 : nom basé uniquement sur UUID + extension safe
    ext = media.filename.rsplit(".", 1)[-1].lower() if "." in media.filename else "bin"
    unique_name = f"{uuid.uuid4()}.{ext}"
    filepath = os.path.join(UPLOAD_FOLDER, unique_name)

    # FIX #4 : lecture chunk par chunk avec limite de taille
    total = 0
    try:
        with open(filepath, "wb") as f:
            while True:
                chunk = await media.read(65_536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="Fichier trop volumineux"
                    )
                f.write(chunk)
    except HTTPException:
        safe_cleanup(filepath)
        raise

    return filepath, ext


# ================================================================
# SECTION AUDIO
# ================================================================

def apply_audio_watermark(input_path: str, output_path: str) -> str:
    """
    Applique un watermark invisible C2PA sur un fichier audio.
    Injecte les métadonnées dans les tags ID3 (MP3) ou VorbisComment (FLAC/OGG).
    Crée aussi un fichier .c2pa.json externe.
    """
    manifest = generate_manifest("audio")
    manifest["file_hash"] = calculate_hash(input_path)
    manifest_json = json.dumps(manifest, ensure_ascii=False)

    if not MUTAGEN_OK:
        shutil.copy2(input_path, output_path)
    else:
        ext = os.path.splitext(input_path)[1].lower()
        try:
            if ext == ".mp3":
                audio = MP3(input_path)
                if audio.tags is None:
                    audio.tags = ID3()
                audio.tags.add(TIT2(encoding=3, text=f"C2PA-{manifest['manifest_id'][:8]}"))
                audio.tags.add(TPE1(encoding=3, text=manifest["creator"]))
                audio.tags.add(TXXX(encoding=3, desc="C2PA_METADATA", text=manifest_json))
                audio.save(output_path)
            elif ext in [".flac", ".ogg"]:
                audio = FLAC(input_path) if ext == ".flac" else OggVorbis(input_path)
                audio["C2PA_METADATA"] = manifest_json
                audio.save(output_path)
            else:
                shutil.copy2(input_path, output_path)
        except Exception:
            shutil.copy2(input_path, output_path)

    # Sauvegarde du manifeste JSON externe
    with open(output_path + ".c2pa.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    return output_path


def verify_audio_watermark(filepath: str, fichier: str, manifest_path: str | None = None) -> dict:
    """
    Vérifie si un fichier audio contient un watermark C2PA.
    Vérifie d'abord le fichier .c2pa.json externe, puis les métadonnées internes.
    """
    result = {
        "success": True,
        "fichier": fichier,
        "type_media": "audio",
        "watermark_type": None,
        "watermark_origin": "unknown",
        "detection_level": "none",
        "manifest_detected": False,
        "manifest_data": None,
        "watermark_found": False,
        # FIX #6 : retour des deux clés pour compatibilité avec main.py
        "wm_confidence": 0,
        "confidence": 0,
        "score": 0,
        "label": "Non vérifié",
        "color": "red",
        "details": [],
        "date_analyse": datetime.now().isoformat()
    }

    try:
        # Vérification 1 : manifeste C2PA externe
        external_manifest = read_external_manifest(manifest_path)
        if external_manifest:
            result.update({
                "watermark_found": True,
                "watermark_type": "external_c2pa_manifest",
                "wm_confidence": 100,
                "confidence": 100,
                "score": 100,
                "label": "Vérifié",
                "color": "green",
                "watermark_origin": "external_c2pa_manifest",
                "detection_level": "certain",
                "manifest_detected": True,
                "manifest_data": external_manifest,
            })
            result["details"].append("Manifeste C2PA externe détecté et lu avec succès")
            return result

        if not MUTAGEN_OK:
            result["details"].append("Bibliothèque Mutagen non installée, vérification limitée")
            return result

        ext = os.path.splitext(filepath)[1].lower()

        # Vérification 2 : tags ID3 pour MP3
        if ext == ".mp3":
            audio = MP3(filepath)
            if audio.tags and "TXXX:C2PA_METADATA" in audio.tags:
                result.update({
                    "watermark_found": True,
                    "watermark_type": "audio_metadata_id3",
                    "wm_confidence": 90,
                    "confidence": 90,
                    "score": 90,
                    "label": "Vérifié",
                    "color": "green",
                    "watermark_origin": "system_metadata",
                    "detection_level": "certain",
                })
                result["details"].append("Watermark C2PA détecté dans les métadonnées MP3")

        # Vérification 3 : VorbisComment pour FLAC/OGG
        elif ext in [".flac", ".ogg"]:
            audio = FLAC(filepath) if ext == ".flac" else OggVorbis(filepath)
            if "C2PA_METADATA" in audio:
                result.update({
                    "watermark_found": True,
                    "watermark_type": "audio_metadata_vorbis",
                    "wm_confidence": 90,
                    "confidence": 90,
                    "score": 90,
                    "label": "Vérifié",
                    "color": "green",
                    "watermark_origin": "system_metadata",
                    "detection_level": "certain",
                })
                result["details"].append("Watermark C2PA détecté dans les métadonnées")

        if not result["watermark_found"]:
            result["details"].append("Aucun watermark C2PA audio détecté")

    except Exception as e:
        result.update({
            "success": False,
            "score": 0,
            "label": "Erreur",
            "color": "orange",
            "watermark_type": None,
            "watermark_origin": "unknown",
            "detection_level": "none",
        })
        result["details"].append(f"Erreur analyse audio : {str(e)}")

    return result


# ================================================================
# SECTION IMAGE
# ================================================================

def apply_image_watermark(input_path: str, output_path: str) -> str:
    """
    Applique un watermark visible (texte) + manifeste JSON C2PA sur une image.
    Dessine 'VERIFIE C2PA' en vert en bas à droite.
    """
    img = Image.open(input_path).convert("RGBA")
    overlay = Image.new("RGBA", img.size, (255, 255, 255, 0))
    draw = ImageDraw.Draw(overlay)

    # Chargement de la police avec fallbacks
    try:
        font = ImageFont.truetype("arial.ttf", 36)
    except Exception:
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 36)
        except Exception:
            font = ImageFont.load_default()

    text = "VERIFIE C2PA"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]

    # Position en bas à droite avec marge de 20px
    x = img.width - tw - 20
    y = img.height - th - 20

    draw.rectangle([x-10, y-10, x+tw+10, y+th+10], fill=(255, 255, 255, 180))
    draw.text((x, y), text, fill=(0, 150, 0, 255), font=font)

    result = Image.alpha_composite(img, overlay).convert("RGB")
    result.save(output_path, quality=95)

    # Sauvegarde du manifeste JSON
    manifest = generate_manifest("image")
    manifest["file_hash"] = calculate_hash(input_path)
    with open(output_path + ".c2pa.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    return output_path


def verify_image_watermark(filepath: str, fichier: str, manifest_path: str | None = None) -> dict:
    """
    Détecte un watermark dans une image via :
    1. Manifeste C2PA externe (.c2pa.json)
    2. Détection du texte vert visible (HSV)
    3. Détection LSB dans le canal bleu
    """
    result = {
        "success": True,
        "fichier": fichier,
        "type_media": "image",
        "watermark_found": False,
        "watermark_type": None,
        # FIX #6 : retour des deux clés pour compatibilité avec main.py
        "wm_confidence": 0,
        "confidence": 0,
        "watermark_origin": "unknown",
        "detection_level": "none",
        "manifest_detected": False,
        "manifest_data": None,
        "score": 0,
        "label": "Non vérifié",
        "color": "red",
        "details": [],
        "date_analyse": datetime.now().isoformat()
    }

    try:
        # Vérification 1 : manifeste C2PA externe
        external_manifest = read_external_manifest(manifest_path)
        if external_manifest:
            result.update({
                "watermark_found": True,
                "watermark_type": "external_c2pa_manifest",
                "wm_confidence": 100,
                "confidence": 100,
                "score": 100,
                "label": "Vérifié",
                "color": "green",
                "watermark_origin": "external_c2pa_manifest",
                "detection_level": "certain",
                "manifest_detected": True,
                "manifest_data": external_manifest,
            })
            result["details"].append("Manifeste C2PA externe détecté et lu avec succès")
            return result

        if not OPENCV_OK:
            result["details"].append("OpenCV ou numpy non installé")
            return result

        img = cv2.imread(filepath)
        if img is None:
            result["success"] = False
            result["label"] = "Erreur"
            result["details"].append("Image illisible")
            return result

        h, w, _ = img.shape

        # Vérification 2 : détection du watermark visible en bas à droite
        zone = img[int(h * 0.70):h, int(w * 0.45):w]
        hsv = cv2.cvtColor(zone, cv2.COLOR_BGR2HSV)
        lower_green = np.array([35, 40, 40])
        upper_green = np.array([90, 255, 255])
        mask_green = cv2.inRange(hsv, lower_green, upper_green)
        green_pixels = cv2.countNonZero(mask_green)
        total_pixels = zone.shape[0] * zone.shape[1]
        green_ratio = green_pixels / total_pixels

        if green_ratio > 0.001:
            result.update({
                "watermark_found": True,
                "watermark_type": "visible_text_watermark",
                "wm_confidence": 95,
                "confidence": 95,
                "score": 95,
                "label": "Watermark détecté",
                "color": "green",
                "watermark_origin": "system_visible",
                "detection_level": "certain",
            })
            result["details"].append("Watermark visible détecté : texte vert VERIFIE C2PA")
            return result

        # Vérification 3 : détection LSB complémentaire
        blue = img[:, :, 0]
        lsb = blue & 1
        ratio = float(np.sum(lsb)) / lsb.size

        if abs(ratio - 0.5) > 0.03:
            confidence = min(100, round(abs(ratio - 0.5) * 200))
            result.update({
                "watermark_found": True,
                "watermark_type": "invisible_lsb_suspected",
                "wm_confidence": confidence,
                "confidence": confidence,
                "score": confidence,
                "label": "Watermark suspect détecté",
                "color": "orange",
                "watermark_origin": "generic_lsb_suspected",
                "detection_level": "probable",
            })
            result["details"].append(
                f"Anomalie LSB détectée dans le canal bleu, ratio={ratio:.4f}"
            )
            return result

        # Aucun watermark
        result["details"].append("Aucun watermark visible ou LSB détecté")

    except Exception as e:
        result.update({
            "success": False,
            "score": 0,
            "label": "Erreur",
            "color": "orange",
            "watermark_type": None,
            "watermark_origin": "unknown",
            "detection_level": "none",
        })
        result["details"].append(f"Erreur analyse image : {str(e)}")

    return result


# ================================================================
# ROUTES API - AUDIO
# ================================================================

@app.post("/watermark-audio/detect")
async def detect_audio(
    media: UploadFile = File(...),
    manifest: UploadFile | None = File(None)
):
    """Détecte la présence d'un watermark C2PA dans un fichier audio."""
    filepath, ext = await save_upload(media)

    manifest_path = None
    if manifest and manifest.filename:
        manifest_path = filepath + ".c2pa.json"
        with open(manifest_path, "wb") as f:
            shutil.copyfileobj(manifest.file, f)

    try:
        result = verify_audio_watermark(filepath, media.filename, manifest_path)
        return JSONResponse(result)
    finally:
        # FIX #3 : safe_cleanup gère None correctement
        safe_cleanup(filepath, manifest_path)


@app.post("/watermark-audio/add")
async def add_audio(media: UploadFile = File(...)):
    """Applique un watermark C2PA invisible sur un fichier audio."""
    filepath, ext = await save_upload(media)

    os.makedirs(OUTPUT_FOLDER, exist_ok=True)

    # FIX #2 : output_path sans filename original
    output_filename = f"wm_{uuid.uuid4()}.{ext}"
    output_path = os.path.join(OUTPUT_FOLDER, output_filename)
    manifest_json_path = output_path + ".c2pa.json"

    try:
        apply_audio_watermark(filepath, output_path)

        return JSONResponse({
            "success": True,
            "fichier": media.filename,
            "type_media": "audio",
            "output": output_path,
            "download_url": "/" + output_path.replace("\\", "/"),
            "watermark_applied": True,
            "watermark_type": "audio_metadata_c2pa",
            "watermark_origin": "system_metadata",
            "detection_level": "certain",
            "date_analyse": datetime.now().isoformat()
        })

    except Exception as e:
        # Nettoyage en cas d'erreur
        safe_cleanup(output_path, manifest_json_path)
        return JSONResponse({
            "success": False,
            "fichier": media.filename,
            "type_media": "audio",
            "output": None,
            "details": [str(e)],
            "date_analyse": datetime.now().isoformat()
        }, status_code=500)

    finally:
        safe_cleanup(filepath)


# ================================================================
# ROUTES API - IMAGE
# ================================================================

@app.post("/watermark-image/detect")
async def detect_image(
    media: UploadFile = File(...),
    manifest: UploadFile | None = File(None)
):
    """Détecte la présence d'un watermark C2PA dans une image."""
    filepath, ext = await save_upload(media)

    manifest_path = None
    if manifest and manifest.filename:
        manifest_path = filepath + ".c2pa.json"
        with open(manifest_path, "wb") as f:
            shutil.copyfileobj(manifest.file, f)

    try:
        result = verify_image_watermark(filepath, media.filename, manifest_path)
        return JSONResponse(result)
    finally:
        safe_cleanup(filepath, manifest_path)


@app.post("/watermark-image/add")
async def add_image(media: UploadFile = File(...)):
    """Applique un watermark visible + manifeste JSON C2PA sur une image."""
    filepath, ext = await save_upload(media)

    os.makedirs(OUTPUT_FOLDER, exist_ok=True)

    # FIX #2 : output_path sans filename original
    output_filename = f"wm_{uuid.uuid4()}.{ext}"
    output_path = os.path.join(OUTPUT_FOLDER, output_filename)
    manifest_json_path = output_path + ".c2pa.json"

    try:
        apply_image_watermark(filepath, output_path)

        return JSONResponse({
            "success": True,
            "fichier": media.filename,
            "type_media": "image",
            "output": output_path,
            "download_url": "/" + output_path.replace("\\", "/"),
            "watermark_applied": True,
            "watermark_type": "visible_text_watermark",
            "watermark_origin": "system_visible",
            "detection_level": "certain",
            "date_analyse": datetime.now().isoformat()
        })

    except Exception as e:
        safe_cleanup(output_path, manifest_json_path)
        return JSONResponse({
            "success": False,
            "fichier": media.filename,
            "type_media": "image",
            "output": None,
            "details": [str(e)],
            "date_analyse": datetime.now().isoformat()
        }, status_code=500)

    finally:
        safe_cleanup(filepath)


# ================================================================
# HEALTH CHECK
# ================================================================

@app.get("/health")
async def health():
    """Endpoint de santé du service."""
    return {
        "service": "watermark_service",
        "status": "ok",
        "port": 5002,
        "mutagen_available": MUTAGEN_OK,
        "opencv_available": OPENCV_OK
    }


# ================================================================
# LANCEMENT DIRECT
# ================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "services.watermark_service:app",
        host="0.0.0.0",
        port=5002,
        reload=True
    )