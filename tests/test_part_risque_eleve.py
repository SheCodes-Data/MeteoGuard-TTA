"""Cohérence de la part de réseau en risque élevé."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.gis import get_road_risk_layer
from src.roads.graph import (
    GRAPH_PATH,
    _build_demo_graph,
    is_demo,
    load_graph,
    segment_count,
)
from src.roads.stats import part_du_reseau
from src.ui.situation import part_risque_eleve


def test_part_du_reseau_bornee() -> None:
    assert part_du_reseau(0, 0) == 0.0
    assert part_du_reseau(5, 10) == 0.5
    assert part_du_reseau(11, 10) == 1.0
    assert part_du_reseau(-1, 10) == 0.0


def _verifier_part(graph) -> None:
    scores = get_road_risk_layer(graph, "SIG multicritère")
    total = segment_count(graph)
    part, hauts, total_retour = part_risque_eleve(scores, total)

    assert total_retour == total
    assert 0 <= hauts <= total_retour
    assert 0.0 <= part <= 1.0
    assert 0.0 <= part * 100.0 <= 100.0


def test_part_risque_eleve_demonstration() -> None:
    """La démonstration respecte numérateur ≤ dénominateur et 0–100 %."""
    graph = _build_demo_graph()
    assert is_demo(graph)
    _verifier_part(graph)


@pytest.mark.slow
def test_part_risque_eleve_vrai_graphe(tmp_path: Path, monkeypatch) -> None:
    """Le vrai graphe respecte la même cohérence, ou le test est sauté."""
    pytest.importorskip("osmnx")
    if not GRAPH_PATH.is_file():
        pytest.skip("data/graph.graphml absent")

    import src.roads.graph as graph_mod

    monkeypatch.setattr(graph_mod, "GRAPH_CACHE_PATH", tmp_path / "graph.pkl")
    try:
        graph = load_graph(warn=False)
    except Exception as erreur:  # noqa: BLE001 — vrai graphe indisponible
        pytest.skip(f"vrai graphe non chargeable : {type(erreur).__name__}: {erreur}")
    if is_demo(graph):
        pytest.skip("graphe de démonstration : le vrai graphe n'a pas été chargé")

    _verifier_part(graph)
