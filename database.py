# ================================================================
# FICHIER  : database.py
# ROLE     : Connexion MySQL + sauvegarde des résultats d'analyse
# ================================================================

from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, Text
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime
import json

# ================================================================
# CONFIGURATION MYSQL (WAMP)
# ================================================================

DB_USER     = "root"
DB_PASSWORD = ""             # vide en local avec WAMP
DB_HOST     = "localhost"
DB_PORT     = "3306"
DB_NAME     = "c2paplatform" # nom exact de ta base

DATABASE_URL = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

# ================================================================
# CONNEXION
# ================================================================

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=3600,
    echo=False
)

Base         = declarative_base()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# ================================================================
# TABLE : verifications
# ================================================================

class Verification(Base):
    __tablename__ = "verifications"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)

    # --------------------------------------------------------
    # INFORMATIONS FICHIER
    # --------------------------------------------------------
    fichier           = Column(String(255), nullable=False)
    type_media        = Column(String(50),  nullable=True)
    original_filename = Column(String(255), nullable=True)  # vrai nom uploadé

    # --------------------------------------------------------
    # HASH
    # --------------------------------------------------------
    sha256        = Column(String(64),  nullable=True)
    already_known = Column(Boolean,     default=False)
    modified      = Column(Boolean,     default=False)

    # --------------------------------------------------------
    # C2PA
    # --------------------------------------------------------
    has_manifest   = Column(Boolean,      default=False)
    c2pa_certified = Column(Boolean,      default=False)
    content_origin = Column(String(100),  default="unknown")
    tools_used     = Column(Text,         nullable=True)   # JSON string
    ai_generated   = Column(Boolean,      default=False)

    # --------------------------------------------------------
    # WATERMARK
    # --------------------------------------------------------
    watermark_found = Column(Boolean,     default=False)
    wm_confidence   = Column(Integer,     default=0)
    watermark_type  = Column(String(100), nullable=True)

    # --------------------------------------------------------
    # SCORE FINAL
    # --------------------------------------------------------
    score    = Column(Integer,    nullable=False)
    label    = Column(String(20), nullable=False)
    color    = Column(String(10), nullable=False)
    decision = Column(String(50), default="NON FIABLE")
    details  = Column(Text,       nullable=True)   # JSON string

    # --------------------------------------------------------
    # DATE
    # --------------------------------------------------------
    date_analyse = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Verification fichier={self.fichier} score={self.score}>"


# ================================================================
# INITIALISATION
# ================================================================

def create_tables():
    """Crée les tables si elles n'existent pas."""
    try:
        Base.metadata.create_all(bind=engine)
        print("Tables créées avec succès")
        return True
    except Exception as e:
        print(f"Erreur création tables : {e}")
        return False


def test_connexion():
    """Teste la connexion MySQL. Retourne True si OK."""
    try:
        conn = engine.connect()
        conn.close()
        print("Connexion MySQL OK")
        return True
    except Exception as e:
        print(f"Erreur connexion : {e}")
        return False


# ================================================================
# SAUVEGARDE D'UNE ANALYSE
# ================================================================

def sauvegarder_analyse(
    fichier: str,
    type_media: str,
    hash_result: dict,
    c2pa_result: dict,
    watermark_result: dict,
    score_result: dict,
    original_filename: str | None = None
) -> int | None:
    """
    Sauvegarde une analyse complète dans la table verifications.
    Retourne l'ID de la ligne insérée.
    """
    db = SessionLocal()

    try:
        # tools_used est une liste → JSON string pour MySQL TEXT
        tools_used_raw = c2pa_result.get("tools_used", [])
        tools_used = (
            json.dumps(tools_used_raw, ensure_ascii=False)
            if tools_used_raw else None
        )

        # details est une liste → JSON string
        details_raw = score_result.get("details", [])
        details = json.dumps(details_raw, ensure_ascii=False) if details_raw else None

        verification = Verification(
            # Fichier
            fichier           = fichier,
            type_media        = type_media,
            original_filename = original_filename or fichier,

            # Hash
            sha256        = hash_result.get("sha256", ""),
            already_known = hash_result.get("already_known", False),
            modified      = hash_result.get("modified", False),

            # C2PA
            has_manifest   = c2pa_result.get("has_manifest", False),
            c2pa_certified = c2pa_result.get("c2pa_certified", False),
            content_origin = c2pa_result.get("content_origin", "unknown"),
            tools_used     = tools_used,
            ai_generated   = c2pa_result.get("ai_generated", False),

            # Watermark
            watermark_found = watermark_result.get("watermark_found", False),
            wm_confidence   = int(watermark_result.get(
                "confidence",
                watermark_result.get("wm_confidence", 0)
            )),
            watermark_type  = watermark_result.get("watermark_type", None),

            # Score
            score    = int(score_result.get("score", 0)),
            label    = score_result.get("label", "Faible"),
            color    = score_result.get("color", "red"),
            decision = score_result.get("decision", "NON FIABLE"),
            details  = details,

            # Date
            date_analyse = datetime.utcnow()
        )

        db.add(verification)
        db.commit()
        db.refresh(verification)

        print(f"Analyse sauvegardée ID={verification.id}")
        return verification.id

    except Exception as e:
        db.rollback()
        print(f"Erreur sauvegarde : {e}")
        return None

    finally:
        db.close()


# ================================================================
# HISTORIQUE
# ================================================================

def get_historique(limite: int = 50) -> list[dict]:
    """
    Retourne les dernières analyses triées par date décroissante.
    Désérialise tools_used et details en listes.
    """
    db = SessionLocal()

    try:
        analyses = (
            db.query(Verification)
            .order_by(Verification.date_analyse.desc())
            .limit(limite)
            .all()
        )

        return [
            {
                "id":               a.id,
                "fichier":          a.fichier,
                "original_filename": a.original_filename,
                "type_media":       a.type_media,

                # Hash
                "sha256":           a.sha256,
                "already_known":    a.already_known,
                "modified":         a.modified,

                # C2PA
                "has_manifest":     a.has_manifest,
                "c2pa_certified":   a.c2pa_certified,
                "content_origin":   a.content_origin,
                "tools_used":       json.loads(a.tools_used) if a.tools_used else [],
                "ai_generated":     a.ai_generated,

                # Watermark
                "watermark_found":  a.watermark_found,
                "wm_confidence":    a.wm_confidence,
                "watermark_type":   a.watermark_type,

                # Score
                "score":    a.score,
                "label":    a.label,
                "color":    a.color,
                "decision": a.decision,
                "details":  json.loads(a.details) if a.details else [],

                # Date
                "date_analyse": (
                    a.date_analyse.strftime("%Y-%m-%d %H:%M:%S")
                    if a.date_analyse else None
                )
            }
            for a in analyses
        ]

    except Exception as e:
        print(f"Erreur historique : {e}")
        return []

    finally:
        db.close()


# ================================================================
# TEST DIRECT
# ================================================================

if __name__ == "__main__":
    print("=" * 40)
    print(" TEST DATABASE")
    print("=" * 40)

    if test_connexion():
        create_tables()
        print("Base prête")
    else:
        print("Démarre WAMP !")