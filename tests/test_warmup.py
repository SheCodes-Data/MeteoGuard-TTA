"""Tests du préchauffage réutilisable."""

from __future__ import annotations

import json

import networkx as nx
import pandas as pd
from shapely.geometry import box

from src.demo.flood import FloodZone
from src.roads import ranking as ranking_mod
from src.roads import risk as risk_mod
from src.roads.risk import clear_score_cache
from src.warmup import prechauffer_caches


def _donnees() -> tuple[nx.MultiDiGraph, pd.DataFrame, list[FloodZone], object, dict]:
    graph = nx.MultiDiGraph()
    for node, lat in enumerate((35.50, 35.51, 35.52)):
        graph.add_node(node, y=lat, x=-5.50)
    for u, v in ((0, 1), (1, 2)):
        for a, b in ((u, v), (v, u)):
            graph.add_edge(a, b, key=0, highway="residential", length=100.0)
    villages = pd.DataFrame(
        [{"nom": "Village", "lat": 35.50, "lon": -5.50, "population": 100}]
    )
    zones = [
        FloodZone(
            "Zone",
            "Élevé",
            35.51,
            -5.50,
            0.0,
            geometrie=box(-5.60, 35.49, -5.40, 35.53),
        )
    ]
    corridor = box(-5.60, 35.49, -5.40, 35.53)
    destinations = {
        "Destination": (35.52, -5.50),
        "Etape": (35.51, -5.50),
    }
    return graph, villages, zones, corridor, destinations


def test_prechauffe_ecrit_les_caches_et_les_relit() -> None:
    graph, villages, zones, corridor, destinations = _donnees()

    premier = prechauffer_caches(
        graph, villages, zones, corridor, destinations, progress=None
    )

    assert premier.aretes_total == 4
    assert premier.aretes_avec_travel_time == 4
    assert risk_mod.RISK_CACHE_PATH.exists()
    assert ranking_mod.RANKING_CACHE_PATH.exists()
    payload = json.loads(risk_mod.RISK_CACHE_PATH.read_text(encoding="utf-8"))
    assert payload["scores"]
    assert premier.ranking.to_dict("records")
    assert ranking_mod.RANKING_CACHE_PATH.read_text(encoding="utf-8").startswith(
        "# signature:"
    )

    clear_score_cache()
    second = prechauffer_caches(
        graph, villages, zones, corridor, destinations, progress=None
    )
    assert second.scores == premier.scores
    assert second.ranking.to_csv(index=False) == premier.ranking.to_csv(index=False)


def test_cache_corrompu_est_reconstruit() -> None:
    graph, villages, zones, corridor, destinations = _donnees()
    risk_mod.RISK_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    risk_mod.RISK_CACHE_PATH.write_text("pas un json", encoding="utf-8")
    ranking_mod.RANKING_CACHE_PATH.write_text("pas un tableau", encoding="utf-8")

    resultat = prechauffer_caches(
        graph, villages, zones, corridor, destinations, progress=None
    )

    assert resultat.scores
    payload = json.loads(risk_mod.RISK_CACHE_PATH.read_text(encoding="utf-8"))
    assert payload["scores"]
    assert ranking_mod.RANKING_CACHE_PATH.read_text(encoding="utf-8").startswith(
        "# signature:"
    )
