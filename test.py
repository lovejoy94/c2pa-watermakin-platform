# ================================================================
# FICHIER  : test.py
# ROLE     : Tests automatisés de tous les services MediaTrust
# LANCER   : python test.py
# PRÉREQUIS: Tous les services doivent être lancés
# ================================================================

import requests
import os
import json
import sys
from datetime import datetime

# ================================================================
# CONFIGURATION
# ================================================================

BASE_URL      = "http://localhost:5000"
SCORE_URL     = "http://localhost:5001"
WATERMARK_URL = "http://localhost:5002"
HASH_URL      = "http://localhost:5003"
C2PA_URL      = "http://localhost:5004"
WM_VIDEO_URL  = "http://localhost:5005"
WM_DOC_URL    = "http://localhost:5006"

# Fichier de test — place une image JPG dans le même dossier que test.py

TEST_IMAGE    = "test_image.png"
TEST_AUDIO    = "test_audio.mp3"
TEST_VIDEO    = "test_video.mp4"
TEST_PDF      = "test_doc.pdf"

# ================================================================
# HELPERS
# ================================================================

PASS  = "✅"
FAIL  = "❌"
WARN  = "⚠️"

results = []


def log(label: str, ok: bool, detail: str = ""):
    status = PASS if ok else FAIL
    line   = f"{status} {label}"
    if detail:
        line += f" — {detail}"
    print(line)
    results.append({"label": label, "ok": ok, "detail": detail})


def section(title: str):
    print(f"\n{'='*55}")
    print(f"  {title}")
    print(f"{'='*55}")


def get_test_file(filename: str) -> str | None:
    """Retourne le chemin du fichier de test s'il existe."""
    path = os.path.join(os.path.dirname(__file__), filename)
    return path if os.path.exists(path) else None


# ================================================================
# 1. HEALTH CHECKS
# ================================================================

def test_health():
    section("1. HEALTH CHECKS")

    services = [
        ("Gateway      (5000)", BASE_URL),
        ("Score        (5001)", SCORE_URL),
        ("Watermark    (5002)", WATERMARK_URL),
        ("Hash         (5003)", HASH_URL),
        ("C2PA         (5004)", C2PA_URL),
        ("WM Video     (5005)", WM_VIDEO_URL),
        ("WM Document  (5006)", WM_DOC_URL),
    ]

    for name, url in services:
        try:
            r = requests.get(f"{url}/health", timeout=5)
            ok = r.status_code == 200 and r.json().get("status") == "ok"
            log(f"Health {name}", ok, f"HTTP {r.status_code}")
        except Exception as e:
            log(f"Health {name}", False, str(e))


# ================================================================
# 2. HASH SERVICE
# ================================================================

def test_hash():
    section("2. HASH SERVICE")

    filepath = get_test_file(TEST_IMAGE)
    if not filepath:
        log("Hash /hash", False, f"Fichier {TEST_IMAGE} introuvable")
        return None

    # Test /hash
    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{HASH_URL}/hash",
                files={"media": (TEST_IMAGE, f)},
                timeout=15
            )
        data = r.json()
        ok   = r.status_code == 200 and data.get("success") and data.get("sha256")
        log("Hash /hash", ok, f"sha256={data.get('sha256', '')[:16]}...")
    except Exception as e:
        log("Hash /hash", False, str(e))
        data = {}

    # Test /sign
    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{HASH_URL}/sign",
                files={"media": (TEST_IMAGE, f)},
                timeout=15
            )
        d  = r.json()
        ok = r.status_code == 200 and d.get("success") and d.get("signature")
        log("Hash /sign", ok, f"algo={d.get('signature_algorithm', 'N/A')}")
    except Exception as e:
        log("Hash /sign", False, str(e))

    return data


# ================================================================
# 3. C2PA SERVICE
# ================================================================

