"""Tests des axes filtrables et du réseau dessiné par défaut.

L'échantillon de 99 tronçons réels sert de jeu d'essai : il porte les vrais
tags (RN16, A7, RN2, bretelles, rues résidentielles, noms vides).
"""

from __future__ import annotations

from pathlib import Path

import networkx as nx
import pandas as pd
import pytest

import src.roads.graph as graph_mod
from src.roads.graph import nearest_edge
from src.roads.simulator import (
    AXIS_CATEGORIES,
    MAIN_AXIS_CATEGORIES,
    street_axes,
)
from src.ui.map import MAIN_NETWORK_TAGS, _base_network_collection

ECHANTILLON = Path(__file__).resolve().parent / "data" / "echantillon_troncons_reels.csv"


@pytest.fixture(scope="module")
def echantillon() -> pd.DataFrame:
    table = pd.read_csv(ECHANTILLON, dtype=str, keep_default_na=False)
    for column in ("u", "v", "key"):
        table[column] = table[column].astype(int)
    table["longueur_m"] = table["longueur_m"].astype(float)
    return table


@pytest.fixture(scope="module")
def graph(echantillon: pd.DataFrame) -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph()
    position = 0
    for row in echantillon.itertuples(index=False):
        for node in (row.u, row.v):
            if node not in graph:
                # Coordonnées de test seulement : aucun lien avec le vrai réseau.
                graph.add_node(
                    node,
                    x=-5.40 + (position % 50) * 0.001,
                    y=35.60 + (position // 50) * 0.001,
                )
                position += 1
        graph.add_edge(
            row.u,
            row.v,
            key=row.key,
            highway=row.highway,
            ref=row.ref,
            name=row.name,
            length=row.longueur_m,
        )
    return graph


def _types_principaux(row) -> bool:
    tag = row.highway.replace("|", ";").split(";")[0].strip().lower()
    return tag in MAIN_NETWORK_TAGS


def test_axes_principaux_par_defaut(graph: nx.MultiDiGraph) -> None:
    axes = street_axes(graph, MAIN_AXIS_CATEGORIES)

    assert "RN16" in axes
    assert "Avenue 9 Avril" in axes
    # Les rues résidentielles ne sont pas proposées.
    assert "Rue Al Jihad" not in axes
    assert "Rue 2" not in axes


def test_filtre_par_categorie(graph: nx.MultiDiGraph) -> None:
    tertiaires = street_axes(graph, ["Tertiaire"])
    secondaires = street_axes(graph, ["Secondaire"])

    assert "Route de Samsa" in tertiaires
    assert "Avenue Meknès شارع مكناس" not in tertiaires
    assert "Avenue Meknès" in secondaires
    assert set(secondaires).isdisjoint(tertiaires)


def test_toutes_les_categories_ne_proposent_pas_les_dessertes(graph: nx.MultiDiGraph) -> None:
    axes = street_axes(graph, AXIS_CATEGORIES)
    assert "Rue Al Jihad" not in axes
    assert "Avenue 9 Avril" in axes


def test_reseau_principal_dessine_par_defaut(
    graph: nx.MultiDiGraph, echantillon: pd.DataFrame
) -> None:
    collection = _base_network_collection(graph, main_only=True)
    attendus = sum(1 for row in echantillon.itertuples(index=False) if _types_principaux(row))

    assert attendus > 0
    assert len(collection["features"]) == attendus
    assert len(collection["features"]) < len(echantillon)


def test_reseau_complet_sur_demande(graph: nx.MultiDiGraph, echantillon: pd.DataFrame) -> None:
    collection = _base_network_collection(graph, main_only=False)

    assert len(collection["features"]) == len(echantillon)
    noms = {feature["properties"]["name"] for feature in collection["features"]}
    assert "Avenue 9 Avril" in noms
    assert not any("شارع" in nom for nom in noms)


def test_nearest_edge_preselectionne_les_troncons_proches(
    demo_graph, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un clic loin du réseau ne calcule aucune distance précise."""
    appels = {"n": 0}
    original = graph_mod._point_segment_distance

    def compte(*args):
        appels["n"] += 1
        return original(*args)

    monkeypatch.setattr(graph_mod, "_point_segment_distance", compte)

    assert nearest_edge(demo_graph, 0.0, 0.0, max_distance_km=0.5) is None
    assert appels["n"] == 0


def test_nearest_edge_trouve_toujours_un_troncon_proche(demo_graph) -> None:
    edge = nearest_edge(demo_graph, 35.8420, -5.5510, max_distance_km=1.0)
    assert edge is not None
