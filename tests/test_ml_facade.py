from __future__ import annotations

from pathlib import Path

import src.ml.facade as ml_mod


def test_rasters_ml_disponibles_avec_fichiers_reels() -> None:
    assert ml_mod.rasters_ml_disponibles() is True
    assert ml_mod.is_available() is True


def test_source_donnees_ml_reel_si_rasters_presents() -> None:
    info = ml_mod.source_donnees()
    assert info["ml"] == "reel"


def test_get_model_results_disponible_si_rasters_presents() -> None:
    resultats = ml_mod.get_model_results()
    assert resultats["disponible"] is True


def test_rasters_ml_absents_si_fichier_manquant(monkeypatch, tmp_path: Path) -> None:
    absent = tmp_path / "absent.tif"
    monkeypatch.setattr("src.ml.raster.SCORE_PATH", absent)
    monkeypatch.setattr("src.ml.raster.CLASS_PATH", absent)
    monkeypatch.setattr("src.ml.facade.SCORE_PATH", absent)
    monkeypatch.setattr("src.ml.facade.CLASS_PATH", absent)
    assert ml_mod.rasters_ml_disponibles() is False
    assert ml_mod.source_donnees()["ml"] == "demonstration"


def test_rasters_ml_illisibles_si_fichier_corrompu(monkeypatch, tmp_path: Path) -> None:
    corrompu = tmp_path / "corrompu.tif"
    corrompu.write_bytes(b"ceci n'est pas un raster")
    monkeypatch.setattr("src.ml.raster.SCORE_PATH", corrompu)
    monkeypatch.setattr("src.ml.raster.CLASS_PATH", corrompu)
    monkeypatch.setattr("src.ml.facade.SCORE_PATH", corrompu)
    monkeypatch.setattr("src.ml.facade.CLASS_PATH", corrompu)
    assert ml_mod.rasters_ml_disponibles() is False