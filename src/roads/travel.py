"""Temps de trajet sur le graphe routier (Dijkstra, poids ``travel_time``)."""

from __future__ import annotations

import networkx as nx

from .graph import EdgeKey, ensure_travel_times


def travel_time(
    graph: nx.MultiDiGraph, origin: int, dest: int
) -> tuple[float | None, list[int] | None]:
    """Temps de trajet le plus court entre deux nœuds, en minutes.

    Renvoie ``(minutes, chemin)`` ou ``(None, None)`` si la destination est
    inaccessible (nœud absent ou plus aucun chemin après fermeture).
    """
    if origin is None or dest is None:
        return None, None
    graph = ensure_travel_times(graph)
    if origin not in graph or dest not in graph:
        return None, None
    if origin == dest:
        return 0.0, [origin]

    try:
        minutes, path = nx.single_source_dijkstra(
            graph, origin, dest, weight="travel_time"
        )
    except (nx.NetworkXNoPath, nx.NodeNotFound, nx.NetworkXError):
        return None, None
    if minutes is None or path is None:
        return None, None
    return float(minutes), list(path)


def path_edges(graph: nx.MultiDiGraph, path: list[int]) -> list[EdgeKey]:
    """Liste les arêtes réellement empruntées par un chemin.

    Pour un multi-graphe, la clé retenue est celle du temps de trajet minimal.
    """
    edges: list[EdgeKey] = []
    for u, v in zip(path, path[1:]):
        if not graph.has_edge(u, v):
            continue
        key = min(graph[u][v], key=lambda k: graph[u][v][k].get("travel_time", float("inf")))
        edges.append((u, v, key))
    return edges


def path_minutes(graph: nx.MultiDiGraph, path: list[int]) -> float:
    """Somme des temps de trajet des arêtes d'un chemin, en minutes."""
    total = 0.0
    for u, v, key in path_edges(graph, path):
        total += float(graph[u][v][key].get("travel_time", 0.0))
    return total
