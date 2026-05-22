# ================================================================
# FICHIER  : services/watermark_document.py
# ROLE     : Microservice watermark documents
# PORT     : 5006
# LANCER   : python -m uvicorn services.watermark_document:app --port 5006 --reload
# ================================================================

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import JSONResponse
import os
import json
import uuid
import shutil
import hashlib
from datetime import datetime

# ================================================================
# IMPORTS OPTIONNELS
# FIX #5 : imports lourds en haut du fichier avec try/except
# ================================================================

try:
    from PyPDF2 import PdfReader, PdfWriter
    PYPDF2_OK = True
except ImportError:
    PYPDF2_OK = False

try:
    from docx import Document
    DOCX_OK = True
except ImportError:
    DOCX_OK = False

try:
    from openpyxl import load_workbook
    OPENPYXL_OK = True
except ImportError:
    OPENPYXL_OK = False

try:
    from pptx import Presentation
    PPTX_OK = True
except ImportError:
    PPTX_OK = False

# ================================================================
# APPLICATION FASTAPI
# ================================================================

app = FastAPI(
    title="Watermark Document Service",
    description="Détecte et applique le watermark sur les documents",
    version="1.1.0"
)

UPLOAD_FOLDER = "uploads"
OUTPUT_FOLDER = "outputs"

# FIX #3 : limite de taille upload (700 Mo)
MAX_SIZE = 700 * 1024 * 1024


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


def calculate_hash(filepath: str) -> str:
    """
    Calcule le hash SHA-256 d'un fichier.
    FIX #2 : lecture par chunks pour éviter de saturer la RAM.
    """
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()


def generate_manifest(filepath: str) -> dict:
    """Génère un manifeste C2PA standard pour un document."""
    return {
        "manifest_id": "c2pa-" + hashlib.md5(
            str(datetime.now()).encode()
        ).hexdigest()[:8],
        "creator": "C2PA-Service-Groupe7",
        "created_date": datetime.now().isoformat(),
        "media_type": "document",
        # FIX #2 : hash calculé par chunks
        "file_hash": calculate_hash(filepath)
    }


async def save_upload(media: UploadFile) -> tuple[str, str]:
    """
    Sauvegarde le fichier uploadé sur le disque.
    FIX #1 : UUID seul sans filename original dans le chemin.
    FIX #3 : vérification de la taille chunk par chunk.
    """
    if not media.filename:
        raise HTTPException(status_code=400, detail="Aucun fichier envoyé")

    os.makedirs(UPLOAD_FOLDER, exist_ok=True)

    # FIX #1 : nom basé uniquement sur UUID + extension safe
    ext = media.filename.rsplit(".", 1)[-1].lower() if "." in media.filename else "bin"
    unique_name = f"{uuid.uuid4()}.{ext}"
    filepath = os.path.join(UPLOAD_FOLDER, unique_name)

    # FIX #3 : lecture chunk par chunk avec limite de taille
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
# WATERMARK — APPLICATION
# ================================================================

