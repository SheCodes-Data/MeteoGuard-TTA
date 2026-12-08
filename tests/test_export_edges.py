"""Tests de l'export des tronçons (script export_edges.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from scripts.export_edges import COLUMNS, export_edges


def test_export_sur_le_graphe_de_demonstration(demo_graph, tmp_path: Path) -> None:
    """Le graphe de démonstration s'exporte en CSV et GeoJSON cohérents."""
    nombre, csv_path, geojson_path = export_edges(
        demo_graph, export_dir=tmp_path, allow_demo=True
    )

    assert nombre == demo_graph.number_of_edges()
    assert csv_path.exists() and geojson_path.exists()

    table = pd.read_csv(csv_path, encoding="utf-8-sig")
    assert list(table.columns) == list(COLUMNS)
    assert len(table) == nombre
    assert not table.duplicated(["u", "v", "key"]).any()
    assert table["geometry"].astype(str).str.startswith("LINESTRING").all()
    assert (table["longueur_m"] > 0).all()
    assert (table["vitesse_kmh"] > 0).all()
    assert (table["temps_min"] >= 0).all()
    assert set(table["highway"].dropna()) <= {
        "motorway",
        "trunk",
        "primary",
        "secondary",
        "tertiary",
        "residential",
        "unclassified",
        "track",
    }

    collection = json.loads(geojson_path.read_text(encoding="utf-8"))
    assert collection["type"] == "FeatureCollection"
    assert len(collection["features"]) == nombre

    premiere = collection["features"][0]
    assert premiere["type"] == "Feature"
    assert premiere["geometry"]["type"] == "LineString"
    assert set(premiere["properties"]) == {
        "u",
        "v",
        "key",
        "name",
        "ref",
        "highway",
        "longueur_m",
        "vitesse_kmh",
        "temps_min",
    }
    for point in premiere["geometry"]["coordinates"]:
        assert -5.7 <= point[0] <= -5.1
        assert 35.4 <= point[1] <= 36.0
