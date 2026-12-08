"""Tests du rattachement des villages/destinations et du seuil d'alerte."""

from __future__ import annotations

import pytest

from src.roads.graph import (
    SEUIL_RATTACHEMENT_M,
    load_villages,
    nearest_node_distance,
    rattachement_a_verifier,
    rattachements_table,
    snap_destinations_distances,
    snap_villages_distances,
    statut_rattachement,
)


def test_seuil_par_defaut_1000() -> None:
    assert SEUIL_RATTACHEMENT_M == 1000.0


def test_rattachement_en_dessous_du_seuil() -> None:
    assert rattachement_a_verifier(500.0) is False
    assert statut_rattachement(500.0) == "ok"


def test_rattachement_egal_au_seuil() -> None:
    # « au-delà » : l'égalité ne déclenche pas l'alerte.
    assert rattachement_a_verifier(1000.0) is False
    assert statut_rattachement(1000.0) == "ok"


def test_rattachement_au_dessus_du_seuil() -> None:
    assert rattachement_a_verifier(1500.0) is True
    assert statut_rattachement(1500.0) == "rattachement à vérifier"


def test_rattachement_seuil_configurable() -> None:
    assert rattachement_a_verifier(1500.0, seuil_m=2000.0) is False
    assert rattachement_a_verifier(2500.0, seuil_m=2000.0) is True


def test_nearest_node_distance_retourne_noeud_et_metres(demo_graph) -> None:
    node, distance = nearest_node_distance(demo_graph, 35.8490, -5.3570)
    assert isinstance(node, int)
    assert distance >= 0.0


def test_snap_villages_distances_couvre_tous_les_villages(demo_graph) -> None:
    villages = load_villages()
    distances = snap_villages_distances(demo_graph, villages)
    assert len(distances) == len(villages)
    for nom, (node, distance) in distances.items():
        assert isinstance(node, int)
        assert distance >= 0.0


def test_snap_destinations_distances_couvre_toutes_les_destinations(demo_graph) -> None:
    distances = snap_destinations_distances(demo_graph)
    from src.roads.graph import DESTINATIONS

    assert set(distances) == set(DESTINATIONS)
    for nom, (node, distance) in distances.items():
        assert isinstance(node, int)
        assert distance >= 0.0


def test_rattachements_table_colonnes_et_statut(demo_graph) -> None:
    villages = load_villages()
    table = rattachements_table(demo_graph, villages, seuil_m=1000.0)
    assert set(table.columns) == {"type", "nom", "noeud", "distance_m", "statut"}
    assert len(table) == len(villages) + 3  # 3 destinations
    assert set(table["statut"]) <= {"ok", "rattachement à vérifier"}


def test_aucun_village_exclu(demo_graph) -> None:
    villages = load_villages()
    distances = snap_villages_distances(demo_graph, villages)
    assert set(distances) == set(villages["nom"].astype(str))