def test_c2pa():
    section("3. C2PA SERVICE")

    filepath = get_test_file(TEST_IMAGE)
    if not filepath:
        log("C2PA /c2pa", False, f"Fichier {TEST_IMAGE} introuvable")
        return None

    # Test /c2pa (analyse)
    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{C2PA_URL}/c2pa",
                files={"media": (TEST_IMAGE, f)},
                timeout=30
            )
        data = r.json()
        ok   = r.status_code == 200 and data.get("success") is not None
        log(
            "C2PA /c2pa",
            ok,
            f"certified={data.get('c2pa_certified')} | manifest={data.get('has_manifest')} | tool_available={data.get('c2pa_tool_available')}"
        )
    except Exception as e:
        log("C2PA /c2pa", False, str(e))
        data = {}

    # Test /c2pa/sign
    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{C2PA_URL}/c2pa/sign",
                files={"media": (TEST_IMAGE, f)},
                timeout=30
            )
        d  = r.json()
        ok = r.status_code == 200 and d.get("success")
        log("C2PA /c2pa/sign", ok, f"has_manifest={d.get('has_manifest')} | certified={d.get('c2pa_certified')}")
    except Exception as e:
        log("C2PA /c2pa/sign", False, str(e))

    return data


# ================================================================
# 4. WATERMARK SERVICE — IMAGE
# ================================================================

def test_watermark_image():
    section("4. WATERMARK SERVICE — IMAGE")

    filepath = get_test_file(TEST_IMAGE)
    if not filepath:
        log("Watermark image detect", False, f"Fichier {TEST_IMAGE} introuvable")
        return None

    # Détection
    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{WATERMARK_URL}/watermark-image/detect",
                files={"media": (TEST_IMAGE, f)},
                timeout=30
            )
        data = r.json()
        ok   = r.status_code == 200 and data.get("success")
        log(
            "Watermark image /detect",
            ok,
            f"found={data.get('watermark_found')} | confidence={data.get('wm_confidence', data.get('confidence', 0))}%"
        )
    except Exception as e:
        log("Watermark image /detect", False, str(e))
        data = {}

    # Ajout watermark
    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{WATERMARK_URL}/watermark-image/add",
                files={"media": (TEST_IMAGE, f)},
                timeout=30
            )
        d  = r.json()
        ok = r.status_code == 200 and d.get("success")
        log("Watermark image /add", ok, f"output={d.get('output', 'N/A')}")
    except Exception as e:
        log("Watermark image /add", False, str(e))

    return data


# ================================================================
# 5. WATERMARK SERVICE — AUDIO
# ================================================================

def test_watermark_audio():
    section("5. WATERMARK SERVICE — AUDIO")

    filepath = get_test_file(TEST_AUDIO)
    if not filepath:
        log("Watermark audio", False, f"Fichier {TEST_AUDIO} introuvable — test ignoré")
        return

    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{WATERMARK_URL}/watermark-audio/detect",
                files={"media": (TEST_AUDIO, f)},
                timeout=30
            )
        data = r.json()
        ok   = r.status_code == 200 and data.get("success")
        log("Watermark audio /detect", ok, f"found={data.get('watermark_found')}")
    except Exception as e:
        log("Watermark audio /detect", False, str(e))

    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{WATERMARK_URL}/watermark-audio/add",
                files={"media": (TEST_AUDIO, f)},
                timeout=30
            )
        d  = r.json()
        ok = r.status_code == 200 and d.get("success")
        log("Watermark audio /add", ok, f"output={d.get('output', 'N/A')}")
    except Exception as e:
        log("Watermark audio /add", False, str(e))


# ================================================================
# 6. WATERMARK SERVICE — VIDEO
# ================================================================

