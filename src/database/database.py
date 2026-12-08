
import sqlite3
import uuid
import math
from pathlib import Path
from datetime import datetime

from ..chemins import chemin_env
from .photos import nettoyer_photo

PROJECT_DIR = chemin_env(
    "METEOGUARD_PROJECT_DIR", Path(__file__).resolve().parents[2]
)

DB_DIR = PROJECT_DIR / "data" / "processed"
DB_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = chemin_env("METEOGUARD_DB_PATH", DB_DIR / "signalements.db")

PHOTO_DIR = chemin_env(
    "METEOGUARD_PHOTO_DIR", PROJECT_DIR / "data" / "uploads" / "signalements"
)
PHOTO_DIR.mkdir(parents=True, exist_ok=True)

MAX_PHOTO_SIZE = 5 * 1024 * 1024

EXTENSIONS_AUTORISEES = (".jpg", ".jpeg", ".png", ".webp")


def enregistrer_photo(contenu_photo, nom_original):

    if contenu_photo is None:
        return None

    if not isinstance(contenu_photo, (bytes, bytearray)):
        raise ValueError("Contenu de la photo invalide.")

    if len(contenu_photo) == 0:
        raise ValueError("La photo est vide.")

    if len(contenu_photo) > MAX_PHOTO_SIZE:
        raise ValueError("La photo dépasse la taille maximale de 5 Mo.")

    extension = Path(nom_original).suffix.lower()

    if extension not in EXTENSIONS_AUTORISEES:
        raise ValueError("Format de photo non autorisé.")

    signatures = {
        ".jpg": contenu_photo.startswith(b"\xff\xd8\xff"),
        ".jpeg": contenu_photo.startswith(b"\xff\xd8\xff"),
        ".png": contenu_photo.startswith(b"\x89PNG\r\n\x1a\n"),
        ".webp": (
            len(contenu_photo) >= 12
            and contenu_photo[:4] == b"RIFF"
            and contenu_photo[8:12] == b"WEBP"
        )
    }

    if not signatures[extension]:
        raise ValueError("Le contenu ne correspond pas au format annoncé.")

    # Ré-encodage sans EXIF, GPS, profil ICC ni bloc texte : l'original
    # n'est jamais écrit sur le disque. Un refus lève ValueError avant
    # toute écriture.
    contenu_photo, extension = nettoyer_photo(contenu_photo)

    nom_photo = uuid.uuid4().hex + "." + extension
    chemin_photo = PHOTO_DIR / nom_photo

    try:
        with open(chemin_photo, "wb") as fichier:
            fichier.write(contenu_photo)

        try:
            chemin_relatif = chemin_photo.relative_to(PROJECT_DIR)
        except ValueError:
            # PHOTO_DIR peut être surchargé hors de PROJECT_DIR.
            chemin_relatif = chemin_photo

        return str(chemin_relatif).replace("\\", "/")

    except OSError as erreur:
        raise RuntimeError(
            "Erreur lors de l'enregistrement de la photo."
        ) from erreur


def creer_base():

    connexion = sqlite3.connect(DB_PATH)

    try:
        connexion.execute("PRAGMA foreign_keys = ON")

        curseur = connexion.cursor()

        curseur.execute("""
            CREATE TABLE IF NOT EXISTS signalements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reference TEXT NOT NULL UNIQUE,
                type_signalement TEXT NOT NULL
                    CHECK (type_signalement IN ('inondation', 'route_affectee')),
                localisation TEXT NOT NULL,
                latitude REAL,
                longitude REAL,
                description TEXT NOT NULL,
                photo_path TEXT,
                troncon_ref TEXT,
                date_signalement TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                statut TEXT NOT NULL DEFAULT 'recue'
                    CHECK (statut IN ('recue', 'validee', 'rejetee', 'a_completer'))
            )
        """)

        curseur.execute("""
            CREATE TABLE IF NOT EXISTS actions_administrateur (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                signalement_id INTEGER NOT NULL,
                administrateur TEXT NOT NULL,
                action TEXT NOT NULL
                    CHECK (action IN ('validation', 'rejet', 'demande_complement')),
                commentaire TEXT,
                date_action TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (signalement_id)
                    REFERENCES signalements(id)
                    ON DELETE CASCADE
            )
        """)

        connexion.commit()

        return str(DB_PATH)

    except sqlite3.Error:
        connexion.rollback()
        raise

    finally:
        connexion.close()


