"""Tests de robustesse du backend routier et du cache de classement."""

from __future__ import annotations

from pathlib import Path

import networkx as nx
import pandas as pd
import pytest

from src.roads.graph import (
    DESTINATIONS,
    ensure_travel_times,
    load_villages,
    nearest_node,
    snap_destinations,
    snap_villages,
)
from src.roads.ranking import (
    RANKING_COLUMNS,
    _read_cache,
    _signature,
    _write_cache,
    rank_critical_edges,
)
from src.roads.simulator import simulate
from src.roads.stats import village_times
from src.roads.travel import travel_time


def _graphe_sans_temps() -> nx.MultiDiGraph:
    """Deux nœuds reliés dans les deux sens, sans attribut travel_time."""
    graph = nx.MultiDiGraph()
    graph.add_node(1, x=-5.400, y=35.540)
    graph.add_node(2, x=-5.399, y=35.541)
    graph.add_edge(1, 2, key=0, highway="secondary", length=150.0)
    graph.add_edge(2, 1, key=0, highway="secondary", length=150.0)
    return graph


def _villages() -> pd.DataFrame:
    """Un village au premier nœud."""
    return pd.DataFrame([{"nom": "Test", "lat": 35.540, "lon": -5.400}])


def test_moteur_ajoute_les_temps_manquants() -> None:
    """Un graphe sans travel_time est complété au lieu de lever une erreur."""
    graph = _graphe_sans_temps()

    ensure_travel_times(graph)

    assert all("travel_time" in data for _, _, _, data in graph.edges(keys=True, data=True))
    assert graph.graph["_travel_times_ok"] is True
    assert travel_time(graph, 1, 2)[0] is not None

    simulation = simulate(graph, _villages(), closed_edges=[])
    assert not simulation.table.empty

    ranking = rank_critical_edges(graph, _villages(), use_cache=False)
    assert list(ranking.columns) == list(RANKING_COLUMNS)


def test_graphe_vide_ne_plante_pas() -> None:
    """Graphe vide : rattachements vides, tableaux vides, aucune exception."""
    graph = nx.MultiDiGraph()

    assert snap_villages(graph, _villages()) == {}
    assert snap_destinations(graph) == {}
    assert village_times(graph, _villages()).empty
    assert simulate(graph, _villages(), closed_edges=[]).table.empty
    assert rank_critical_edges(graph, _villages(), use_cache=False).empty


def test_nearest_node_graphe_vide_message_francais() -> None:
    """Le seul appel direct qui échoue renvoie un message lisible, pas une trace."""
    with pytest.raises(ValueError, match="aucun nœud"):
        nearest_node(nx.MultiDiGraph(), 35.5, -5.4)


def test_villages_sans_colonnes_obligatoires(tmp_path: Path) -> None:
    """Un CSV de villages incomplet avertit et renvoie une liste vide."""
    chemin = tmp_path / "villages.csv"
    chemin.write_text("nom,population\nTest,100\n", encoding="utf-8")

    with pytest.warns(UserWarning, match="Colonnes manquantes"):
        villages = load_villages(chemin)

    assert villages.empty
    assert list(villages.columns) == ["nom", "lat", "lon", "population"]


def test_signature_change_avec_contenu_du_graphe(tmp_path: Path, demo_graph) -> None:
    """La signature du cache dépend du SHA-256 du fichier GraphML."""
    from src.roads.ranking import _HASH_CACHE

    graphml = tmp_path / "graph.graphml"
    graphml.write_bytes(b"<graphml/>")
    graph = demo_graph
    graph.graph.update(source="osm", source_path=str(graphml))
    villages = load_villages()
    _HASH_CACHE.clear()
    premiere = _signature(graph, villages, DESTINATIONS)

    _HASH_CACHE.clear()
    graphml.write_bytes(b"<graphml/> ")
    assert _signature(graph, villages, DESTINATIONS) != premiere


def test_cache_ancienne_signature_n_est_jamais_relu(tmp_path: Path) -> None:
    """Un cache produit pour un autre graphe est ignoré, jamais affiché."""
    cache = tmp_path / "ranking_cache.csv"
    table = pd.DataFrame(
        [
            {
                "u": 1,
                "v": 2,
                "key": 0,
                "nom": "Ancienne route",
                "troncon": "Ancienne route (1–2)",
                "allongement_total": 99.0,
                "trajets_coupes": 9,
                "villages_touches": 9,
                "isole_tous": True,
            }
        ],
        columns=list(RANKING_COLUMNS),
    )
    _write_cache(table, "signature-du-graphe-precedent", cache)

    assert _read_cache("signature-du-graphe-precedent", cache) is not None
    assert _read_cache("signature-du-graphe-actuel", cache) is None
