"""Tests du chargeur des couches GeoJSON de la Géoinformation."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from shapely.geometry import Point, box

from src.gis import loader


def _ecrire(chemin: Path, features: list[dict]) -> None:
    """Écrit une FeatureCollection minimale."""
    chemin.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False),
        encoding="utf-8",
    )


def _feature(niveau: object, geometrie: dict, **proprietes: object) -> dict:
    """Feature GeoJSON de susceptibilité."""
    return {
        "type": "Feature",
        "properties": {"niveau": niveau, **proprietes},
        "geometry": geometrie,
    }


def _polygone(lon_min: float, lat_min: float, lon_max: float, lat_max: float) -> dict:
    """Polygone rectangulaire WGS84."""
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [lon_min, lat_min],
                [lon_max, lat_min],
                [lon_max, lat_max],
                [lon_min, lat_max],
                [lon_min, lat_min],
            ]
        ],
    }


@pytest.fixture(autouse=True)
def _cache_vide() -> None:
    """Vide les caches du chargeur avant chaque test."""
    loader.clear_cache()


def test_chargeur_sans_fichier(tmp_path: Path) -> None:
    """Aucun fichier : résultats vides, jamais d'exception."""
    assert loader.load_susceptibility_polygons("SIG multicritère", directory=tmp_path) == ()
    assert loader.load_susceptibility_polygons("Machine learning", directory=tmp_path) == ()
    assert loader.load_corridor(directory=tmp_path) is None
    assert loader.has_susceptibility("SIG multicritère", directory=tmp_path) is False
    assert loader.has_corridor(directory=tmp_path) is False
    assert loader.corridor_contains(35.6, -5.3, directory=tmp_path) is None


def test_chargeur_lit_les_polygones(tmp_path: Path) -> None:
    """Fichier présent : niveaux, géométries, surfaces et cache."""
    _ecrire(
        tmp_path / "susceptibilite_sig.geojson",
        [
            _feature("Très élevé", _polygone(-5.35, 35.55, -5.25, 35.65)),
            _feature("tres eleve", _polygone(-5.30, 35.56, -5.26, 35.60)),
            _feature("Faible", _polygone(-5.45, 35.70, -5.35, 35.80)),
        ],
    )

    polygones = loader.load_susceptibility_polygons("SIG multicritère", directory=tmp_path)

    assert [polygone.niveau for polygone in polygones] == ["Très élevé", "Très élevé", "Faible"]
    assert all(polygone.surface_km2 > 0 for polygone in polygones)
    assert all(
        polygone.geometry_affichee.area <= polygone.geometry.area + 1e-12
        for polygone in polygones
    )
    assert polygones[0].provisoire is False
    assert loader.has_susceptibility("SIG multicritère", directory=tmp_path) is True
    # Deuxième lecture : même objet, donc cache actif.
    assert loader.load_susceptibility_polygons("SIG multicritère", directory=tmp_path) is polygones


def test_chargeur_ml_provisoire_ignore(tmp_path: Path) -> None:
    """Le fichier ML provisoire est conservé, mais ignoré par la méthode ML."""
    _ecrire(
        tmp_path / "susceptibilite_ml_provisoire.geojson",
        [_feature("Élevé", _polygone(-5.32, 35.55, -5.24, 35.90), LSI=0.71)],
    )

    assert loader.load_susceptibility_polygons("Machine learning", directory=tmp_path) == ()
    assert loader.susceptibility_path("Machine learning", directory=tmp_path) is None
    assert loader.is_provisional("Machine learning", directory=tmp_path) is False
    assert (tmp_path / "susceptibilite_ml_provisoire.geojson").is_file()

    _ecrire(
        tmp_path / "susceptibilite_ml.geojson",
        [
            _feature("Moyen", _polygone(-5.31, 35.56, -5.25, 35.88)),
            _feature("Très élevé", _polygone(-5.30, 35.57, -5.27, 35.68)),
        ],
    )
    loader.clear_cache()
    definitif = loader.load_susceptibility_polygons("Machine learning", directory=tmp_path)

    assert [polygone.niveau for polygone in definitif] == ["Moyen", "Très élevé"]
    assert all(polygone.provisoire is False for polygone in definitif)
    assert loader.is_provisional("Machine learning", directory=tmp_path) is False


