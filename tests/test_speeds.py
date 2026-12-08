"""Tests des vitesses estimées par type de route (``src/roads/speeds.py``)."""

from __future__ import annotations

import networkx as nx
import pytest

from src.roads.speeds import (
    DEFAULT_SPEED_KMH,
    LINK_PARENTS,
    LINK_SPEED_MAX_KMH,
    LINK_SPEED_MIN_KMH,
    LINK_SPEED_RATIO,
    SPEEDS_KMH,
    add_travel_times,
    speed_for,
    speeds_table,
)


def _vitesse_bretelle(parent: str) -> float:
    """Vitesse attendue d'une bretelle : 60 % du parent, bornée 30–60 km/h."""
    return min(
        max(SPEEDS_KMH[parent] * LINK_SPEED_RATIO, LINK_SPEED_MIN_KMH),
        LINK_SPEED_MAX_KMH,
    )


def test_types_ajoutes_busway_et_living_street() -> None:
    assert SPEEDS_KMH["busway"] == 30.0
    assert SPEEDS_KMH["living_street"] == 20.0
    assert speed_for("busway") == 30.0
    assert speed_for("living_street") == 20.0


def test_vitesses_des_bretelles_derivees_du_parent() -> None:
    attendu = {
        "motorway_link": 60.0,
        "trunk_link": 48.0,
        "primary_link": 42.0,
        "secondary_link": 30.0,
        "tertiary_link": 30.0,
    }
    for link, vitesse in attendu.items():
        assert speed_for(link) == vitesse


def test_bretelles_bornees_et_coherentes_avec_le_parent() -> None:
    for parent in LINK_PARENTS:
        vitesse = speed_for(f"{parent}_link")
        assert vitesse == _vitesse_bretelle(parent)
        assert LINK_SPEED_MIN_KMH <= vitesse <= LINK_SPEED_MAX_KMH


def test_bretelle_au_parent_inconnu_garde_la_vitesse_par_defaut() -> None:
    assert speed_for("foo_link") == DEFAULT_SPEED_KMH
    assert speed_for("track_link") == DEFAULT_SPEED_KMH


def test_tags_en_liste_prennent_la_vitesse_la_plus_elevee() -> None:
    assert speed_for("trunk|primary") == SPEEDS_KMH["trunk"]
    assert speed_for("primary|secondary") == SPEEDS_KMH["primary"]
    assert speed_for("secondary|primary") == SPEEDS_KMH["primary"]
    assert speed_for("tertiary_link|tertiary") == SPEEDS_KMH["tertiary"]
    assert speed_for("trunk;primary") == SPEEDS_KMH["trunk"]
    assert speed_for("primary,secondary") == SPEEDS_KMH["primary"]


def test_tags_en_liste_ou_texte_type() -> None:
    assert speed_for(["trunk", "primary"]) == SPEEDS_KMH["trunk"]
    assert speed_for(("secondary", "primary")) == SPEEDS_KMH["primary"]
    assert speed_for(["motorway_link", "trunk"]) == SPEEDS_KMH["trunk"]
    assert speed_for([]) == DEFAULT_SPEED_KMH
    assert speed_for(None) == DEFAULT_SPEED_KMH
    assert speed_for("") == DEFAULT_SPEED_KMH
    assert speed_for("  Motorway  ") == SPEEDS_KMH["motorway"]


def test_type_inconnu_ou_valeur_vide() -> None:
    assert speed_for("type_inconnu") == DEFAULT_SPEED_KMH
    assert speed_for("|") == DEFAULT_SPEED_KMH
    assert speed_for("inconnu|secondary") == SPEEDS_KMH["secondary"]


def test_speeds_table_expose_les_bretelles_et_les_types_ajoutes() -> None:
    table = dict(speeds_table())
    assert {"busway", "living_street"} <= set(table)
    for parent in LINK_PARENTS:
        assert table[f"{parent}_link"] == speed_for(f"{parent}_link")
    vitesses = [vitesse for _, vitesse in speeds_table()]
    assert vitesses == sorted(vitesses, reverse=True)
    assert all(vitesse > 0 for vitesse in vitesses)


def test_add_travel_times_sur_les_bretelles() -> None:
    graph = nx.MultiDiGraph()
    graph.add_node(1)
    graph.add_node(2)
    graph.add_edge(1, 2, key=0, highway="motorway_link", length=1000.0)
    graph.add_edge(2, 1, key=0, highway="living_street", length=1000.0)

    add_travel_times(graph)

    assert graph[1][2][0]["speed_kmh"] == 60.0
    assert graph[1][2][0]["travel_time"] == pytest.approx(1.0)
    assert graph[2][1][0]["speed_kmh"] == 20.0
    assert graph[2][1][0]["travel_time"] == pytest.approx(3.0)
