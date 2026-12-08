"""Tests du classement des détours."""

from __future__ import annotations

import networkx as nx
import pandas as pd

from src.roads.graph import add_travel_times
from src.roads.ranking import rank_detour_edges


def _graphe_detour() -> tuple[nx.MultiDiGraph, pd.DataFrame, dict[str, tuple[float, float]]]:
    """Route directe de 5 km, détour alternatif de 15 km à 30 km/h."""
    graph = nx.MultiDiGraph()
    for node, (lat, lon) in {
        1: (35.50, -5.50),
        2: (35.60, -5.50),
        3: (35.55, -5.45),
        4: (35.55, -5.55),
    }.items():
        graph.add_node(node, x=lon, y=lat)
    graph.add_edge(1, 2, key=0, highway="residential", length=5000.0)
    graph.add_edge(1, 3, key=0, highway="residential", length=5000.0)
    graph.add_edge(3, 4, key=0, highway="residential", length=5000.0)
    graph.add_edge(4, 2, key=0, highway="residential", length=5000.0)
    add_travel_times(graph)
    villages = pd.DataFrame(
        [{"nom": "Village", "lat": 35.50, "lon": -5.50, "population": None}]
    )
    return graph, villages, {"Destination": (35.60, -5.50)}


def test_allongement_exact_du_detour() -> None:
    graph, villages, destinations = _graphe_detour()

    ranking = rank_detour_edges(
        graph, villages, destinations, use_cache=False
    )

    assert len(ranking) == 1
    ligne = ranking.iloc[0]
    assert (int(ligne.u), int(ligne.v), int(ligne.key)) == (1, 2, 0)
    assert float(ligne.allongement_total) == 20.0
    assert int(ligne.trajets_allonges) == 1
    assert float(ligne.allongement_max) == 20.0
