"""DetourFinder : itinéraire alternatif après fermeture de tronçons."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import networkx as nx

from .graph import EdgeKey, remove_edges
from .travel import travel_time


@dataclass(frozen=True)
class Detour:
    """Résultat d'une recherche de détour."""

    path: list[int] | None
    minutes: float | None

    @property
    def found(self) -> bool:
        """Vrai si un chemin alternatif existe après fermeture."""
        return self.path is not None


class DetourFinder:
    """Cherche le meilleur contournement sans jamais modifier le graphe d'origine."""

    def __init__(self, graph: nx.MultiDiGraph) -> None:
        self._graph = graph

    def find_detour(
        self, closed_edges: Iterable[EdgeKey], origin: int, dest: int
    ) -> Detour:
        """Copie le graphe, retire les tronçons fermés et relance Dijkstra.

        Les fermetures retirent les deux sens et toutes les arêtes parallèles
        entre les mêmes nœuds (voir ``graph.remove_edges``).
        """
        working = remove_edges(self._graph, list(closed_edges))
        minutes, path = travel_time(working, origin, dest)
        if minutes is None or path is None:
            return Detour(path=None, minutes=None)
        return Detour(path=path, minutes=round(minutes, 1))


def find_detour(
    graph: nx.MultiDiGraph,
    closed_edges: Iterable[EdgeKey],
    origin: int,
    dest: int,
) -> Detour:
    """Raccourci fonctionnel de :class:`DetourFinder`."""
    return DetourFinder(graph).find_detour(closed_edges, origin, dest)
