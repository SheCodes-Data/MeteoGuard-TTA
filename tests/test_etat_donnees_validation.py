"""Tests de la visibilité de l'état de validation des données."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.roads.graph import is_demo
from src.routing import build_graph
from src.ui.situation import _donnees_validees, etat_donnees, afficher_etat_donnees


def test_donnees_non_validees_par_defaut() -> None:
    # statut_donnees.json n'est pas modifié par le code : tant qu'il ne marque
    # pas « valide », les données restent non validées.
    assert _donnees_validees() is False


def test_statut_donnees_json_inchange() -> None:
    chemin = Path("data/statut_donnees.json")
    contenu = json.loads(chemin.read_text(encoding="utf-8"))
    assert contenu.get("statut_global") != "valide"


def test_etat_reel_livre_non_valide() -> None:
    graph = build_graph(warn=False)
    if is_demo(graph):
        pytest.skip("graphe de démonstration : l'état réel n'est pas testable")
    etat = etat_donnees(graph, "SIG multicritère")
    # Sur le graphe OSM réel, l'état est « Données » (pas « Validé »).
    assert etat.libelle == "Données"


def test_afficher_etat_donnees_callable() -> None:
    assert callable(afficher_etat_donnees)


def test_etat_demo_pour_graphe_demo() -> None:
    from src.roads.graph import _build_demo_graph

    graph = _build_demo_graph()
    etat = etat_donnees(graph, "SIG multicritère")
    assert etat.libelle == "Démonstration"
