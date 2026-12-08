"""Tests du score RoadRisk par point-dans-polygone et du corridor."""

from __future__ import annotations

import networkx as nx
import pytest
from shapely.geometry import box

from src.roads.risk import (
    RISK_CLASSES,
    UNASSESSED_LABEL,
    _gis_files_fingerprint,
    _risk_cache_signature,
    assessed_segment_count,
    clear_score_cache,
    risk_class,
    risk_counts,
    road_risk_score,
    unassessed_segment_count,
)
from src.demo.flood import FloodZone


@pytest.fixture(autouse=True)
def _cache_vide() -> None:
    """Le cache des scores ne doit pas traverser les tests."""
    clear_score_cache()


def _graphe() -> nx.MultiDiGraph:
    """Petit graphe : deux nœuds dans la zone, un nœud hors du corridor."""
    graph = nx.MultiDiGraph()
    graph.add_node(0, y=35.60, x=-5.30)  # dans « Très élevé »
    graph.add_node(1, y=35.61, x=-5.31)  # dans « Très élevé »
    graph.add_node(2, y=35.70, x=-5.60)  # hors corridor
    for start, end in ((0, 1), (1, 0), (1, 2)):
        graph.add_edge(start, end, key=0, highway="secondary", length=1500.0)
    return graph


def _zones() -> list[FloodZone]:
    """Deux polygones emboîtés : « Très élevé » puis « Faible »."""
    return [
        FloodZone(
            "Zone très élevée",
            "Très élevé",
            35.605,
            -5.305,
            0.0,
            geometrie=box(-5.35, 35.55, -5.25, 35.65),
        ),
        FloodZone(
            "Zone faible",
            "Faible",
            35.50,
            -5.20,
            0.0,
            geometrie=box(-5.40, 35.45, -5.15, 36.00),
        ),
    ]


def test_point_dans_polygone_tres_eleve() -> None:
    """Un tronçon dans la zone « Très élevé » reçoit la classe correspondante."""
    graph = _graphe()
    scores = road_risk_score(graph, _zones(), box(-5.40, 35.45, -5.15, 36.00))

    assert set(scores) == {(0, 1, 0), (1, 0, 0)}
    assert scores[(0, 1, 0)] == pytest.approx(90.0)
    assert risk_class(scores[(0, 1, 0)]) == "Très élevé"
    assert 75 <= scores[(0, 1, 0)] <= 100


def test_troncon_hors_corridor_non_evalue() -> None:
    """Un tronçon dont le milieu sort du corridor n'a aucun score."""
    graph = _graphe()
    corridor = box(-5.40, 35.45, -5.15, 36.00)

    scores = road_risk_score(graph, _zones(), corridor)

    assert (1, 2, 0) not in scores
    assert unassessed_segment_count(graph, scores) == 1
    assert assessed_segment_count(scores) == 1
    # Un tronçon physique (0-1) bidirectionnel : une seule entrée, classe
    # « Très élevé » (score le plus élevé des deux sens).
    assert risk_counts(scores) == {"Faible": 0, "Moyen": 0, "Élevé": 0, "Très élevé": 1}


def test_sans_corridor_tout_est_evalue() -> None:
    """Sans emprise d'emprise fournie, aucun tronçon n'est écarté."""
    scores = road_risk_score(_graphe(), _zones())

    assert (1, 2, 0) in scores
    assert risk_class(scores[(1, 2, 0)]) in {nom for nom, _bas, _haut in RISK_CLASSES}


def test_scores_coherents_avec_les_classes() -> None:
    """Chaque score tombe dans la bande de sa classe, sans faille décimale."""
    graph = _graphe()
    scores = road_risk_score(graph, _zones(), box(-5.40, 35.45, -5.15, 36.00))

    for score in scores.values():
        classe = risk_class(score)
        bornes = {nom: (bas, haut) for nom, bas, haut in RISK_CLASSES}[classe]
        assert bornes[0] <= score <= bornes[1]

    assert risk_class(24.9) == "Faible"
    assert risk_class(49.7) == "Moyen"
    assert risk_class(50) == "Élevé"
    assert risk_class(74.9) == "Élevé"
    assert risk_class(75) == "Très élevé"
    assert risk_class(float("nan")) == UNASSESSED_LABEL


def test_signature_change_quand_geojson_change(tmp_path) -> None:
    import networkx as nx

    graph = nx.MultiDiGraph()
    graph.add_node(0, x=-5.30, y=35.60)
    graph.add_node(1, x=-5.31, y=35.61)
    graph.add_edge(0, 1, key=0, highway="secondary", length=1000.0)
    zones = _zones()
    corridor = box(-5.40, 35.45, -5.15, 36.00)

    from src.roads.risk import _HASH_CACHE as _RISK_HASH_CACHE

    geo = tmp_path / "zone.geojson"
    geo.write_text("{\"type\": \"FeatureCollection\", \"features\": []}", encoding="utf-8")

    _RISK_HASH_CACHE.clear()
    sig1 = _risk_cache_signature(graph, zones, corridor, gis_dir=tmp_path)
    geo.write_text("{\"type\": \"FeatureCollection\", \"features\": [{}]}", encoding="utf-8")
    _RISK_HASH_CACHE.clear()
    sig2 = _risk_cache_signature(graph, zones, corridor, gis_dir=tmp_path)
    assert sig1 != sig2

    sig3 = _risk_cache_signature(graph, zones, corridor, gis_dir=tmp_path)
    assert sig2 == sig3
