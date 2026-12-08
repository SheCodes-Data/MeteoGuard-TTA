"""Tests du contrôle de jointure Géoinformation."""

from __future__ import annotations

import sys
from pathlib import Path

import networkx as nx
import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "scripts"))

from check_join import (  # noqa: E402
    COLONNES_OBLIGATOIRES,
    analyser_jointure,
    ecrire_rapport,
)


def _graphe() -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph()
    graph.add_edge(1, 2, key=0, length=100.0)
    graph.add_edge(2, 1, key=0, length=100.0)
    graph.add_edge(2, 3, key=0, length=50.0)
    return graph


def _table() -> pd.DataFrame:
    ligne = {colonne: None for colonne in COLONNES_OBLIGATOIRES}
    ligne.update(
        {
            "u": 1,
            "v": 2,
            "key": 0,
            "longueur_m": 200.0,
            "susc_sig_niveau": "Élevé",
            "s1_freq_max": 0,
            "point_sensible": False,
        }
    )
    autre = dict(ligne)
    autre.update(
        {
            "u": 2,
            "v": 3,
            "key": 0,
            "longueur_m": None,
            "susc_sig_niveau": "Inconnu",
            "s1_freq_max": 9,
        }
    )
    hors = dict(ligne)
    hors.update({"u": 9, "v": 9, "key": 0, "longueur_m": 10.0, "susc_sig_niveau": "Faible"})
    return pd.DataFrame([ligne, autre, hors])


def test_anomalies_mineures_ne_rendent_pas_le_fichier_inutilisable() -> None:
    points = [
        {"u": 1, "v": 2, "key": 0},
        {"u": 9, "v": 9, "key": 0},
    ]

    resultat = analyser_jointure(_graphe(), _table(), points)

    assert resultat["utilisable"] is True
    assert resultat["code_retour"] == 0
    assert resultat["graphe_absentes_table"] == 1
    assert resultat["table_absentes_graphe"] == 1
    assert resultat["niveau_inconnu"] == 1
    assert resultat["s1_hors_plage"] == 1
    assert resultat["longueurs_incoherentes"] == 1
    assert resultat["points_absents_graphe"] == 1
    assert resultat["valeurs_manquantes"]["longueur_m"] == 1


def test_colonne_obligatoire_absente_rend_le_fichier_inutilisable() -> None:
    table = _table().drop(columns=["susc_sig_niveau"])

    resultat = analyser_jointure(_graphe(), table)

    assert resultat["utilisable"] is False
    assert resultat["code_retour"] == 2
    assert any("susc_sig_niveau" in erreur for erreur in resultat["erreurs"])


def test_rapport_est_ecrit_hors_de_data(tmp_path: Path) -> None:
    resultat = analyser_jointure(_graphe(), _table())
    rapport = tmp_path / "rapport.txt"

    ecrire_rapport(resultat, rapport)

    texte = rapport.read_text(encoding="utf-8")
    assert "contrôle de jointure" in texte
    assert "Arêtes du graphe" in texte
    assert "Code de retour" in texte
