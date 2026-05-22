# ================================================================
# FICHIER  : services/hash_service.py
# ROLE     : Hash SHA-256 + Signature RSA
# PORT     : 5003
# LANCER   : python -m uvicorn services.hash_service:app --port 5003 --reload
# ================================================================

from fastapi import FastAPI, File, UploadFile, HTTPException, Form
from fastapi.responses import JSONResponse
import hashlib
import shutil
import json
import os
import uuid
import base64
from datetime import datetime

from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import serialization, hashes


app = FastAPI(
    title="Hash & Signature Service",
    description="Calcule SHA-256, signe et vérifie les médias",
    version="2.1.0"
)

UPLOAD_FOLDER    = "uploads"
REGISTRY         = "manifests/hash_registry.json"
KEYS_FOLDER      = "keys"
PRIVATE_KEY_PATH = "keys/private_key.pem"
PUBLIC_KEY_PATH  = "keys/public_key.pem"

# FIX #3 : limite de taille upload
MAX_SIZE = 700 * 1024 * 1024


# ================================================================
# CLÉS RSA
# ================================================================

def generate_keys_if_missing():
    """Génère les clés RSA si elles n'existent pas encore."""
    os.makedirs(KEYS_FOLDER, exist_ok=True)

    if os.path.exists(PRIVATE_KEY_PATH) and os.path.exists(PUBLIC_KEY_PATH):
        return

    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048
    )

    public_key = private_key.public_key()

    with open(PRIVATE_KEY_PATH, "wb") as f:
        f.write(
            private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption()
            )
        )

    with open(PUBLIC_KEY_PATH, "wb") as f:
        f.write(
            public_key.public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo
            )
        )


def load_private_key():
    """Charge la clé privée RSA depuis le disque."""
    generate_keys_if_missing()

    with open(PRIVATE_KEY_PATH, "rb") as f:
        return serialization.load_pem_private_key(
            f.read(),
            password=None
        )


def load_public_key():
    """Charge la clé publique RSA depuis le disque."""
    generate_keys_if_missing()

    with open(PUBLIC_KEY_PATH, "rb") as f:
        return serialization.load_pem_public_key(f.read())


# ================================================================
# OUTILS HASH
# ================================================================

def compute_sha256(filepath: str) -> str:
    """Calcule le hash SHA-256 d'un fichier."""
    h = hashlib.sha256()

    with open(filepath, "rb") as f:
        while chunk := f.read(8192):
            h.update(chunk)

    return h.hexdigest()


def load_registry() -> dict:
    """Charge le registre des hashs connus."""
    if os.path.exists(REGISTRY):
        with open(REGISTRY, "r", encoding="utf-8") as f:
            return json.load(f)

    return {}


def save_registry(registry: dict):
    """Sauvegarde le registre des hashs."""
    os.makedirs("manifests", exist_ok=True)

    with open(REGISTRY, "w", encoding="utf-8") as f:
        json.dump(registry, f, indent=2, ensure_ascii=False)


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
        if os.path.exists(filepath):
            os.remove(filepath)
        raise

    return filepath, unique_name


def remove_file(filepath: str):
    """Supprime un fichier sans lever d'exception."""
    try:
        if os.path.exists(filepath):
            os.remove(filepath)
    except OSError:
        pass


# ================================================================
# SIGNATURE RSA
# ================================================================

def sign_hash(sha256: str) -> str:
    """Signe un hash SHA-256 avec la clé privée RSA-PSS."""
    private_key = load_private_key()

    signature = private_key.sign(
        sha256.encode(),
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=padding.PSS.MAX_LENGTH
        ),
        hashes.SHA256()
    )

    return base64.b64encode(signature).decode()


def verify_hash_signature(sha256: str, signature_b64: str) -> bool:
    """Vérifie une signature RSA-PSS sur un hash SHA-256."""
    public_key = load_public_key()

    try:
        signature = base64.b64decode(signature_b64)

        public_key.verify(
            signature,
            sha256.encode(),
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.MAX_LENGTH
            ),
            hashes.SHA256()
        )

        return True

    except Exception:
        return False