def test_niveau_modere_vaut_moyen(tmp_path: Path) -> None:
    """« Modéré » et ses variantes de casse/accents deviennent « Moyen »."""
    _ecrire(
        tmp_path / "susceptibilite_sig.geojson",
        [
            _feature("Modéré", _polygone(-5.35, 35.55, -5.25, 35.65)),
            _feature("MODÉRÉ", _polygone(-5.30, 35.56, -5.26, 35.60)),
            _feature("  moyen ", _polygone(-5.28, 35.57, -5.27, 35.59)),
            _feature("Très Élevé", _polygone(-5.26, 35.57, -5.25, 35.59)),
        ],
    )

    polygones = loader.load_susceptibility_polygons("SIG multicritère", directory=tmp_path)

    assert [polygone.niveau for polygone in polygones] == [
        "Moyen",
        "Moyen",
        "Moyen",
        "Très élevé",
    ]
    assert loader.normaliser_niveau("Modéré") == "Moyen"
    assert loader.normaliser_niveau("MODÉRÉ") == "Moyen"
    assert loader.normaliser_niveau("modere") == "Moyen"
    assert loader.normaliser_niveau("extrême") is None


def test_niveau_inconnu_signale_et_ignore(tmp_path: Path) -> None:
    """Un niveau inconnu avertit, puis est ignoré : la couche reste lisible."""
    _ecrire(
        tmp_path / "susceptibilite_sig.geojson",
        [
            _feature("Extrême", _polygone(-5.35, 35.55, -5.25, 35.65)),
            _feature("Moyen", _polygone(-5.30, 35.56, -5.26, 35.60)),
        ],
    )

    with pytest.warns(UserWarning, match="inconnu"):
        polygones = loader.load_susceptibility_polygons(
            "SIG multicritère", directory=tmp_path
        )

    assert [polygone.niveau for polygone in polygones] == ["Moyen"]
    rapport = loader.susceptibility_report("SIG multicritère", directory=tmp_path)
    assert rapport["niveaux_inconnus"] == ("Extrême",)
    assert rapport["polygones"] == 1
    assert rapport["fichier"] == "susceptibilite_sig.geojson"


def test_ml_final_prioritaire_sans_bandeau(tmp_path: Path) -> None:
    """Le fichier ML définitif est le modèle final ; le provisoire reprend sinon."""
    _ecrire(
        tmp_path / "susceptibilite_ml_provisoire.geojson",
        [_feature("Élevé", _polygone(-5.32, 35.55, -5.24, 35.90), LSI=0.71)],
    )
    _ecrire(
        tmp_path / "susceptibilite_ml.geojson",
        [_feature("Très élevé", _polygone(-5.30, 35.57, -5.27, 35.68))],
    )

    rapport = loader.susceptibility_report("Machine learning", directory=tmp_path)

    assert rapport["fichier"] == "susceptibilite_ml.geojson"
    assert rapport["provisoire"] is False
    assert loader.is_provisional("Machine learning", directory=tmp_path) is False

    (tmp_path / "susceptibilite_ml.geojson").unlink()
    loader.clear_cache()
    repli = loader.susceptibility_report("Machine learning", directory=tmp_path)

    assert repli["fichier"] is None
    assert repli["provisoire"] is False
    assert loader.is_provisional("Machine learning", directory=tmp_path) is False
    assert (tmp_path / "susceptibilite_ml_provisoire.geojson").is_file()


