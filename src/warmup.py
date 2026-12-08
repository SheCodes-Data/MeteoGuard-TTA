"""Préchauffage réutilisable des caches MeteoGuard TTA."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from time import perf_counter

import networkx as nx
import pandas as pd

from .demo.flood import SIG_METHOD, FloodZone, get_susceptibility
from .gis.loader import load_corridor
from .roads.graph import (
    DESTINATIONS,
    EdgeKey,
    ensure_travel_times,
    load_graph,
    load_villages,
)
from .roads.ranking import rank_critical_edges
from .roads.risk import road_risk_score


@dataclass(frozen=True)
class WarmupResult:
    """Résultat du préchauffage, avec les durées réellement mesurées."""

    graph: nx.MultiDiGraph
    villages: pd.DataFrame
    scores: dict[EdgeKey, float]
    ranking: pd.DataFrame
    durees_s: dict[str, float] = field(default_factory=dict)
    aretes_total: int = 0
    aretes_avec_travel_time: int = 0


def prechauffer_caches(
    graph: nx.MultiDiGraph | None = None,
    villages: pd.DataFrame | None = None,
    zones: Iterable[FloodZone] | None = None,
    corridor: object | None = None,
    destinations: Mapping[str, tuple[float, float]] | None = None,
    *,
    progress: Callable[[str], None] | None = None,
) -> WarmupResult:
    """Calcule et écrit les caches du graphe, du risque et du classement.

    Les paramètres permettent de réutiliser la même logique dans les tests avec
    un petit graphe, sans dépendre des fichiers réels. Les caches disque sont
    ceux des modules (``GRAPH_CACHE_PATH``, ``RISK_CACHE_PATH``,
    ``RANKING_CACHE_PATH``), donc redirigeables par l'environnement.
    """
    durees: dict[str, float] = {}

    t0 = perf_counter()
    if graph is None:
        if progress is not None:
            progress("Chargement du graphe…")
        graph = load_graph(warn=False)
    if villages is None:
        villages = load_villages()
    durees["graphe"] = perf_counter() - t0

    t0 = perf_counter()
    if zones is None:
        zones = get_susceptibility(SIG_METHOD)
    if corridor is None:
        corridor = load_corridor()
    durees["couches"] = perf_counter() - t0

    t0 = perf_counter()
    ensure_travel_times(graph)
    aretes_total = int(graph.number_of_edges())
    aretes_avec_travel_time = sum(
        1
        for _u, _v, _key, data in graph.edges(keys=True, data=True)
        if "travel_time" in data
    )
    durees["travel_time"] = perf_counter() - t0

    t0 = perf_counter()
    if progress is not None:
        progress("Calcul des scores de risque…")
    scores = road_risk_score(graph, zones, corridor, use_cache=True)
    durees["risque"] = perf_counter() - t0

    t0 = perf_counter()
    if progress is not None:
        progress("Calcul du classement critique…")
    ranking = rank_critical_edges(
        graph,
        villages,
        destinations or DESTINATIONS,
        use_cache=True,
    )
    durees["classement"] = perf_counter() - t0

    return WarmupResult(
        graph=graph,
        villages=villages,
        scores=scores,
        ranking=ranking,
        durees_s=durees,
        aretes_total=aretes_total,
        aretes_avec_travel_time=aretes_avec_travel_time,
    )
