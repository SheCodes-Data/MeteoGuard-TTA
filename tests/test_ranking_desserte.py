"""Tests de l'exclusion des dessertes uniques de destination du classement."""

from __future__ import annotations

import networkx as nx
import pandas as pd
import pytest
from pathlib import Path

import src.roads.ranking as ranking_mod
from src.roads.graph import add_travel_times
from src.roads.ranking import rank_critical_edges, ponts_exclus


def _petit_graphe() -> tuple[nx.MultiDiGraph, pd.DataFrame, dict[str, tuple[float, float]]]:
    """Réseau artificiel : destination au bout d'une impasse + village en impasse.

    ``1`` est un village, ``2`` le carrefour, ``3`` la destination (degré 1) et
    ``4`` un second village relié par une impasse.
    """
    graph = nx.MultiDiGraph()
    noeuds = {
        1: (-5.50, 35.50),  # village -> carrefour
        2: (-5.50, 35.60),  # carrefour
        3: (-5.40, 35.70),  # destination (desserte unique)
        4: (-5.60, 35.55),  # village en impasse (doit rester évalué)
    }
    for node, (lon, lat) in noeuds.items():
        graph.add_node(node, x=lon, y=lat)
    aretes = (
        (1, 2, "R1"),
        (2, 3, "R2"),
        (4, 2, "P900"),
    )
    for u, v, nom in aretes:
        for start, end in ((u, v), (v, u)):
            graph.add_edge(start, end, key=0, highway="residential", name=nom, length=1000.0)
    add_travel_times(graph)

    villages = pd.DataFrame(
        {
            "nom": ["Village", "Village Impasse"],
            "lat": [35.50, 35.55],
            "lon": [-5.50, -5.60],
        }
    )
    destinations = {"Destination": (35.70, -5.40)}
    return graph, villages, destinations


def test_p4720_absent_du_classement_sur_le_graphe_de_demonstration(demo_graph) -> None:
    from src.roads.graph import load_villages

    ranking = rank_critical_edges(demo_graph, load_villages(), use_cache=False)

    assert not ranking.empty
    assert "P4720" not in set(ranking["nom"].astype(str))
    assert "P4720" not in str(ranking["troncon"].iloc[0])


def test_desserte_unique_de_destination_non_evaluee() -> None:
    graph, villages, destinations = _petit_graphe()

    ranking = rank_critical_edges(
        graph, villages, destinations, use_cache=False
    )

    noms = set(ranking["nom"].astype(str))
    assert "R2" not in noms  # unique accès de la destination
    assert "P900" in noms  # impasse de village : toujours évaluée


def test_exclusion_desactivable_reintroduit_la_desserte(monkeypatch) -> None:
    graph, villages, destinations = _petit_graphe()
    monkeypatch.setattr(ranking_mod, "EXCLURE_DESSERTE_DESTINATION", False)

    ranking = rank_critical_edges(
        graph, villages, destinations, use_cache=False
    )

    assert "R2" in set(ranking["nom"].astype(str))


def test_top10_libelles_distincts(demo_graph) -> None:
    from src.roads.graph import load_villages

    ranking = rank_critical_edges(demo_graph, load_villages(), use_cache=False)

    top10 = ranking.head(10)
    assert not top10.empty
    assert top10["troncon"].nunique() == len(top10)


def test_ponts_exclus_mecanisme_sur_petit_graphe() -> None:
    """Un pont dont un côté n'a aucun village mais ≥1 destination est exclu."""
    graph = nx.MultiDiGraph()
    # nœud 0 : village ; nœud 1 : destination (impasse, côté sans village)
    graph.add_node(0, x=-5.50, y=35.50)
    graph.add_node(1, x=-5.40, y=35.70)
    graph.add_edge(0, 1, key=0, highway="residential", name="PontTest", length=1000.0)
    graph.add_edge(1, 0, key=0, highway="residential", name="PontTest", length=1000.0)
    add_travel_times(graph)

    villages = pd.DataFrame({"nom": ["Village"], "lat": [35.50], "lon": [-5.50]})
    destinations = {"Destination": (35.70, -5.40)}

    df = ponts_exclus(graph, villages, destinations)
    # Le pont est trivial : côté destination = 0 village, 1 destination.
    assert len(df) == 1
    assert "PontTest" in set(df["nom"].astype(str))

    # Destination placée côté village : le pont n'est plus trivial.
    df_sans = ponts_exclus(graph, villages, {"Destination": (35.50, -5.50)})
    assert df_sans.empty
