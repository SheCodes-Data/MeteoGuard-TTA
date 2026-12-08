"""Renomme les anciennes photos de signalement dont le nom manque le point
avant l'extension (ex. ``abc123jpg`` -> ``abc123.jpg``) et met à jour la
colonne ``photo_path`` de la base SQLite en conséquence.

Usage (depuis la racine du projet) :

    python scripts/renommer_photos.py

Le script est idempotent : s'il n'y a rien à renommer, il ne fait rien.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
PHOTO_DIR = PROJECT_DIR / "data" / "uploads" / "signalements"
DB_PATH = PROJECT_DIR / "data" / "processed" / "signalements.db"

EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")
# Extensions sans le point initial, pour détecter les anciens noms.
EXTENSIONS_SANS_POINT = tuple(ext.lstrip(".") for ext in EXTENSIONS)


def _ancien_nom(nom: str) -> tuple[str, str] | None:
    """Renvoie (nouveau_nom, extension) si le nom doit être renommé."""
    for ext in EXTENSIONS_SANS_POINT:
        if nom.endswith(ext) and "." not in nom:
            # Le nom se termine par l'extension mais n'a pas de point.
            racine = nom[: -len(ext)]
            if not racine:
                return None
            return racine + "." + ext, "." + ext
    return None


def main() -> int:
    if not PHOTO_DIR.is_dir():
        print("Dossier photo introuvable :", PHOTO_DIR)
        return 0

    renommages: list[tuple[str, str]] = []
    for chemin in sorted(PHOTO_DIR.iterdir()):
        if not chemin.is_file():
            continue
        resultat = _ancien_nom(chemin.name)
        if resultat is None:
            continue
        nouveau_nom, _ = resultat
        cible = PHOTO_DIR / nouveau_nom
        if cible.exists():
            print(f"Conflit : {chemin.name} -> {nouveau_nom} (cible existante), ignoré.")
            continue
        chemin.rename(cible)
        ancien_relatif = f"data/uploads/signalements/{chemin.name}"
        nouveau_relatif = f"data/uploads/signalements/{nouveau_nom}"
        renommages.append((ancien_relatif, nouveau_relatif))
        print(f"Renommé : {chemin.name} -> {nouveau_nom}")

    if not renommages:
        print("Aucune photo à renommer.")
        return 0

    if not DB_PATH.is_file():
        print("Base introuvable, chemins non mis à jour :", DB_PATH)
        return 0

    connexion = sqlite3.connect(DB_PATH)
    try:
        curseur = connexion.cursor()
        for ancien, nouveau in renommages:
            curseur.execute(
                "UPDATE signalements SET photo_path = ? WHERE photo_path = ?",
                (nouveau, ancien),
            )
        connexion.commit()
        print(f"{len(renommages)} ligne(s) photo_path mises à jour.")
    except sqlite3.Error as erreur:
        connexion.rollback()
        raise RuntimeError("Erreur lors de la mise à jour de la base.") from erreur
    finally:
        connexion.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
