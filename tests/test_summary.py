"""Tests du résumé de scénario (src/ui/summary.py)."""

from __future__ import annotations

from src.ui.summary import flood_summary, scenario_summary


def test_aucune_fermeture() -> None:
    indicateurs = {
        "troncons_fermes": 0,
        "villages_impactes": 0,
        "villages_isoles": 0,
        "trajets_coupes": 0,
        "allongement_max": 0.0,
    }
    assert scenario_summary(indicateurs) == (
        "ok",
        "Aucune fermeture simulée",
        "Cliquez sur un tronçon ou choisissez un axe pour lancer une simulation.",
    )


def test_un_village_impacte() -> None:
    indicateurs = {
        "troncons_fermes": 1,
        "villages_impactes": 1,
        "villages_isoles": 0,
        "trajets_coupes": 0,
        "allongement_max": 12.0,
    }
    niveau, titre, sous_texte = scenario_summary(indicateurs)
    assert niveau == "attention"
    assert titre == "1 village impacté · jusqu'à +12 min"
    assert isinstance(sous_texte, str) and sous_texte


def test_plusieurs_isoles_pluriel() -> None:
    indicateurs = {
        "troncons_fermes": 2,
        "villages_impactes": 3,
        "villages_isoles": 2,
        "trajets_coupes": 4,
        "allongement_max": 25.0,
    }
    niveau, titre, sous_texte = scenario_summary(indicateurs)
    assert niveau == "critique"
    assert titre == "2 villages isolés d'au moins une destination"
    assert "4 trajets coupés" in sous_texte
    assert "+25 min" in sous_texte


def test_singulier_isole() -> None:
    indicateurs = {
        "troncons_fermes": 1,
        "villages_impactes": 1,
        "villages_isoles": 1,
        "trajets_coupes": 1,
        "allongement_max": 8.0,
    }
    niveau, titre, sous_texte = scenario_summary(indicateurs)
    assert niveau == "critique"
    assert titre == "1 village isolé d'au moins une destination"
    assert "1 trajet coupé" in sous_texte


def test_isole_dune_seule_destination() -> None:
    indicateurs = {
        "troncons_fermes": 3,
        "villages_impactes": 20,
        "villages_allonges": 0,
        "villages_isoles_au_moins_une": 20,
        "villages_isoles_toutes": 0,
        "trajets_coupes": 20,
        "allongement_max": 0.0,
        "isoles_par_destination": {
            "Tétouan": 0,
            "Port de Tanger Med": 0,
            "Hôpital de Tétouan": 20,
        },
    }
    niveau, titre, sous_texte = scenario_summary(indicateurs)
    assert niveau == "critique"
    # Le titre dit de quoi les villages sont isolés, pas seulement « isolés ».
    assert titre == "20 villages isolés de l'hôpital de Tétouan"
    assert "20 trajets coupés" in sous_texte


def test_isoles_de_toutes_les_destinations() -> None:
    indicateurs = {
        "troncons_fermes": 3,
        "villages_impactes": 20,
        "villages_allonges": 2,
        "villages_isoles_au_moins_une": 20,
        "villages_isoles_toutes": 3,
        "trajets_coupes": 24,
        "allongement_max": 0.0,
        "isoles_par_destination": {
            "Tétouan": 3,
            "Port de Tanger Med": 3,
            "Hôpital de Tétouan": 20,
        },
    }
    niveau, titre, sous_texte = scenario_summary(indicateurs)
    assert niveau == "critique"
    assert titre == "3 villages isolés de toutes les destinations"
    assert "20 villages isolés d'au moins une destination" in sous_texte
    assert "2 villages allongés" in sous_texte


def test_flood_summary() -> None:
    assert flood_summary(0, 0, 3)[0] == "info"
    assert flood_summary(1, 0, 3)[0] == "attention"
    assert flood_summary(0, 2, 3)[0] == "attention"