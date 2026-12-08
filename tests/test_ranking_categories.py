"""Tests des catégories de classement et de l'accès aux destinations."""

from __future__ import annotations

import networkx as nx
import pandas as pd
import pytest

import src.roads.ranking as ranking_mod
from src.roads.graph import (
    add_travel_times,
    load_villages,
    villages_rattachement_douteux,
)
from src.roads.ranking import (
    CATEGORIE_ACCES_DESTINATION,
    CATEGORIE_RESEAU,
    MODE_CRITICAL,
    extreme_scenario,
    rank_axis_members,
    rank_critical_axes,
    rank_critical_edges,
    rank_destination_access,
)


def _ajouter(
    graph: nx.MultiDiGraph,
    u: int,
    v: int,
    *,
    nom: str = "R1",
    longueur: float = 1000.0,
) -> None:
    """Ajoute une arête orientée simple."""
    graph.add_edge(u, v, key=0, highway="unclassified", name=nom, length=longueur)


def _coordonnees(graph: nx.MultiDiGraph, points: dict[int, tuple[float, float]]) -> None:
    """Ajoute les coordonnées des nœuds."""
    for node, (lat, lon) in points.items():
        graph.add_node(node, x=lon, y=lat)


def _graphe_acces_destination() -> tuple[
    nx.MultiDiGraph, pd.DataFrame, dict[str, tuple[float, float]]
]:
    """Chaîne à sens unique vers D1, avec une seconde destination D2."""
    graph = nx.MultiDiGraph()
    _coordonnees(
        graph,
        {
            1: (35.50, -5.50),
            2: (35.51, -5.50),
            3: (35.52, -5.50),
            4: (35.53, -5.50),
            5: (35.49, -5.49),
        },
    )
    # Chaîne 1 -> 2 -> 3 -> 4, avec les arêtes inverses parallèles : aucune
    # paire n'est un pont non orienté, mais retirer les deux sens coupe D1.
    for u, v in ((1, 2), (2, 3), (3, 4)):
        _ajouter(graph, u, v)
        _ajouter(graph, v, u)
    _ajouter(graph, 1, 5)
    _ajouter(graph, 5, 1)
    add_travel_times(graph)
    villages = pd.DataFrame(
        [{"nom": "Village", "lat": 35.50, "lon": -5.50, "population": None}]
    )
    destinations = {"D1": (35.53, -5.50), "D2": (35.49, -5.49)}
    return graph, villages, destinations


def _graphe_chaine_vers_village() -> tuple[
    nx.MultiDiGraph, pd.DataFrame, dict[str, tuple[float, float]]
]:
    """Chaîne à sens unique qui isole un village de toutes les destinations."""
    graph = nx.MultiDiGraph()
    _coordonnees(
        graph,
        {
            1: (35.53, -5.50),
            2: (35.52, -5.50),
            3: (35.51, -5.50),
            4: (35.50, -5.50),
            5: (35.49, -5.49),
        },
    )
    for u, v in ((4, 3), (3, 2), (2, 1)):
        _ajouter(graph, u, v)
    _ajouter(graph, 1, 5)
    _ajouter(graph, 5, 1)
    add_travel_times(graph)
    villages = pd.DataFrame(
        [{"nom": "Village isole", "lat": 35.50, "lon": -5.50, "population": None}]
    )
    destinations = {"D1": (35.53, -5.50), "D2": (35.49, -5.49)}
    return graph, villages, destinations


def test_chaine_sens_unique_destination_est_acces_destination() -> None:
    """Une coupe orientée vers une destination est classée et déplacée."""
    graph, villages, destinations = _graphe_acces_destination()

    principal = rank_critical_edges(
        graph, villages, destinations, use_cache=False
    )
    acces = rank_destination_access(
        graph, villages, destinations, use_cache=False
    )

    assert not acces.empty
    assert set(acces["categorie"]) == {CATEGORIE_ACCES_DESTINATION}
    assert (1, 2, 0) in set(acces[["u", "v", "key"]].itertuples(index=False, name=None))
    assert principal.empty
    assert "categorie" in principal.columns


