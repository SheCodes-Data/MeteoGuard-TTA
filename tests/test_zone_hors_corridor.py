"""Tests des villages hors corridor et du choix de la couche ML (bandeau).

Deux exigences de la Géoinformation :

* le corridor ne sera pas élargi : les villages confirmés hors corridor restent
  « Hors corridor », sans niveau et sans valeur inventée ;
* ``susceptibilite_ml.geojson`` est le modèle final dès qu'il existe (aucun
  bandeau), sinon ``susceptibilite_ml_provisoire.geojson`` est utilisé avec le
  bandeau provisoire — fichier jamais renommé.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from src.gis import loader
from src.demo import flood
from src.routing import build_graph
from src.ui.layers import etat_calques
from src.ui.zone import (
    HORS_CORRIDOR,
    SUSCEPTIBILITE_INCONNUE,
    niveau_susceptibilite,
    niveaux_villages,
)

#: Villages confirmés hors corridor par la Géoinformation.
VILLAGES_HORS_CORRIDOR: tuple[str, ...] = (
    "Melloussa",
    "Gueznaia",
    "Bni Harchen",
    "Aïn Lahsan",
    "Souk Kdim",
    "Al Hamra",
    "Bni Saïd",
)


def _ecrire(chemin: Path, features: list[dict]) -> None:
    """Écrit une FeatureCollection minimale."""
    chemin.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False),
        encoding="utf-8",
    )


def _polygone() -> dict:
    """Polygone couvrant largement le corridor et les villages de test."""
    return {
        "type": "Polygon",
        "coordinates": [
            [[-6.0, 35.0], [-5.0, 35.0], [-5.0, 36.0], [-6.0, 36.0], [-6.0, 35.0]]
        ],
    }


def _villages() -> pd.DataFrame:
    """Villages hors corridor confirmés, plus un village du corridor."""
    noms = [*VILLAGES_HORS_CORRIDOR, "Tétouan"]
    return pd.DataFrame(
        {
            "nom": noms,
            "lat": [35.60] * len(noms),
            "lon": [-5.30] * len(noms),
        }
    )


@pytest.fixture(autouse=True)
def _cache_vide() -> None:
    """Vide les caches du chargeur avant et après chaque test."""
    loader.clear_cache()
    yield
    loader.clear_cache()


def test_liste_confirmee_hors_corridor() -> None:
    """Les sept noms confirmés sont reconnus, casse et accents ignorés."""
    for nom in VILLAGES_HORS_CORRIDOR:
        assert loader.village_hors_corridor(nom) is True
    assert loader.village_hors_corridor("melloussa") is True
    assert loader.village_hors_corridor("BNI SAID") is True
    assert loader.village_hors_corridor("Ain Lahsan") is True
    assert loader.village_hors_corridor("Tétouan") is False
    assert loader.village_hors_corridor("") is False


def test_tableau_sans_couche_hors_corridor(monkeypatch, tmp_path: Path) -> None:
    """Sans couche d'emprise, les sept villages affichent « Hors corridor »."""
    monkeypatch.setattr(loader, "DATA_GIS_DIR", tmp_path)

    table = niveaux_villages(_villages())

    assert list(table.loc[:6, "Susceptibilité"]) == [HORS_CORRIDOR] * 7
    # Aucune valeur inventée pour les autres : tiret, pas « Hors corridor ».
    assert table.loc[7, "Susceptibilité"] == SUSCEPTIBILITE_INCONNUE


def test_corridor_present_ne_reattribue_rien(monkeypatch, tmp_path: Path) -> None:
    """Même avec une emprise qui les couvre, les sept villages restent hors corridor."""
    monkeypatch.setattr(loader, "DATA_GIS_DIR", tmp_path)
    _ecrire(tmp_path / "corridor_tta.geojson", [{"type": "Feature", "properties": {}, "geometry": _polygone()}])
    _ecrire(
        tmp_path / "susceptibilite_sig.geojson",
        [{"type": "Feature", "properties": {"niveau": "Très élevé"}, "geometry": _polygone()}],
    )

    for nom in VILLAGES_HORS_CORRIDOR:
        assert niveau_susceptibilite(35.60, -5.30, nom) == HORS_CORRIDOR

    # Un village dans le corridor garde le niveau de la couche.
    assert niveau_susceptibilite(35.60, -5.30, "Tétouan") == "Très élevé"
    # Sans nom, le point seul décide (comportement inchangé).
    assert niveau_susceptibilite(35.60, -5.30) == "Très élevé"


def test_bandeau_ml_selon_le_fichier(monkeypatch, tmp_path: Path) -> None:
    """Le bandeau provisoire disparaît dès que le fichier ML final existe."""
    monkeypatch.setattr(loader, "DATA_GIS_DIR", tmp_path)
    provisoire = {
        "type": "Feature",
        "properties": {"niveau": "Élevé", "LSI": 0.71},
        "geometry": _polygone(),
    }
    finale = {
        "type": "Feature",
        "properties": {"niveau": "Moyen"},
        "geometry": _polygone(),
    }

    _ecrire(tmp_path / "susceptibilite_ml_provisoire.geojson", [provisoire])
    assert flood.layer_is_provisional("Machine learning") is False

    _ecrire(tmp_path / "susceptibilite_ml.geojson", [finale])
    loader.clear_cache()
    assert flood.layer_is_provisional("Machine learning") is False

    # Le fichier provisoire n'est jamais renommé ni supprimé, mais n'est plus
    # utilisé comme couche « Machine learning ».
    assert (tmp_path / "susceptibilite_ml_provisoire.geojson").exists()


def test_ml_provisoire_absent_des_calques(monkeypatch, tmp_path: Path) -> None:
    """Le provisoire ne figure plus parmi les choix « Machine learning »."""
    monkeypatch.setattr(loader, "DATA_GIS_DIR", tmp_path)
    _ecrire(
        tmp_path / "susceptibilite_ml_provisoire.geojson",
        [{"type": "Feature", "properties": {"niveau": "Élevé"}, "geometry": _polygone()}],
    )
    graph = build_graph(warn=False)
    groupes = etat_calques(graph)
    ml = next(c for g in groupes for c in g.calques if c.cle == "susceptibilite_ml")
    assert ml.disponible is False

    _ecrire(
        tmp_path / "susceptibilite_ml.geojson",
        [{"type": "Feature", "properties": {"niveau": "Moyen"}, "geometry": _polygone()}],
    )
    loader.clear_cache()
    groupes = etat_calques(graph)
    ml = next(c for g in groupes for c in g.calques if c.cle == "susceptibilite_ml")
    assert ml.disponible is True
    assert loader.is_provisional("Machine learning") is False
    rapport = loader.susceptibility_report("Machine learning")
    assert rapport["fichier"] == "susceptibilite_ml.geojson"