# ================================================================
# ROUTE HASH
# ================================================================

@app.post("/hash")
async def compute_hash(media: UploadFile = File(...)):
    """
    Calcule le SHA-256 du fichier et vérifie s'il est déjà connu.
    FIX #2 : modified = filename_changed (logique corrigée)
    """
    filepath, unique_name = await save_upload(media)

    try:
        sha256 = compute_sha256(filepath)
        registry = load_registry()

        already_known = sha256 in registry

        # Vérifie si le nom du fichier a changé pour un hash connu
        filename_changed = (
            already_known and
            registry[sha256]["filename"] != media.filename
        )

        # Enregistre le nouveau fichier dans le registre
        if not already_known:
            registry[sha256] = {
                "filename": media.filename,
                "size": os.path.getsize(filepath),
                "date": datetime.now().isoformat()
            }
            save_registry(registry)

        return JSONResponse({
            "success": True,
            "fichier": media.filename,
            "sha256": sha256,
            "already_known": already_known,
            "filename_changed": filename_changed,
            # FIX #2 : modified reflète réellement si le fichier a changé de nom
            "modified": filename_changed,
            "status": (
                "Fichier connu"
                if already_known
                else "Nouveau fichier enregistré"
            ),
            "error": None
        })

    except Exception as e:
        return JSONResponse({
            "success": False,
            "fichier": media.filename,
            "sha256": "",
            "already_known": False,
            "filename_changed": False,
            "modified": False,
            "status": "Erreur",
            "error": str(e)
        })

    finally:
        remove_file(filepath)


# ================================================================
# ROUTE SIGNATURE
# ================================================================

@app.post("/sign")
async def sign_media(media: UploadFile = File(...)):
    """
    Calcule le SHA-256 et signe le fichier avec RSA-PSS.
    """
    filepath, unique_name = await save_upload(media)

    try:
        sha256    = compute_sha256(filepath)
        signature = sign_hash(sha256)

        return JSONResponse({
            "success": True,
            "fichier": media.filename,
            "sha256": sha256,
            "signature_algorithm": "RSA-PSS-SHA256",
            "signature": signature,
            "signed_by": "C2PA-GROUPE7",
            "signed_at": datetime.now().isoformat(),
            "error": None
        })

    except Exception as e:
        return JSONResponse({
            "success": False,
            "fichier": media.filename,
            "sha256": "",
            "signature": None,
            "error": str(e)
        })

    finally:
        remove_file(filepath)


# ================================================================
# ROUTE VÉRIFICATION SIGNATURE
# ================================================================

@app.post("/verify-signature")
async def verify_signature(
    media: UploadFile = File(...),
    # FIX #4 : signature passée en Form au lieu de query string
    signature: str = Form(...)
):
    """
    Vérifie la signature RSA-PSS d'un fichier.
    FIX #4 : signature reçue via Form (plus sécurisé que query string)
    """
    filepath, unique_name = await save_upload(media)

    try:
        if not signature:
            raise HTTPException(status_code=400, detail="Signature absente")

        sha256 = compute_sha256(filepath)
        valid  = verify_hash_signature(sha256, signature)

        return JSONResponse({
            "success": True,
            "fichier": media.filename,
            "sha256": sha256,
            "signature_valid": valid,
            "verified_by": "C2PA-GROUPE7",
            "error": None
        })

    except HTTPException:
        raise

    except Exception as e:
        return JSONResponse({
            "success": False,
            "fichier": media.filename,
            "sha256": "",
            "signature_valid": False,
            "error": str(e)
        })

    finally:
        remove_file(filepath)


# ================================================================
# HEALTH
# ================================================================

@app.get("/health")
async def health():
    """Vérifie que le service et les clés RSA sont disponibles."""
    generate_keys_if_missing()

    return {
        "service": "hash_service",
        "status": "ok",
        "port": 5003,
        "features": [
            "sha256",
            "rsa_signature",
            "signature_verification"
        ],
        "public_key": PUBLIC_KEY_PATH
    }


# ================================================================
# RUN
# ================================================================

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "services.hash_service:app",
        host="0.0.0.0",
        port=5003,
        reload=True
    )