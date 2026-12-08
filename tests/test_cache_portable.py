from __future__ import annotations

import os
import tempfile
from pathlib import Path

import networkx as nx
import pytest

from src.roads.ranking import _signature as ranking_signature
from src.roads.risk import _risk_cache_signature, _gis_files_fingerprint


def _graphe_avec_fichier(tmp_path: Path) -> nx.MultiDiGraph:
    graphml = tmp_path / "graph.graphml"
    graphml.write_bytes(b"<graphml/>")
    graph = nx.MultiDiGraph()
    graph.add_node(0)
    graph.graph["source"] = "osm"
    graph.graph["source_path"] = str(graphml)
    return graph


def test_signature_inchangee_si_mtime_change(tmp_path) -> None:
    graph = _graphe_avec_fichier(tmp_path)
    villages = __import__("pandas").DataFrame({"nom": ["A"], "lat": [0.0], "lon": [0.0]})
    dests = {"h": (0.0, 0.0)}
    from src.roads.ranking import _HASH_CACHE

    _HASH_CACHE.clear()
    sig1 = ranking_signature(graph, villages, dests)

    # Change le mtime sans modifier le contenu.
    os.utime(graph.graph["source_path"], (0, 0))
    _HASH_CACHE.clear()
    sig2 = ranking_signature(graph, villages, dests)
    assert sig1 == sig2


def test_signature_change_si_octet_change(tmp_path) -> None:
    graph = _graphe_avec_fichier(tmp_path)
    villages = __import__("pandas").DataFrame({"nom": ["A"], "lat": [0.0], "lon": [0.0]})
    dests = {"h": (0.0, 0.0)}
    from src.roads.ranking import _HASH_CACHE

    _HASH_CACHE.clear()
    sig1 = ranking_signature(graph, villages, dests)

    path = Path(graph.graph["source_path"])
    data = path.read_bytes()
    path.write_bytes(data + b" ")
    _HASH_CACHE.clear()
    sig2 = ranking_signature(graph, villages, dests)
    assert sig1 != sig2


def test_risk_signature_inchangee_si_mtime_geojson_change(tmp_path) -> None:
    graph = _graphe_avec_fichier(tmp_path)
    geo = tmp_path / "zone.geojson"
    geo.write_text("{}", encoding="utf-8")
    fp1 = _gis_files_fingerprint(tmp_path)
    os.utime(geo, (0, 0))
    fp2 = _gis_files_fingerprint(tmp_path)
    assert fp1 == fp2


def test_risk_signature_change_si_octet_geojson_change(tmp_path) -> None:
    graph = _graphe_avec_fichier(tmp_path)
    geo = tmp_path / "zone.geojson"
    geo.write_text("{}", encoding="utf-8")
    from src.roads.risk import _HASH_CACHE as _RISK_HASH_CACHE

    _RISK_HASH_CACHE.clear()
    fp1 = _gis_files_fingerprint(tmp_path)
    geo.write_text("{ }", encoding="utf-8")
    _RISK_HASH_CACHE.clear()
    fp2 = _gis_files_fingerprint(tmp_path)
    assert fp1 != fp2