def test_chaine_vers_village_reste_dans_le_classement_principal() -> None:
    """Une chaîne qui isole un village reste catégorie réseau."""
    graph, villages, destinations = _graphe_chaine_vers_village()

    principal = rank_critical_edges(
        graph, villages, destinations, use_cache=False
    )

    assert not principal.empty
    assert CATEGORIE_RESEAU in set(principal["categorie"])
    assert (4, 3, 0) in set(
        principal[["u", "v", "key"]].itertuples(index=False, name=None)
    )


def test_constante_false_reintroduit_les_acces(monkeypatch: pytest.MonkeyPatch) -> None:
    """EXCLURE_DESSERTE_DESTINATION=False remet les accès dans le principal."""
    graph, villages, destinations = _graphe_acces_destination()
    monkeypatch.setattr(ranking_mod, "EXCLURE_DESSERTE_DESTINATION", False)

    principal = rank_critical_edges(
        graph, villages, destinations, use_cache=False
    )

    assert not principal.empty
    assert CATEGORIE_ACCES_DESTINATION in set(principal["categorie"])


def test_fusion_par_axe_et_detail_des_membres() -> None:
    """Sept tronçons d'un axe donnent une ligne et sept membres détaillés."""
    graph = nx.MultiDiGraph()
    for node in range(1, 9):
        graph.add_node(node, x=-5.5, y=35.5)
    rows = []
    for index in range(7):
        _ajouter(graph, index + 1, index + 2, longueur=100.0)
        rows.append(
            {
                "u": index + 1,
                "v": index + 2,
                "key": 0,
                "nom": "R1",
                "troncon": "R1" if index == 0 else f"R1 — {index + 1}",
                "allongement_total": 1.0,
                "trajets_coupes": 20,
                "villages_touches": 1,
                "isole_tous": False,
                "axe_id": 13,
                "nb_troncons": 7,
                "categorie": CATEGORIE_ACCES_DESTINATION,
            }
        )
    ranking = pd.DataFrame(rows)

    axes = rank_critical_axes(ranking, graph)
    membres = rank_axis_members(ranking, 13)

    assert len(axes) == 1
    assert axes.iloc[0]["nb_troncons"] == 7
    assert axes.iloc[0]["libelle"] == "R1"
    assert axes.iloc[0]["longueur_km"] == pytest.approx(0.7)
    assert axes.iloc[0]["categorie"] == CATEGORIE_ACCES_DESTINATION
    assert len(membres) == 7


def test_village_a_1500_m_signale() -> None:
    """Un village au-delà de 1 000 m est remonté avec sa distance."""
    graph = nx.MultiDiGraph()
    _coordonnees(graph, {1: (35.50, -5.50), 2: (35.50, -5.40)})
    _ajouter(graph, 1, 2)
    add_travel_times(graph)
    villages = pd.DataFrame(
        [{"nom": "Loin", "lat": 35.5135, "lon": -5.50, "population": None}]
    )

    douteux = villages_rattachement_douteux(graph, villages)

    assert list(douteux.columns) == ["nom", "noeud", "distance_m"]
    assert len(douteux) == 1
    assert douteux.iloc[0]["nom"] == "Loin"
    assert 1400.0 < float(douteux.iloc[0]["distance_m"]) < 1600.0


def test_details_scenario_contient_les_villages_douteux(demo_graph) -> None:
    """Le scénario expose la liste des villages mal rattachés."""
    ranking = rank_critical_edges(
        demo_graph, load_villages(), use_cache=False
    )

    selection = extreme_scenario(
        ranking, mode=MODE_CRITICAL, graph=demo_graph
    )

    assert "villages_rattachement_douteux" in selection.details
