"""Équivalence ancienne/nouvelle version de road_risk_score."""

from __future__ import annotations

import networkx as nx
import numpy as np
from shapely.geometry import box

from src.demo.flood import FloodZone
from src.roads.risk import (
    LEVEL_SCORES,
    RISK_CLASSES,
    _LEVEL_ORDER,
    _edge_samples,
    _inside_corridor,
    _levels_touched_strtree,
    clear_score_cache,
    road_risk_score,
)


def _graphe_2000_aretes() -> nx.MultiDiGraph:
    """Deux mille arêtes le long d'une ligne, avec deux zones."""
    graph = nx.MultiDiGraph()
    for index in range(2001):
        graph.add_node(
            index,
            y=35.50 + index * 0.0001,
            x=-5.50,
        )
        if index < 2000:
            graph.add_edge(
                index,
                index + 1,
                key=0,
                highway="secondary",
                length=100.0,
            )
    return graph


def _zones() -> list[FloodZone]:
    return [
        FloodZone(
            "Haute",
            "Très élevé",
            35.55,
            -5.50,
            0.0,
            geometrie=box(-5.60, 35.50, -5.40, 35.60),
        ),
        FloodZone(
            "Basse",
            "Faible",
            35.65,
            -5.50,
            0.0,
            geometrie=box(-5.60, 35.60, -5.40, 35.70),
        ),
    ]


def _scores_anciens(graph, zones, corridor) -> dict:
    """Référence : même formule, avec l'ancien STRtree."""
    keys, samples, factors = _edge_samples(graph)
    niveaux = _levels_touched_strtree(samples, zones)
    evalues = niveaux >= 0
    if corridor is not None:
        evalues &= _inside_corridor(samples, corridor)
    base = np.asarray([LEVEL_SCORES[nom] for nom in _LEVEL_ORDER], dtype=float)
    bornes_basses = np.asarray([bas for _nom, bas, _haut in RISK_CLASSES], dtype=float)
    bornes_hautes = np.asarray([haut for _nom, _bas, haut in RISK_CLASSES], dtype=float)
    niveau_sur = np.where(evalues, niveaux, 0)
    scores = np.clip(
        base[niveau_sur] * factors,
        bornes_basses[niveau_sur],
        bornes_hautes[niveau_sur],
    )
    return {
        cle: round(float(score), 1)
        for cle, score, garde in zip(keys, scores, evalues)
        if garde
    }


def test_equivalence_ancienne_nouvelle_sur_2000_aretes() -> None:
    graph = _graphe_2000_aretes()
    zones = _zones()
    corridor = box(-5.60, 35.45, -5.40, 35.75)
    clear_score_cache()

    nouveau = road_risk_score(graph, zones, corridor, use_cache=False)
    ancien = _scores_anciens(graph, zones, corridor)

    assert set(nouveau) == set(ancien)
    for cle, valeur in nouveau.items():
        assert abs(valeur - ancien[cle]) <= 1e-9
