"""Façade d'interface du moteur routier (src/routing).

Ce module expose les noms convenus pour les autres membres de l'équipe
(LSI 1, Géoinformation) sans dupliquer la logique de ``src/roads`` : il se
contente de déléguer aux fonctions existantes. Les pages peuvent continuer
d'utiliser ``src.roads`` directement.
"""

from __future__ import annotations

from typing import Any

import networkx as nx

from src.roads.detour import Detour, find_detour as _roads_find_detour
from src.roads.graph import load_graph, remove_edges
from src.roads.simulator import simulate as _roads_simulate
from src.roads.travel import travel_time as _roads_travel_time

__all__ = ["build_graph", "travel_time", "find_detour", "simulate_closure", "Detour"]


def build_graph(path: Any = None, *, warn: bool = True) -> nx.MultiDiGraph:
    """Charge et renvoie le graphe routier (réel ou de démonstration)."""
    return load_graph(path, warn=warn)


def travel_time(
    graph: nx.MultiDiGraph,
    origin: int,
    dest: int,
    closed_edges: Any = (),
) -> tuple[float | None, list[int] | None]:
    """Temps de trajet (minutes, chemin) après retrait des tronçons fermés."""
    working = graph
    if closed_edges:
        working = remove_edges(graph, list(closed_edges))
    return _roads_travel_time(working, origin, dest)


def find_detour(
    graph: nx.MultiDiGraph,
    closed_edges: Any,
    origin: int,
    dest: int,
) -> Detour:
    """Itinéraire alternatif après fermeture de tronçons (délégation)."""
    return _roads_find_detour(graph, closed_edges, origin, dest)


def simulate_closure(
    graph: nx.MultiDiGraph,
    villages: Any,
    closed_edges: Any = (),
    *args: Any,
    destinations: Any = None,
    **kwargs: Any,
) -> Any:
    """Alias de ``simulate`` avec les tronçons fermés en troisième position."""
    if args and destinations is None:
        destinations = args[0]
        args = args[1:]
    return _roads_simulate(graph, villages, destinations, closed_edges, *args, **kwargs)
