from __future__ import annotations

import src.gis as gis_mod
import src.ml.facade as ml_mod


def test_source_donnees_demo_par_defaut() -> None:
    info = gis_mod.source_donnees()
    assert set(info) == {"susceptibilite", "ml"}
    assert info["susceptibilite"] in {"reelle", "demonstration"}
    assert info["ml"] in {"reel", "demonstration"}


def test_source_donnees_monkeypatch_reel(monkeypatch) -> None:
    # Simule des données réelles chargées.
    monkeypatch.setattr("src.demo.flood.is_available", lambda: True)
    monkeypatch.setattr("src.demo.model.is_available", lambda: True)
    info = gis_mod.source_donnees()
    assert info["susceptibilite"] == "reelle"
    assert info["ml"] == "reel"


def test_source_donnees_monkeypatch_demo(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr("src.demo.flood.is_available", lambda: False)
    # Les rasters ML sont rendus illisibles pour simuler l'absence de données.
    monkeypatch.setattr("src.ml.raster.SCORE_PATH", tmp_path / "score_manquant.tif")
    monkeypatch.setattr("src.ml.raster.CLASS_PATH", tmp_path / "classe_manquante.tif")
    monkeypatch.setattr("src.ml.facade.SCORE_PATH", tmp_path / "score_manquant.tif")
    monkeypatch.setattr("src.ml.facade.CLASS_PATH", tmp_path / "classe_manquante.tif")
    info = ml_mod.source_donnees()
    assert info["susceptibilite"] == "demonstration"
    assert info["ml"] == "demonstration"