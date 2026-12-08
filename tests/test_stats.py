"""Tests des statistiques du réseau routier (src/roads/stats.py)."""

from __future__ import annotations

import networkx as nx
import pandas as pd

from src.roads.graph import (
    load_graph,
    load_villages,
    segment_count,
    snap_destinations,
    snap_villages,
)
from src.roads.stats import (
    busiest_axes,
    flagship_scenario,
    main_axis,
    network_summary,
    reference_trip,
    village_times,
)
from src.roads.travel import travel_time


def test_network_summary_coherent() -> None:
    graph = load_graph()
    summary = network_summary(graph)
    assert summary["troncons"] == segment_count(graph)
    assert summary["longueur_km"] > 0
    assert summary["par_type"]
    longueurs = list(summary["par_type"].values())
    assert longueurs == sorted(longueurs, reverse=True)
    assert abs(sum(longueurs) - summary["longueur_km"]) <= 0.1 * len(longueurs) + 0.1


def test_network_summary_highway_as_list() -> None:
    graph = nx.MultiDiGraph()
    graph.add_node(1, x=0.0, y=0.0)
    graph.add_node(2, x=0.0, y=0.01)
    graph.add_edge(1, 2, key=0, highway=["primary", "trunk"], length=1000.0)
    graph.add_edge(2, 1, key=0, highway=["primary", "trunk"], length=1000.0)

    summary = network_summary(graph)
    assert summary["troncons"] == 1
    assert "primary" in summary["par_type"]
    assert abs(summary["longueur_km"] - 1.0) < 1e-6


def test_village_times_sorted_positive_and_complete() -> None:
    graph = load_graph()
    villages = load_villages()
    times = village_times(graph, villages)

    assert list(times.columns) == ["village", "minutes"]
    assert not times.empty
    # Tétouan est la destination : son propre temps est nul, celui des autres
    # villages est strictement positif.
    assert float(times.loc[times["village"] == "Tétouan", "minutes"].iloc[0]) == 0.0
    autres = times.loc[times["village"] != "Tétouan", "minutes"]
    assert (autres > 0).all()
    assert times["minutes"].tolist() == sorted(times["minutes"].tolist(), reverse=True)
    assert set(times["village"]) <= set(villages["nom"])
    # Le graphe de démonstration dessert tous les villages suivis.
    assert set(times["village"]) == set(villages["nom"])


def test_village_times_match_single_trip() -> None:
    graph = load_graph()
    villages = load_villages()
    times = village_times(graph, villages).set_index("village")["minutes"]

    nodes = snap_villages(graph, villages)
    target = snap_destinations(graph)["Tétouan"]
    minutes, _path = travel_time(graph, nodes["Fnideq"], target)
    assert minutes is not None
    assert float(times["Fnideq"]) == round(minutes, 1)


def test_reference_trip_positive() -> None:
    graph = load_graph()
    minutes = reference_trip(graph)
    assert minutes is not None
    assert minutes > 0


def test_flagship_scenario_closes_n13(demo_graph) -> None:
    graph = demo_graph
    villages = load_villages()
    scenario = flagship_scenario(graph, villages)

    assert scenario is not None
    assert scenario["axe"] == "N13"
    assert scenario["closed_edges"]
    indicateurs = scenario["indicateurs"]
    assert (
        indicateurs["villages_impactes"] > 0 or indicateurs["villages_isoles"] > 0
    )


def test_main_axis_du_graphe_de_demonstration(demo_graph) -> None:
    """La démonstration ne porte que des noms : l'axe retenu est N13."""
    assert main_axis(demo_graph) == "N13"


def test_main_axis_prefere_rn16() -> None:
    graph = nx.MultiDiGraph()
    graph.add_edge(1, 2, key=0, highway="primary", ref="N-352")
    graph.add_edge(2, 3, key=0, highway="primary", ref="RN2")
    graph.add_edge(3, 4, key=0, highway="primary", ref="RN16")
    assert main_axis(graph) == "RN16"


def test_main_axis_premier_axe_national_sans_rn16() -> None:
    graph = nx.MultiDiGraph()
    graph.add_edge(1, 2, key=0, ref="N-354")
    graph.add_edge(1, 3, key=0, ref="N13")
    graph.add_edge(1, 3, key=1, ref="N13")
    assert main_axis(graph) == "N13"


def test_main_axis_absent_du_graphe() -> None:
    graph = nx.MultiDiGraph()
    graph.add_edge(1, 2, key=0, highway="primary", name="Avenue 9 Avril")
    assert main_axis(graph) is None


def test_busiest_axes_du_graphe_de_demonstration(demo_graph) -> None:
    axes = busiest_axes(demo_graph, limit=2)
    assert axes[0] == "N13"
    assert len(axes) == 2


def test_flagship_scenario_choisit_rn16_quand_present() -> None:
    graph = nx.MultiDiGraph()
    for node, (lat, lon) in enumerate(
        [(35.5730, -5.3720), (35.5850, -5.3600), (35.6000, -5.3500)]
    ):
        graph.add_node(node, y=lat, x=lon)
    graph.add_edge(0, 1, key=0, highway="primary", ref="RN16", length=1000.0)
    graph.add_edge(1, 0, key=0, highway="primary", ref="RN16", length=1000.0)
    graph.add_edge(1, 2, key=0, highway="secondary", ref="R412", length=1000.0)
    graph.add_edge(2, 1, key=0, highway="secondary", ref="R412", length=1000.0)
    villages = pd.DataFrame([{"nom": "Test", "lat": 35.5740, "lon": -5.3720}])

    scenario = flagship_scenario(graph, villages)

    assert scenario is not None
    assert scenario["axe"] == "RN16"
    assert scenario["closed_edges"]


def test_flagship_scenario_falls_back_on_ranking() -> None:
    graph = load_graph()
    villages = load_villages()
    scenario = flagship_scenario(graph, villages, axe="Axe inexistant")

    assert scenario is not None
    assert scenario["axe"] != "Axe inexistant"
    assert scenario["closed_edges"]
    assert scenario["indicateurs"]["troncons_fermes"] >= 1


def test_flagship_scenario_does_not_modify_graph() -> None:
    graph = load_graph()
    villages = load_villages()
    edges_avant = graph.number_of_edges()
    nodes_avant = graph.number_of_nodes()
    flagship_scenario(graph, villages)
    assert graph.number_of_edges() == edges_avant
    assert graph.number_of_nodes() == nodes_avant