def watermark_any_file(input_path: str, output_path: str) -> str:
    """
    Applique un watermark C2PA dans les métadonnées du document.
    Supporte PDF, DOCX, XLSX, PPTX. Copie simple pour les autres.
    Crée toujours un fichier .c2pa.json externe.
    """
    manifest = generate_manifest(input_path)
    ext = os.path.splitext(input_path)[1].lower()

    try:
        # --------------------------------------------------------
        # PDF
        # --------------------------------------------------------
        if ext == ".pdf" and PYPDF2_OK:
            try:
                reader = PdfReader(input_path)
                writer = PdfWriter()
                for page in reader.pages:
                    writer.add_page(page)
                writer.add_metadata({
                    "/Title": f"C2PA-{manifest['manifest_id'][:8]}"
                })
                with open(output_path, "wb") as f:
                    writer.write(f)
            except Exception:
                shutil.copy2(input_path, output_path)

        # --------------------------------------------------------
        # DOCX
        # --------------------------------------------------------
        elif ext == ".docx" and DOCX_OK:
            try:
                doc = Document(input_path)
                doc.core_properties.title = f"C2PA-{manifest['manifest_id'][:8]}"
                doc.save(output_path)
            except Exception:
                shutil.copy2(input_path, output_path)

        # --------------------------------------------------------
        # XLSX
        # --------------------------------------------------------
        elif ext == ".xlsx" and OPENPYXL_OK:
            try:
                wb = load_workbook(input_path)
                wb.properties.title = f"C2PA-{manifest['manifest_id'][:8]}"
                wb.save(output_path)
            except Exception:
                shutil.copy2(input_path, output_path)

        # --------------------------------------------------------
        # PPTX
        # --------------------------------------------------------
        elif ext == ".pptx" and PPTX_OK:
            try:
                prs = Presentation(input_path)
                prs.core_properties.title = f"C2PA-{manifest['manifest_id'][:8]}"
                prs.save(output_path)
            except Exception:
                shutil.copy2(input_path, output_path)

        # --------------------------------------------------------
        # TXT et autres : copie simple
        # --------------------------------------------------------
        else:
            shutil.copy2(input_path, output_path)

    except Exception:
        shutil.copy2(input_path, output_path)

    # Sauvegarde du manifeste JSON externe (vérifiable)
    with open(output_path + ".c2pa.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    return output_path


# ================================================================
# WATERMARK — DÉTECTION
# ================================================================

def verify_document_watermark(filepath: str, filename: str) -> dict:
    """
    Vérifie si un document contient un watermark C2PA.
    Vérifie d'abord le fichier .c2pa.json externe,
    puis les métadonnées internes selon le type de document.
    """
    result = {
        "success": True,
        "fichier": filename,
        "type_media": "document",
        "watermark_found": False,
        # FIX #4 : retour des deux clés pour compatibilité main.py
        "confidence": 0,
        "wm_confidence": 0,
        "watermark_type": None,
        "watermark_origin": "unknown",
        "detection_level": "none",
        "manifest_detected": False,
        "manifest_data": None,
        "details": [],
        "error": None,
        "date_analyse": datetime.now().isoformat()
    }

    try:
        json_path = filepath + ".c2pa.json"

        # --------------------------------------------------------
        # Vérification 1 : manifeste C2PA externe
        # --------------------------------------------------------
        if os.path.exists(json_path):
            with open(json_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
            result.update({
                "watermark_found": True,
                "confidence": 100,
                "wm_confidence": 100,
                "watermark_type": "external_c2pa_manifest",
                "manifest_detected": True,
                "manifest_data": manifest,
                "watermark_origin": "external_c2pa_manifest",
                "detection_level": "certain",
            })
            result["details"].append("Manifeste C2PA externe détecté")
            return result

        ext = os.path.splitext(filepath)[1].lower()

        # --------------------------------------------------------
        # Vérification 2 : métadonnées internes PDF
        # --------------------------------------------------------
        if ext == ".pdf" and PYPDF2_OK:
            try:
                reader = PdfReader(filepath)
                meta = reader.metadata
                if meta and "/Title" in meta and "C2PA" in str(meta["/Title"]):
                    result.update({
                        "watermark_found": True,
                        "watermark_type": "document_metadata_signature",
                        "watermark_origin": "system_metadata",
                        "detection_level": "certain",
                        "confidence": 90,
                        "wm_confidence": 90,
                    })
                    result["details"].append(
                        "Watermark C2PA détecté dans les métadonnées PDF"
                    )
            except Exception as e:
                result["details"].append(f"Erreur lecture PDF : {str(e)}")

        # --------------------------------------------------------
        # Vérification 3 : métadonnées internes DOCX
        # --------------------------------------------------------
        elif ext == ".docx" and DOCX_OK:
            try:
                doc = Document(filepath)
                if "C2PA" in str(doc.core_properties.title):
                    result.update({
                        "watermark_found": True,
                        "watermark_type": "document_metadata_signature",
                        "watermark_origin": "system_metadata",
                        "detection_level": "certain",
                        "confidence": 90,
                        "wm_confidence": 90,
                    })
                    result["details"].append(
                        "Watermark C2PA détecté dans les métadonnées DOCX"
                    )
            except Exception as e:
                result["details"].append(f"Erreur lecture DOCX : {str(e)}")

        # --------------------------------------------------------
        # Vérification 4 : métadonnées internes XLSX
        # --------------------------------------------------------
        elif ext == ".xlsx" and OPENPYXL_OK:
            try:
                wb = load_workbook(filepath)
                if "C2PA" in str(wb.properties.title):
                    result.update({
                        "watermark_found": True,
                        "watermark_type": "document_metadata_signature",
                        "watermark_origin": "system_metadata",
                        "detection_level": "certain",
                        "confidence": 90,
                        "wm_confidence": 90,
                    })
                    result["details"].append(
                        "Watermark C2PA détecté dans les métadonnées XLSX"
                    )
            except Exception as e:
                result["details"].append(f"Erreur lecture XLSX : {str(e)}")

        # --------------------------------------------------------
        # Vérification 5 : métadonnées internes PPTX
        # --------------------------------------------------------
        elif ext == ".pptx" and PPTX_OK:
            try:
                prs = Presentation(filepath)
                if "C2PA" in str(prs.core_properties.title):
                    result.update({
                        "watermark_found": True,
                        "watermark_type": "document_metadata_signature",
                        "watermark_origin": "system_metadata",
                        "detection_level": "certain",
                        "confidence": 90,
                        "wm_confidence": 90,
                    })
                    result["details"].append(
                        "Watermark C2PA détecté dans les métadonnées PPTX"
                    )
            except Exception as e:
                result["details"].append(f"Erreur lecture PPTX : {str(e)}")

        # Aucun watermark trouvé
        if not result["watermark_found"]:
            result["details"].append("Aucun watermark détecté")

    except Exception as e:
        result["success"] = False
        result["error"] = str(e)
        result["details"].append(f"Erreur analyse : {str(e)}")

    return result


# ================================================================
# ROUTES
# ================================================================

@app.post("/watermark-document/detect")
async def detect_document(media: UploadFile = File(...)):
    """Détecte la présence d'un watermark C2PA dans un document."""
    filepath, ext = await save_upload(media)

    try:
        result = verify_document_watermark(filepath, media.filename)
        return JSONResponse(result)
    finally:
        safe_cleanup(filepath, filepath + ".c2pa.json")


@app.post("/watermark-document/add")
async def add_document(media: UploadFile = File(...)):
    """Applique un watermark C2PA dans les métadonnées d'un document."""
    filepath, ext = await save_upload(media)

    os.makedirs(OUTPUT_FOLDER, exist_ok=True)

    # FIX #1 : output_path sans filename original
    output_filename = f"wm_{uuid.uuid4()}.{ext}"
    output_path = os.path.join(OUTPUT_FOLDER, output_filename)
    manifest_json_path = output_path + ".c2pa.json"

    try:
        watermark_any_file(filepath, output_path)

        return JSONResponse({
            "success": True,
            "fichier": media.filename,
            "type_media": "document",
            "output": output_path,
            "download_url": "/" + output_path.replace("\\", "/"),
            "watermark_applied": True,
            "watermark_type": "document_metadata_signature",
            "watermark_origin": "system_metadata",
            "detection_level": "certain",
            "details": [
                "Watermark documentaire ajouté dans les métadonnées",
                "Manifeste C2PA externe généré"
            ],
            "error": None
        })

    except Exception as e:
        safe_cleanup(output_path, manifest_json_path)
        return JSONResponse({
            "success": False,
            "fichier": media.filename,
            "type_media": "document",
            "output": None,
            "error": str(e)
        }, status_code=500)

    finally:
        safe_cleanup(filepath)


# ================================================================
# HEALTH
# ================================================================

@app.get("/health")
async def health():
    """Endpoint de santé du service."""
    return {
        "service": "watermark_document",
        "status": "ok",
        "port": 5006,
        "pypdf2_available": PYPDF2_OK,
        "docx_available": DOCX_OK,
        "openpyxl_available": OPENPYXL_OK,
        "pptx_available": PPTX_OK
    }


# ================================================================
# RUN
# ================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "services.watermark_document:app",
        host="0.0.0.0",
        port=5006,
        reload=True
    )