def test_watermark_video():
    section("6. WATERMARK SERVICE — VIDEO")

    filepath = get_test_file(TEST_VIDEO)
    if not filepath:
        log("Watermark video", False, f"Fichier {TEST_VIDEO} introuvable — test ignoré")
        return

    print(f"  {WARN}  Analyse vidéo en cours (toutes les frames)... patience")

    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{WM_VIDEO_URL}/watermark-video/detect",
                files={"media": (TEST_VIDEO, f)},
                timeout=120   # vidéo peut être longue
            )
        data = r.json()
        ok   = r.status_code == 200 and data.get("success")
        log(
            "Watermark video /detect",
            ok,
            f"found={data.get('watermark_found')} | frames={data.get('frames_analyzed', 'N/A')}"
        )
    except Exception as e:
        log("Watermark video /detect", False, str(e))

    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{WM_VIDEO_URL}/watermark-video/add",
                files={"media": (TEST_VIDEO, f)},
                timeout=300   # watermark vidéo très long
            )
        d  = r.json()
        ok = r.status_code == 200 and d.get("success")
        log("Watermark video /add", ok, f"output={d.get('output', 'N/A')}")
    except Exception as e:
        log("Watermark video /add", False, str(e))


# ================================================================
# 7. WATERMARK SERVICE — DOCUMENT
# ================================================================

def test_watermark_document():
    section("7. WATERMARK SERVICE — DOCUMENT")

    filepath = get_test_file(TEST_PDF)
    if not filepath:
        log("Watermark document", False, f"Fichier {TEST_PDF} introuvable — test ignoré")
        return

    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{WM_DOC_URL}/watermark-document/detect",
                files={"media": (TEST_PDF, f)},
                timeout=30
            )
        data = r.json()
        ok   = r.status_code == 200 and data.get("success")
        log("Watermark doc /detect", ok, f"found={data.get('watermark_found')}")
    except Exception as e:
        log("Watermark doc /detect", False, str(e))

    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{WM_DOC_URL}/watermark-document/add",
                files={"media": (TEST_PDF, f)},
                timeout=30
            )
        d  = r.json()
        ok = r.status_code == 200 and d.get("success")
        log("Watermark doc /add", ok, f"output={d.get('output', 'N/A')}")
    except Exception as e:
        log("Watermark doc /add", False, str(e))


# ================================================================
# 8. SCORE SERVICE
# ================================================================

def test_score():
    section("8. SCORE SERVICE")

    # Test avec un payload complet simulé
    payload = {
        "fichier": "test.jpg",
        "hash": {
            "success": True,
            "sha256": "abc123",
            "already_known": False,
            "modified": False,
            "error": None
        },
        "c2pa": {
            "success": True,
            "has_manifest": False,
            "c2pa_certified": False,
            "ai_generated": False,
            "modifications": [],
            "error": None
        },
        "watermark": {
            "success": True,
            "watermark_found": False,
            "confidence": 0,
            "error": None
        },
        "signature": {
            "success": True,
            "signature_valid": True,
            "error": None
        }
    }

    # Cas 1 : hash valide uniquement → score attendu 35 + 15 (signature) = 50
    try:
        r  = requests.post(f"{SCORE_URL}/score", json=payload, timeout=10)
        d  = r.json()
        ok = r.status_code == 200 and d.get("success")
        log(
            "Score hash seul",
            ok,
            f"score={d.get('score')} | label={d.get('label')} | decision={d.get('decision')}"
        )
        score_attendu = 50  # 35 hash + 15 signature
        log(
            "Score valeur attendue (50)",
            d.get("score") == score_attendu,
            f"obtenu={d.get('score')} | attendu={score_attendu}"
        )
    except Exception as e:
        log("Score hash seul", False, str(e))

    # Cas 2 : tout valide → score attendu 100
    payload_full = {
        "fichier": "test.jpg",
        "hash":      {"success": True, "sha256": "abc", "already_known": False, "modified": False, "error": None},
        "c2pa":      {"success": True, "has_manifest": True, "c2pa_certified": True, "ai_generated": False, "modifications": [], "error": None},
        "watermark": {"success": True, "watermark_found": True, "confidence": 95, "error": None},
        "signature": {"success": True, "signature_valid": True, "error": None}
    }

    try:
        r  = requests.post(f"{SCORE_URL}/score", json=payload_full, timeout=10)
        d  = r.json()
        ok = r.status_code == 200 and d.get("score") == 100
        log(
            "Score tout valide (100)",
            ok,
            f"score={d.get('score')} | label={d.get('label')} | decision={d.get('decision')}"
        )
    except Exception as e:
        log("Score tout valide", False, str(e))

    # Cas 3 : rien valide → score attendu 0
    payload_zero = {
        "fichier": "test.jpg",
        "hash":      {"success": True, "sha256": "abc", "already_known": False, "modified": True,  "error": None},
        "c2pa":      {"success": True, "has_manifest": False, "c2pa_certified": False, "ai_generated": False, "modifications": [], "error": None},
        "watermark": {"success": True, "watermark_found": False, "confidence": 0, "error": None},
        "signature": {"success": False, "signature_valid": False, "error": "Erreur"}
    }

    try:
        r  = requests.post(f"{SCORE_URL}/score", json=payload_zero, timeout=10)
        d  = r.json()
        ok = r.status_code == 200 and d.get("score") == 0
        log(
            "Score rien valide (0)",
            ok,
            f"score={d.get('score')} | label={d.get('label')} | decision={d.get('decision')}"
        )
    except Exception as e:
        log("Score rien valide", False, str(e))