def ajouter_signalement(type_signalement, localisation, description,
                        latitude=None, longitude=None, photo_path=None,
                        troncon_ref=None):

    if type_signalement not in ("inondation", "route_affectee"):
        raise ValueError("Type de signalement invalide.")

    if not isinstance(localisation, str) or not localisation.strip():
        raise ValueError("La localisation est obligatoire.")

    if not isinstance(description, str) or not description.strip():
        raise ValueError("La description est obligatoire.")

    if (latitude is None) != (longitude is None):
        raise ValueError("Les deux coordonnées doivent être fournies ensemble.")

    if latitude is not None:
        try:
            if isinstance(latitude, bool) or isinstance(longitude, bool):
                raise ValueError

            latitude = float(latitude)
            longitude = float(longitude)

        except (ValueError, TypeError):
            raise ValueError("Coordonnées invalides.")

        if not math.isfinite(latitude) or not -90 <= latitude <= 90:
            raise ValueError("Latitude invalide.")

        if not math.isfinite(longitude) or not -180 <= longitude <= 180:
            raise ValueError("Longitude invalide.")

    reference = (
        "SG-" + datetime.now().strftime("%Y%m%d")
        + "-" + uuid.uuid4().hex[:6].upper()
    )

    connexion = sqlite3.connect(DB_PATH)

    try:
        curseur = connexion.cursor()

        curseur.execute("""
            INSERT INTO signalements (
                reference,
                type_signalement,
                localisation,
                latitude,
                longitude,
                description,
                photo_path,
                troncon_ref
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            reference,
            type_signalement,
            localisation.strip(),
            latitude,
            longitude,
            description.strip(),
            photo_path,
            troncon_ref
        ))

        connexion.commit()

        return reference

    except sqlite3.Error:
        connexion.rollback()
        raise

    finally:
        connexion.close()


def afficher_signalements():

    connexion = sqlite3.connect(DB_PATH)

    try:
        curseur = connexion.cursor()

        curseur.execute("""
            SELECT id, reference, type_signalement, localisation,
                   description, date_signalement, statut
            FROM signalements
            ORDER BY date_signalement DESC, id DESC
        """)

        return curseur.fetchall()

    finally:
        connexion.close()


def lister_signalements_complets():

    connexion = sqlite3.connect(DB_PATH)

    try:
        curseur = connexion.cursor()

        curseur.execute("""
            SELECT id, reference, type_signalement, localisation,
                   description, date_signalement, statut,
                   latitude, longitude, photo_path, troncon_ref
            FROM signalements
            ORDER BY date_signalement DESC, id DESC
        """)

        return curseur.fetchall()

    finally:
        connexion.close()


def traiter_signalement(signalement_id, administrateur, action,
                         commentaire=None):

    correspondance = {
        "validation": "validee",
        "rejet": "rejetee",
        "demande_complement": "a_completer"
    }

    if action not in correspondance:
        raise ValueError("Action invalide.")

    if not isinstance(administrateur, str) or not administrateur.strip():
        raise ValueError("Le nom de l'administrateur est obligatoire.")

    connexion = sqlite3.connect(DB_PATH)
    connexion.execute("PRAGMA foreign_keys = ON")

    try:
        curseur = connexion.cursor()

        curseur.execute(
            "SELECT id FROM signalements WHERE id = ?",
            (signalement_id,)
        )

        if curseur.fetchone() is None:
            raise ValueError("Signalement introuvable.")

        nouveau_statut = correspondance[action]

        curseur.execute("""
            UPDATE signalements
            SET statut = ?
            WHERE id = ?
        """, (nouveau_statut, signalement_id))

        curseur.execute("""
            INSERT INTO actions_administrateur (
                signalement_id, administrateur, action, commentaire
            )
            VALUES (?, ?, ?, ?)
        """, (
            signalement_id,
            administrateur.strip(),
            action,
            commentaire
        ))

        connexion.commit()

        return nouveau_statut

    except (sqlite3.Error, ValueError):
        connexion.rollback()
        raise

    finally:
        connexion.close()


def afficher_historique(signalement_id):

    connexion = sqlite3.connect(DB_PATH)

    try:
        curseur = connexion.cursor()

        curseur.execute("""
            SELECT administrateur, action, commentaire, date_action
            FROM actions_administrateur
            WHERE signalement_id = ?
            ORDER BY date_action DESC, id DESC
        """, (signalement_id,))

        return curseur.fetchall()

    finally:
        connexion.close()


if __name__ == "__main__":
    creer_base()
