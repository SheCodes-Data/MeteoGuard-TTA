"""Crée ``dist/meteoguard.zip`` : le projet, sans photos, caches ni secrets.

Usage (depuis la racine du projet) :

    python scripts/package.py

Le zip contient un seul dossier racine ``meteoguard/``. Utiliser ce script
plutôt qu'un zip manuel : il garantit qu'aucune photo de signalement, base de
données, cache ou secret n'est livré par erreur.
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

RACINE_PROJET = Path(__file__).resolve().parents[1]
DOSSIER_ZIP = "meteoguard"
SORTIE = RACINE_PROJET / "dist" / "meteoguard.zip"

#: Dossiers exclus, à n'importe quelle profondeur (nom exact d'un segment).
DOSSIERS_EXCLUS = {
    ".venv", "venv", "env", "__pycache__", ".pytest_cache", ".mypy_cache",
    "dist", ".git",
}
#: Chemins exclus, relatifs à la racine du projet (dossier ou fichier).
CHEMINS_EXCLUS = (
    "data/uploads",
    "data/processed",
    "data/osmnx_cache",
    "data/graph.pkl",
    "data/graph.pkl.json",
    "data/ranking_cache.csv",
    "data/bench_results.txt",
    "data/exports",
    ".streamlit/secrets.toml",
)
#: Fichiers du Pack 3 inclus explicitement s'ils existent (jamais inventés).
FICHIERS_PACK3 = (
    "data/gis/troncons_risque_jointure.csv",
    "data/gis/points_sensibles_routes.geojson",
)
#: Extensions exclues.
EXTENSIONS_EXCLUES = (".pyc", ".pyo", ".db", ".log", ".joblib")


def est_exclu(chemin_relatif: str) -> bool:
    """Indique si un chemin (relatif à la racine, séparateurs ``/`` ou ``\\``) est exclu.

    Les caches du graphe, du classement et des scores RoadRisk sont toujours
    exclus : ils sont recréés au démarrage et ne doivent jamais être livrés
    s'ils sont périmés.
    """
    chemin = chemin_relatif.replace("\\", "/").strip("/")
    segments = chemin.split("/")
    if any(segment in DOSSIERS_EXCLUS for segment in segments):
        return True
    if any(chemin == p or chemin.startswith(p + "/") for p in CHEMINS_EXCLUS):
        return True
    # Caches des scores RoadRisk et du classement : toujours exclus.
    if len(segments) >= 2 and segments[0] == "data" and (
        segments[1].startswith("road_risk_scores")
        or segments[1] == "ranking_cache.csv"
    ):
        return True
    return chemin.endswith(EXTENSIONS_EXCLUES)


def fichiers_a_inclure(racine: Path = RACINE_PROJET) -> list[Path]:
    """Liste triée des fichiers du projet qui doivent être livrés."""
    fichiers = {
        p
        for p in racine.rglob("*")
        if p.is_file()
        and not est_exclu(p.relative_to(racine).as_posix())
    }
    for relatif in FICHIERS_PACK3:
        chemin = racine / relatif
        if chemin.is_file() and not est_exclu(relatif):
            fichiers.add(chemin)
    return sorted(fichiers)


def creer_zip(racine: Path = RACINE_PROJET, sortie: Path = SORTIE) -> list[str]:
    """Écrit le zip et renvoie les chemins inclus (relatifs à la racine)."""
    sortie.parent.mkdir(parents=True, exist_ok=True)
    inclus: list[str] = []
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as archive:
        for fichier in fichiers_a_inclure(racine):
            relatif = fichier.relative_to(racine).as_posix()
            archive.write(fichier, f"{DOSSIER_ZIP}/{relatif}")
            inclus.append(relatif)
    return inclus


def main() -> int:
    inclus = creer_zip(RACINE_PROJET, SORTIE)
    for chemin in inclus:
        print(chemin)
    taille_zip = SORTIE.stat().st_size
    gros_fichiers = [
        (chemin, (RACINE_PROJET / chemin).stat().st_size)
        for chemin in inclus
        if (RACINE_PROJET / chemin).stat().st_size > 1024 * 1024
    ]
    print(f"\n{len(inclus)} fichiers, {taille_zip / (1024 * 1024):.2f} Mo -> {SORTIE}")
    if gros_fichiers:
        print("Fichiers de plus de 1 Mo :")
        for chemin, taille in gros_fichiers:
            print(f"  - {chemin} ({taille / (1024 * 1024):.2f} Mo)")
    else:
        print("Aucun fichier de plus de 1 Mo.")
    print("Pensez à lancer scripts/prechauffer_cache.py sur la machine de démonstration")
    return 0


if __name__ == "__main__":
    sys.exit(main())
