# ================================================================
# FICHIER  : config.py
# ROLE     : Configuration centrale du gateway MediaTrust
# ================================================================

import os

# ================================================================
# DOSSIERS
# ================================================================

UPLOAD_FOLDER = "uploads"
OUTPUT_FOLDER = "outputs"
REPORTS_FOLDER = "reports"
MANIFESTS_FOLDER = "manifests"

# ================================================================
# EXTENSIONS AUTORISÉES
# ================================================================

ALLOWED_EXTENSIONS = {
    "image":    ["jpg", "jpeg", "png", "webp"],
    "audio":    ["mp3", "wav"],
    "video":    ["mp4", "avi", "mov", "mkv", "webm"],
    "document": ["pdf", "docx", "xlsx", "pptx", "txt"]
}

# ================================================================
# URLS DES MICROSERVICES
# ================================================================

SERVICES = {
    "score":       "http://localhost:5001",
    "watermark":   "http://localhost:5002",
    "hash":        "http://localhost:5003",
    "c2pa":        "http://localhost:5004",
    "wm_video":    "http://localhost:5005",
    "wm_document": "http://localhost:5006",
}

# ================================================================
# TIMEOUTS
# ================================================================

TIMEOUT_DEFAULT = 45.0   # secondes — appels microservices standard
TIMEOUT_SCORE   = 10.0   # secondes — score service (léger)
TIMEOUT_VIDEO   = 120.0  # secondes — vidéo (analyse longue)