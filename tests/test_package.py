"""Tests de scripts/package.py."""

from __future__ import annotations

import zipfile
from pathlib import Path

import scripts.package as package
from scripts.package import creer_zip, est_exclu


def test_est_exclu() -> None:
    assert est_exclu("data/graph.pkl")
    assert est_exclu("data/graph.pkl.json")
    assert est_exclu("data/bench_results.txt")
    assert est_exclu("data/exports/troncons.csv")
    assert est_exclu("data/processed/resultat.csv")
    assert est_exclu("data/uploads/photo.jpg")
    assert est_exclu("data/ranking_cache.csv")
    assert est_exclu("data/road_risk_scores.json")
    assert est_exclu("data/road_risk_scores.backup.json")
    assert est_exclu(".venv/Scripts/python.exe")
    assert est_exclu("src/__pycache__/graph.cpython-312.pyc")
    assert est_exclu("data/signalements.db")
    assert not est_exclu("data/graph.graphml")
    assert not est_exclu("data/ml/score_detection_sentinel1_v2.tif")


def test_zip_contient_l_application_et_exclut_les_caches(tmp_path: Path) -> None:
    """Le zip produit s'ouvre, contient l'application et aucun fichier exclu."""
    racine = tmp_path / "projet"
    for dossier in ("pages", "src/roads", "data/gis", "data/processed", "data/uploads", ".venv"):
        (racine / dossier).mkdir(parents=True)
    (racine / "app.py").write_text("import streamlit\n", encoding="utf-8")
    (racine / "pages" / "Overview.py").write_text("page = True\n", encoding="utf-8")
    (racine / "src" / "roads" / "graph.py").write_text("graph = True\n", encoding="utf-8")
    (racine / "data" / "graph.graphml").write_text("<graphml/>", encoding="utf-8")
    (racine / "data" / "gis" / "susceptibilite_ml.geojson").write_text("{}", encoding="utf-8")
    (racine / "data" / "processed" / "resultat.csv").write_text("x", encoding="utf-8")
    (racine / "data" / "uploads" / "photo.jpg").write_text("x", encoding="utf-8")
    (racine / "data" / "ranking_cache.csv").write_text("x", encoding="utf-8")
    (racine / "data" / "road_risk_scores.json").write_text("{}", encoding="utf-8")
    (racine / "data" / "graph.pkl").write_text("x", encoding="utf-8")
    (racine / "data" / "graph.pkl.json").write_text("{}", encoding="utf-8")
    (racine / "data" / "bench_results.txt").write_text("x", encoding="utf-8")
    (racine / "data" / "signalements.db").write_text("x", encoding="utf-8")
    (racine / ".venv" / "python.exe").write_text("x", encoding="utf-8")
    (racine / "src" / "__pycache__").mkdir()
    (racine / "src" / "__pycache__" / "graph.pyc").write_text("x", encoding="utf-8")

    sortie = tmp_path / "meteoguard.zip"
    inclus = creer_zip(racine, sortie)

    assert "app.py" in inclus
    assert "pages/Overview.py" in inclus
    assert "src/roads/graph.py" in inclus
    assert "data/graph.graphml" in inclus
    assert "data/gis/susceptibilite_ml.geojson" in inclus
    assert not any(
        chemin.startswith(("data/processed/", "data/uploads/", ".venv/"))
        or "__pycache__" in chemin
        or chemin
        in {
            "data/ranking_cache.csv",
            "data/road_risk_scores.json",
            "data/graph.pkl",
            "data/graph.pkl.json",
            "data/bench_results.txt",
            "data/signalements.db",
        }
        for chemin in inclus
    )

    with zipfile.ZipFile(sortie) as archive:
        assert archive.testzip() is None
        noms = archive.namelist()
        assert "meteoguard/app.py" in noms
        assert "meteoguard/pages/Overview.py" in noms
        # Les modules livrés sont syntaxiquement valides : le zip peut être
        # ouvert et l'application démarre ensuite avec ses dépendances.
        for nom in noms:
            if nom.endswith(".py"):
                compile(archive.read(nom).decode("utf-8"), nom, "exec")


def test_main_affiche_nombre_taille_et_gros_fichiers(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Le script affiche le nombre de fichiers, la taille et les fichiers > 1 Mo."""
    racine = tmp_path / "projet"
    racine.mkdir()
    (racine / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (racine / "gros.bin").write_bytes(b"x" * (1024 * 1024 + 1))
    sortie = tmp_path / "sortie.zip"
    monkeypatch.setattr(package, "RACINE_PROJET", racine)
    monkeypatch.setattr(package, "SORTIE", sortie)

    assert package.main() == 0

    affichage = capsys.readouterr().out
    assert "2 fichiers," in affichage
    assert "Mo ->" in affichage
    assert "Fichiers de plus de 1 Mo :" in affichage
    assert "gros.bin" in affichage