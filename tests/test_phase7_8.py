"""Tests des calculs et composants des phases 7-8."""

from __future__ import annotations

import pandas as pd
import pytest
pytestmark = pytest.mark.slow

from src.roads.graph import load_villages
from src.routing import build_graph
from src.ui.situation import etat_donnees, part_risque_eleve, nombre_ponts
from src.ui.zone import construire_profil_zone
from src.ui.layers import etat_calques
from src.ui.badge import badge_html


def test_part_risque_eleve_vide():
    part, hauts, total = part_risque_eleve({}, 0)
    assert part == 0.0
    assert hauts == 0
    assert total == 0


def test_part_risque_eleve_coherent():
    """Numérateur <= dénominateur et pourcentage <= 100 sur la démonstration."""
    from src.roads.graph import _build_demo_graph, segment_count
    from src.gis import get_road_risk_layer

    graph = _build_demo_graph()
    scores = get_road_risk_layer(graph, "SIG multicritère")
    total = segment_count(graph)
    part, hauts, total_ret = part_risque_eleve(scores, total)
    assert hauts <= total_ret
    assert 0.0 <= part <= 1.0


def test_etat_donnees_demo():
    graph = build_graph(warn=False)
    # Force demo by monkey? just call
    etat = etat_donnees(graph, "SIG multicritère")
    assert etat.libelle in {
        "Démonstration",
        "Provisoire",
        "Validé",
        "Données",
    }


def test_badge_html_statuts():
    for statut in ("Démonstration", "Provisoire", "Validé", "Non vérifié"):
        html = badge_html(statut)
        assert statut in html
        assert "mg-status-badge" in html


def test_etat_calques_structure():
    graph = build_graph(warn=False)
    groupes = etat_calques(graph)
    assert len(groupes) == 3
    noms = [g.nom for g in groupes]
    assert "Aléa" in noms and "Routes" in noms and "Repères" in noms


def test_construire_profil_zone_none():
    graph = build_graph(warn=False)
    villages = load_villages()
    scores = {}
    profil = construire_profil_zone(graph, villages, pd.DataFrame(), scores, "Zone inexistante")
    assert profil is None


def test_construire_profil_zone_reel():
    graph = build_graph(warn=False)
    from src.roads.graph import is_demo

    if is_demo(graph):
        pytest.skip("graphe de démonstration : le profil réel n'est pas testable")
    villages = load_villages()
    from src.gis import get_road_risk_layer
    scores = get_road_risk_layer(graph, "SIG multicritère")
    nom = str(villages["nom"].iloc[0])
    evenements = pd.DataFrame()
    profil = construire_profil_zone(graph, villages, evenements, scores, nom)
    assert profil is not None
    assert profil.nom == nom