# ================================================================
# 9. GATEWAY — ANALYSE COMPLÈTE
# ================================================================

def test_analyze():
    section("9. GATEWAY — ANALYSE COMPLÈTE /analyze")

    filepath = get_test_file(TEST_IMAGE)
    if not filepath:
        log("Gateway /analyze", False, f"Fichier {TEST_IMAGE} introuvable")
        return

    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{BASE_URL}/analyze",
                files={"media": (TEST_IMAGE, f)},
                timeout=60
            )
        data = r.json()
        ok   = r.status_code == 200 and data.get("success")

        log("Gateway /analyze", ok, f"id={data.get('id')} | score={data.get('score')}")
        log("Champ original_filename", bool(data.get("original_filename")), data.get("original_filename", "manquant"))
        log("Champ tools_used liste",  isinstance(data.get("tools_used"), list), str(data.get("tools_used")))
        log("Champ report_url",        bool(data.get("report_url")), data.get("report_url", "manquant"))
        log("Champ sha256",            bool(data.get("sha256")), data.get("sha256", "")[:16] + "...")

    except Exception as e:
        log("Gateway /analyze", False, str(e))


# ================================================================
# 10. GATEWAY — PROTECTION
# ================================================================

def test_protect():
    section("10. GATEWAY — PROTECTION /protect-media")

    # On a besoin d'un fichier déjà dans outputs/
    # On réutilise le fichier test copié lors de /analyze
    filepath = get_test_file(TEST_IMAGE)
    if not filepath:
        log("Gateway /protect-media", False, f"Fichier {TEST_IMAGE} introuvable")
        return

    # D'abord analyser pour avoir un fichier dans outputs/
    try:
        with open(filepath, "rb") as f:
            r = requests.post(
                f"{BASE_URL}/analyze",
                files={"media": (TEST_IMAGE, f)},
                timeout=60
            )
        data = r.json()
        fichier    = data.get("fichier")
        type_media = data.get("type_media")

        if not fichier:
            log("Gateway /protect-media", False, "Impossible de récupérer le fichier depuis /analyze")
            return

    except Exception as e:
        log("Gateway /protect-media", False, f"Erreur /analyze préalable : {e}")
        return

    # Test watermark
    try:
        r = requests.post(
            f"{BASE_URL}/protect-media",
            json={"fichier": fichier, "type_media": type_media, "action": "watermark"},
            timeout=30
        )
        d  = r.json()
        ok = r.status_code == 200 and d.get("success")
        log("Protect watermark", ok, f"download_url={d.get('download_url', 'N/A')}")
    except Exception as e:
        log("Protect watermark", False, str(e))

    # Test certify
    try:
        r = requests.post(
            f"{BASE_URL}/protect-media",
            json={"fichier": fichier, "type_media": type_media, "action": "certify"},
            timeout=30
        )
        d  = r.json()
        ok = r.status_code == 200 and d.get("success")
        log("Protect certify", ok, f"c2pa_certified={d.get('c2pa_certified')}")
    except Exception as e:
        log("Protect certify", False, str(e))


