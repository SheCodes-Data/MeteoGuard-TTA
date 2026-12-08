"""Preuve que la suite représentative ne modifie aucun fichier de ``data/``."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
DATA_DIR = RACINE / "data"


def _sha256_fichiers(racine: Path) -> dict[str, str]:
    """SHA-256 de chaque fichier sous ``racine``, indexé par chemin relatif."""
    empreintes: dict[str, str] = {}
    for chemin in sorted(racine.rglob("*")):
        if not chemin.is_file():
            continue
        digest = hashlib.sha256()
        with chemin.open("rb") as fichier:
            for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
                digest.update(bloc)
        empreintes[chemin.relative_to(racine).as_posix()] = digest.hexdigest()
    return empreintes


def test_sous_ensemble_ne_modifie_pas_data() -> None:
    """Graph cache, SQLite, photos, classement et scores restent hors de data."""
    avant = _sha256_fichiers(DATA_DIR)
    environnement = os.environ.copy()
    for nom in (
        "METEOGUARD_GRAPH_CACHE_PATH",
        "METEOGUARD_RANKING_CACHE_PATH",
        "METEOGUARD_RISK_CACHE_PATH",
        "METEOGUARD_DB_PATH",
        "METEOGUARD_PHOTO_DIR",
    ):
        environnement.pop(nom, None)

    commande = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "tests/test_graph_cache.py::test_cache_absent_lit_le_graphml_et_ecrit_pkl_et_json",
        "tests/test_reports.py::test_submit_photo_png_valide",
        "tests/test_photos.py::test_dossier_upload_ne_contient_jamais_l_original",
        "tests/test_cache_isolation.py::test_classement_et_scores_ecrivent_hors_de_data",
    ]
    resultat = subprocess.run(
        commande,
        cwd=RACINE,
        env=environnement,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if resultat.returncode != 0:
        pytest.fail(
            "Le sous-ensemble de tests a échoué :\n"
            f"STDOUT:\n{resultat.stdout}\nSTDERR:\n{resultat.stderr}"
        )

    apres = _sha256_fichiers(DATA_DIR)
    assert apres == avant
