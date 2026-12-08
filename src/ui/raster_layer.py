"""Encapsulation LSI2 des calculs raster ML (src.ml.raster).

La page FloodMap n'appelle qu'une seule fonction : ``carte_score_ml``.
"""

from __future__ import annotations

from typing import Any

import folium
from PIL import Image


import numpy as np


def carte_classification_ml(
    carte: folium.Map,
    seuil: float = 0.5,
    opacite: float = 0.6,
) -> folium.Map:
    """Ajoute la classification ML (classes 0/1 selon le seuil) sur ``carte``."""
    from src.ml.raster import (
        classify,
        load_scores,
        render_class_rgba,
        reproject_to_web_mercator,
    )

    scores, meta = load_scores()
    classes = classify(scores, float(seuil))
    web, bounds = reproject_to_web_mercator(
        render_class_rgba(classes), meta["transform"], meta["crs"]
    )
    img = Image.fromarray(web.astype("uint8"), mode="RGBA")
    folium.raster_layers.ImageOverlay(
        image=img,
        bounds=bounds,
        opacity=opacite,
        name=f"Classification ML — seuil {float(seuil):.2f}",
    ).add_to(carte)
    return carte


def score_ml_au_point(lat: float, lon: float) -> float | None:
    """Score ML au point (lat, lon), ou ``None`` si hors raster / NoData."""
    from src.ml.raster import _read_scores

    try:
        arr, meta = _read_scores()
    except Exception:  # noqa: BLE001
        return None
    transform = meta.get("transform")
    if transform is None:
        return None
    try:
        col, row = ~transform * (float(lon), float(lat))
    except Exception:  # noqa: BLE001
        return None
    row_i = int(round(float(row)))
    col_i = int(round(float(col)))
    if row_i < 0 or col_i < 0 or row_i >= arr.shape[0] or col_i >= arr.shape[1]:
        return None
    valeur = arr[row_i, col_i]
    if not np.isfinite(valeur):
        return None
    return float(valeur)


def carte_score_ml(
    carte: folium.Map,
    masquer_faibles: bool = True,
    echelle: str = "Racine carrée",
    opacite: float = 0.5,
) -> folium.Map:
    """Ajoute la surcouche « Score ML » sur ``carte`` et la renvoie."""
    from src.ml.raster import (
        load_scores,
        render_score_rgba,
        reproject_to_web_mercator,
    )

    scores, meta = load_scores()
    score_min_visible = 0.05 if masquer_faibles else 0.0
    echelle_code = "racine" if echelle == "Racine carrée" else "lineaire"
    web, bounds = reproject_to_web_mercator(
        render_score_rgba(scores, score_min_visible=score_min_visible, echelle=echelle_code),
        meta["transform"],
        meta["crs"],
    )
    img = Image.fromarray(web.astype("uint8"), mode="RGBA")
    folium.raster_layers.ImageOverlay(
        image=img, bounds=bounds, opacity=opacite, name="Score ML — Random Forest V2"
    ).add_to(carte)
    return carte


# Réexport pour compatibilité (pages qui en ont besoin).
from src.ml.raster import (  # noqa: E402
    class_stats,
    classify,
    load_initial_classes,
    load_scores,
    reproject_to_web_mercator,
    render_class_rgba,
    render_score_rgba,
    score_histogram,
)

__all__ = [
    "carte_classification_ml",
    "carte_score_ml",
    "score_ml_au_point",
    "class_stats",
    "classify",
    "load_initial_classes",
    "load_scores",
    "reproject_to_web_mercator",
    "render_class_rgba",
    "render_score_rgba",
    "score_histogram",
]