# ================================================================
# 11. SÉCURITÉ — FICHIERS INVALIDES
# ================================================================

def test_security():
    section("11. SÉCURITÉ — FICHIERS INVALIDES")

    # Test extension non supportée
    try:
        r = requests.post(
            f"{BASE_URL}/analyze",
            files={"media": ("virus.exe", b"MZ\x90\x00")},
            timeout=10
        )
        ok = r.status_code == 415
        log("Extension .exe refusée", ok, f"HTTP {r.status_code}")
    except Exception as e:
        log("Extension .exe refusée", False, str(e))

    # Test faux JPEG (magic bytes incorrects)
    try:
        r = requests.post(
            f"{C2PA_URL}/c2pa",
            files={"media": ("faux.jpg", b"ceci nest pas une image JPEG")},
            timeout=10
        )
        ok = r.status_code == 422
        log("Faux JPEG refusé (magic bytes)", ok, f"HTTP {r.status_code}")
    except Exception as e:
        log("Faux JPEG refusé (magic bytes)", False, str(e))

    # Test fichier vide
    try:
        r = requests.post(
            f"{BASE_URL}/analyze",
            files={"media": ("vide.jpg", b"")},
            timeout=10
        )
        ok = r.status_code in [400, 415, 422]
        log("Fichier vide refusé", ok, f"HTTP {r.status_code}")
    except Exception as e:
        log("Fichier vide refusé", False, str(e))


# ================================================================
# 12. HISTORIQUE
# ================================================================

def test_history():
    section("12. HISTORIQUE /api/history")

    try:
        r    = requests.get(f"{BASE_URL}/api/history", timeout=10)
        data = r.json()
        ok   = r.status_code == 200 and data.get("success")
        log(
            "GET /api/history",
            ok,
            f"total={data.get('total', 0)} analyses"
        )

        # Vérifie que tools_used est bien une liste dans chaque entrée
        analyses = data.get("analyses", [])
        if analyses:
            first    = analyses[0]
            ok_tools = isinstance(first.get("tools_used"), list)
            log("tools_used est une liste", ok_tools, str(first.get("tools_used")))
            ok_date  = bool(first.get("date_analyse"))
            log("date_analyse présente",    ok_date,  first.get("date_analyse", "manquant"))

    except Exception as e:
        log("GET /api/history", False, str(e))


# ================================================================
# RÉSUMÉ FINAL
# ================================================================

def print_summary():
    section("RÉSUMÉ FINAL")

    total  = len(results)
    passed = sum(1 for r in results if r["ok"])
    failed = total - passed

    print(f"\n  Total  : {total}")
    print(f"  {PASS} Réussis : {passed}")
    print(f"  {FAIL} Échoués : {failed}")

    if failed > 0:
        print(f"\n  Tests échoués :")
        for r in results:
            if not r["ok"]:
                print(f"    {FAIL} {r['label']} — {r['detail']}")

    note = round((passed / total) * 100) if total > 0 else 0
    print(f"\n  Score : {note}%")
    print()


# ================================================================
# MAIN
# ================================================================

if __name__ == "__main__":
    print(f"\n{'='*55}")
    print(f"  MediaTrust — Tests automatisés")
    print(f"  {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
    print(f"{'='*55}")

    # Vérifie que les fichiers de test existent
    print(f"\n  Fichiers de test :")
    for fname in [TEST_IMAGE, TEST_AUDIO, TEST_VIDEO, TEST_PDF]:
        path = get_test_file(fname)
        status = PASS if path else WARN
        print(f"  {status} {fname}")

    # Lance tous les tests
    test_health()
    test_hash()
    test_c2pa()
    test_watermark_image()
    test_watermark_audio()
    test_watermark_video()
    test_watermark_document()
    test_score()
    test_analyze()
    test_protect()
    test_security()
    test_history()

    print_summary()