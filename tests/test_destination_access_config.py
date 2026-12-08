"""Tests du nœud d'accès optionnel des destinations."""

from __future__ import annotations

import networkx as nx
import pandas as pd
import pytest

from src.roads.graph import (
    DESTINATIONS,
    Destination,
    add_travel_times,
    snap_destinations,
    snap_destinations_distances,
)
from src.roads.ranking import (
    RANKING_COLUMNS,
    _read_cache,
    _signature,
    _write_cache,
)


def _graphe() -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph()
    graph.add_node(1, x=-5.50, y=35.50)
    graph.add_node(2, x=-5.50, y=35.60)
    graph.add_edge(1, 2, key=0, highway="residential", length=1000.0)
    graph.add_edge(2, 1, key=0, highway="residential", length=1000.0)
    add_travel_times(graph)
    # Graphe traité comme réel (OSM) pour exercer la validation noeud_acces.
    graph.graph["source"] = "osm"
    return graph


def test_destinations_par_defaut_noeuds_acces_configures() -> None:
    # Tétouan et le Port de Tanger Med ont un nœud d'accès imposé ;
    # l'Hôpital de Tétouan reste rattaché au nœud le plus proche.
    assert DESTINATIONS["Tétouan"].noeud_acces == 658745898
    assert DESTINATIONS["Port de Tanger Med"].noeud_acces == 4001932238
    assert DESTINATIONS["Hôpital de Tétouan"].noeud_acces is None
    assert DESTINATIONS["Tétouan"].justification != ""
    assert DESTINATIONS["Port de Tanger Med"].justification != ""
    assert DESTINATIONS["Hôpital de Tétouan"].justification == ""


def test_noeud_acces_valide_est_utilise() -> None:
    graph = _graphe()
    cibles = {"D": Destination(35.5001, -5.50, noeud_acces=2)}

    assert snap_destinations(graph, cibles) == {"D": 2}
    node, distance = snap_destinations_distances(graph, cibles)["D"]
    assert node == 2
    assert distance == pytest.approx(11119.5, rel=0.02)


def test_noeud_acces_inexistant_refuse() -> None:
    graph = _graphe()
    cibles = {"D": Destination(35.5001, -5.50, noeud_acces=999)}

    with pytest.raises(ValueError, match="noeud_acces=999"):
        snap_destinations(graph, cibles)


def test_signature_change_avec_noeud_acces() -> None:
    graph = _graphe()
    villages = pd.DataFrame(
        [{"nom": "V", "lat": 35.50, "lon": -5.50, "population": None}]
    )
    sans = {"D": Destination(35.5001, -5.50)}
    avec_un = {"D": Destination(35.5001, -5.50, noeud_acces=1)}
    avec_deux = {"D": Destination(35.5001, -5.50, noeud_acces=2)}

    assert _signature(graph, villages, sans) != _signature(graph, villages, avec_un)
    assert _signature(graph, villages, avec_un) != _signature(
        graph, villages, avec_deux
    )


def test_cache_invalide_quand_noeud_acces_change(tmp_path) -> None:
    graph = _graphe()
    villages = pd.DataFrame(
        [{"nom": "V", "lat": 35.50, "lon": -5.50, "population": None}]
    )
    avec_un = {"D": Destination(35.5001, -5.50, noeud_acces=1)}
    avec_deux = {"D": Destination(35.5001, -5.50, noeud_acces=2)}
    ligne = {colonne: "" for colonne in RANKING_COLUMNS}
    ligne.update({"u": 1, "v": 2, "key": 0})
    table = pd.DataFrame([ligne], columns=list(RANKING_COLUMNS))
    cache = tmp_path / "ranking.csv"

    _write_cache(table, _signature(graph, villages, avec_un), cache)

    assert _read_cache(_signature(graph, villages, avec_un), cache) is not None
    assert _read_cache(_signature(graph, villages, avec_deux), cache) is None
