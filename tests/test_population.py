"""Tests de la gestion de la population vide (RGPH 2024 non renseignée)."""

from __future__ import annotations

import pandas as pd

from src.roads.graph import load_villages, population_summary


def test_population_vide_pas_de_nan() -> None:
    villages = load_villages()
    # Aucune valeur NaN affichable : la colonne contient pd.NA (ou None).
    assert "population" in villages.columns
    assert villages["population"].isna().all()
    # Aucun « nan » dans la représentation textuelle.
    texte = villages.to_string()
    assert "nan" not in texte.lower()
    assert population_summary(villages) == "n.c."


def test_population_summary_vide() -> None:
    vide = pd.DataFrame(columns=["nom", "lat", "lon", "population"])
    assert population_summary(vide) == "n.c."
    assert "nan" not in vide.to_string().lower()
