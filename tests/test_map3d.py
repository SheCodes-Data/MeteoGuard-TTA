"""Vue 3D de la Vue d'ensemble : page MapLibre autonome, sans clé API."""

from __future__ import annotations

import json
import re

import pandas as pd

from src.ui import map3d


def _geojson(chemin, entites) -> None:
    chemin.write_text(
        json.dumps({"type": "FeatureCollection", "features": entites}),
        encoding="utf-8",
    )


def _route(nom: str = "N16", inonde: bool = True) -> dict:
    return {
        "type": "Feature",
        "properties": {"name": nom, "s1_inonde": inonde, "u": 1, "v": 2},
        "geometry": {
            "type": "LineString",
            "coordinates": [[-5.2985014, 35.6073442], [-5.3, 35.61]],
        },
    }


def test_donnees_absentes_donnent_none(tmp_path) -> None:
    donnees = map3d.charger_donnees_3d(repertoire=tmp_path)
    assert all(valeur is None for valeur in donnees.values())


def test_routes_allegees_et_arrondies(tmp_path) -> None:
    _geojson(tmp_path / map3d.FICHIER_ROUTES, [_route()])
    donnees = map3d.charger_donnees_3d(repertoire=tmp_path)
    entite = donnees["routes"]["features"][0]
    assert entite["geometry"]["coordinates"][0] == [-5.2985, 35.60734]
    assert "u" not in entite["properties"]  # attributs inutiles écartés
    assert entite["properties"]["s1_inonde"] is True


def test_fichier_illisible_ignore(tmp_path) -> None:
    (tmp_path / map3d.FICHIER_ROUTES).write_text("{pas du json", encoding="utf-8")
    assert map3d.charger_donnees_3d(repertoire=tmp_path)["routes"] is None


def test_villages_et_evenements_en_points(tmp_path) -> None:
    villages = pd.DataFrame({"nom": ["Fnideq"], "lat": [35.849], "lon": [-5.357]})
    evenements = pd.DataFrame(
        {"lieu": ["Pont"], "date": ["2026-01"], "lat": [float("nan")], "lon": [-5.3]}
    )
    donnees = map3d.charger_donnees_3d(
        villages=villages, evenements=evenements, repertoire=tmp_path
    )
    assert donnees["villages"]["features"][0]["geometry"]["coordinates"] == [-5.357, 35.849]
    assert donnees["evenements"] is None  # coordonnée NaN écartée


def test_page_sans_cle_api_avec_bascule_2d_3d(tmp_path) -> None:
    _geojson(tmp_path / map3d.FICHIER_ROUTES, [_route()])
    html = map3d.construire_html_3d(map3d.charger_donnees_3d(repertoire=tmp_path))
    assert "tiles.openfreemap.org/styles/liberty" in html
    assert "maplibre-gl" in html
    assert 'id="b2d"' in html and 'id="b3d"' in html
    assert "pitch" in html and "routes-sensibles-layer" in html
    assert not re.findall(r"__[A-Z]+__", html)  # aucun marqueur non remplacé
    assert "api_key" not in html.lower() and "apikey" not in html.lower()


def test_page_vide_reste_valide(tmp_path) -> None:
    html = map3d.construire_html_3d(map3d.charger_donnees_3d(repertoire=tmp_path))
    assert "const EMPRISE = null" in html
    assert str(map3d.CENTRE_DEFAUT[0]) in html


def test_donnees_ne_ferment_pas_le_script(tmp_path) -> None:
    _geojson(tmp_path / map3d.FICHIER_ROUTES, [_route("</script><b>x")])
    html = map3d.construire_html_3d(map3d.charger_donnees_3d(repertoire=tmp_path))
    assert html.count("</script>") == 2  # MapLibre + script de la page