def test_ml_final_ignore_provisoire_meme_plus_recent(tmp_path: Path) -> None:
    """Le modèle final reste prioritaire même si le provisoire est plus récent."""
    _ecrire(
        tmp_path / "susceptibilite_ml.geojson",
        [_feature("Moyen", _polygone(-5.30, 35.57, -5.27, 35.68))],
    )
    provisoire = tmp_path / "susceptibilite_ml_provisoire.geojson"
    _ecrire(
        provisoire,
        [_feature("Très élevé", _polygone(-5.32, 35.55, -5.24, 35.90))],
    )
    os.utime(provisoire, (provisoire.stat().st_atime + 100, provisoire.stat().st_mtime + 100))
    loader.clear_cache()

    polygones = loader.load_susceptibility_polygons("Machine learning", directory=tmp_path)
    rapport = loader.susceptibility_report("Machine learning", directory=tmp_path)

    assert [polygone.niveau for polygone in polygones] == ["Moyen"]
    assert all(polygone.provisoire is False for polygone in polygones)
    assert rapport["fichier"] == "susceptibilite_ml.geojson"
    assert rapport["provisoire"] is False


def test_chargeur_corridor(tmp_path: Path) -> None:
    """Emprise présente : géométrie lue et test d'appartenance exact."""
    _ecrire(tmp_path / "corridor_tta.geojson", [{"type": "Feature", "properties": {}, "geometry": _polygone(-5.40, 35.45, -5.15, 36.00)}])

    corridor = loader.load_corridor(directory=tmp_path)

    assert corridor is not None
    assert corridor.geom_type in {"Polygon", "MultiPolygon"}
    assert loader.has_corridor(directory=tmp_path) is True
    assert loader.corridor_contains(35.60, -5.30, directory=tmp_path) is True
    assert loader.corridor_contains(35.70, -5.60, directory=tmp_path) is False


def test_chargeur_fichiers_invalides(tmp_path: Path) -> None:
    """JSON cassé, sans features, géométrie ou niveau invalides : vide, sans erreur."""
    sig = tmp_path / "susceptibilite_sig.geojson"

    sig.write_text("ceci n'est pas du JSON", encoding="utf-8")
    assert loader.load_susceptibility_polygons("SIG multicritère", directory=tmp_path) == ()

    sig.write_text(json.dumps({"type": "FeatureCollection"}), encoding="utf-8")
    loader.clear_cache()
    assert loader.load_susceptibility_polygons("SIG multicritère", directory=tmp_path) == ()

    _ecrire(
        sig,
        [
            {"type": "Feature", "properties": {"niveau": "Moyen"}, "geometry": "pas une géométrie"},
            {"type": "Feature", "properties": {"niveau": "Moyen"}, "geometry": None},
            _feature(None, _polygone(-5.30, 35.55, -5.25, 35.65)),
            _feature("inconnu", _polygone(-5.30, 35.55, -5.25, 35.65)),
            _feature("Moyen", _polygone(-5.29, 35.56, -5.26, 35.64)),
        ],
    )
    loader.clear_cache()

    with pytest.warns(UserWarning):
        polygones = loader.load_susceptibility_polygons("SIG multicritère", directory=tmp_path)
    assert [polygone.niveau for polygone in polygones] == ["Moyen"]

    (tmp_path / "corridor_tta.geojson").write_text("{", encoding="utf-8")
    assert loader.load_corridor(directory=tmp_path) is None
    assert loader.corridor_contains(35.6, -5.3, directory=tmp_path) is None


def test_geom_et_geojson(tmp_path: Path) -> None:
    """La géométrie complète reste exploitable et se convertit en GeoJSON."""
    _ecrire(
        tmp_path / "susceptibilite_sig.geojson",
        [_feature("Très élevé", _polygone(-5.35, 35.55, -5.25, 35.65))],
    )
    polygone = loader.load_susceptibility_polygons("SIG multicritère", directory=tmp_path)[0]

    assert polygone.geometry.covers(box(-5.34, 35.56, -5.30, 35.60))
    lat, lon = polygone.centre
    assert polygone.geometry.covers(Point(lon, lat))
    geojson = loader.geometry_to_geojson(polygone.geometry_affichee)
    assert geojson["type"] in {"Polygon", "MultiPolygon"}
