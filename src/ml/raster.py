"""Calculs raster pour la susceptibilité ML (sans Streamlit).

Ce module lit uniquement les fichiers GeoTIFF de ``data/ml/`` en lecture seule.
Il ne charge jamais le modèle Random Forest et ne dépend que de ``rasterio``
et de ``numpy``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.transform import array_bounds
from rasterio.warp import (
    Resampling,
    calculate_default_transform,
    reproject,
    transform_bounds,
)

# Racine du projet (dossier meteoguard/), jamais de chemin absolu.
PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]
DATA_ML_DIR: Path = PROJECT_ROOT / "data" / "ml"
SCORE_PATH: Path = DATA_ML_DIR / "score_detection_sentinel1_v2.tif"
CLASS_PATH: Path = DATA_ML_DIR / "classe_detection_sentinel1_v2.tif"
SHAP_CSV_PATH: Path = DATA_ML_DIR / "interpretabilite" / "importance_shap_variables.csv"

SCORE_NODATA: float = -9999.0
CLASS_NODATA: int = 255
PIXEL_AREA_KM2: float = 0.0009

# Palettes écrites à la main (numpy), lisibles sur fond clair et sombre.
_SCORE_STOPS: np.ndarray = np.array([0.0, 0.25, 0.5, 0.75, 1.0], dtype=np.float64)
_SCORE_COLORS: np.ndarray = np.array(
    [
        [139, 163, 197],  # frost
        [73, 91, 125],     # steel
        [35, 53, 77],      # storm
        [2, 18, 47],       # oxford
        [107, 45, 92],     # isole
    ],
    dtype=np.float64,
)


def _as_array(obj: Any) -> np.ndarray:
    """Extrait un tableau depuis un tableau ou un couple (tableau, métadonnées)."""
    if isinstance(obj, tuple):
        obj = obj[0]
    if isinstance(obj, (list, tuple)):
        obj = np.asarray(obj)
    return np.asarray(obj)


@lru_cache(maxsize=1)
def _read_scores() -> tuple[np.ndarray, dict[str, Any]]:
    with rasterio.open(SCORE_PATH) as src:
        raw = src.read(1).astype(np.float32)
        transform = src.transform
        crs = src.crs
        bounds = src.bounds
        height, width = src.height, src.width
        nodata = src.nodata if src.nodata is not None else SCORE_NODATA
    arr = np.where(raw == nodata, np.nan, raw).astype(np.float32)
    meta = {
        "transform": transform,
        "crs": crs,
        "bounds": bounds,
        "width": width,
        "height": height,
        "shape": (height, width),
        "nodata": nodata,
        "resolution": 30.0,
        "pixel_area_km2": PIXEL_AREA_KM2,
    }
    return arr, meta


@lru_cache(maxsize=1)
def _read_classes() -> np.ndarray:
    with rasterio.open(CLASS_PATH) as src:
        raw = src.read(1)
    arr = raw.astype(np.uint8)
    if src.nodata is not None:
        arr = np.where(raw == src.nodata, CLASS_NODATA, arr).astype(np.uint8)
    return arr


def load_scores() -> tuple[np.ndarray, dict[str, Any]]:
    """Charge le raster des scores (float32, NoData -> NaN) et ses métadonnées."""
    arr, meta = _read_scores()
    return arr.copy(), dict(meta)


def load_initial_classes() -> np.ndarray:
    """Charge la classification initiale (255 = NoData)."""
    return _read_classes().copy()


def classify(scores: Any, seuil: float) -> np.ndarray:
    """Classe 1 si score >= seuil, 0 sinon ; NoData préservé (255)."""
    arr = _as_array(scores)
    out = np.full(arr.shape, CLASS_NODATA, dtype=np.uint8)
    valid = ~np.isnan(arr)
    out[valid] = (arr[valid] >= float(seuil)).astype(np.uint8)
    return out


def class_stats(scores: Any, seuil: float) -> dict[str, Any]:
    """Statistiques de classification pour un seuil donné."""
    arr = _as_array(scores)
    valid = ~np.isnan(arr)
    n_valid = int(valid.sum())
    classe1 = int((arr[valid] >= float(seuil)).sum()) if n_valid else 0
    classe0 = n_valid - classe1
    pct0 = (100.0 * classe0 / n_valid) if n_valid else 0.0
    pct1 = (100.0 * classe1 / n_valid) if n_valid else 0.0
    surf0 = classe0 * PIXEL_AREA_KM2
    surf1 = classe1 * PIXEL_AREA_KM2
    total_surf = n_valid * PIXEL_AREA_KM2
    return {
        "seuil": float(seuil),
        "pixels_valides": n_valid,
        "classe_0": classe0,
        "classe_1": classe1,
        "pourcentage_0": pct0,
        "pourcentage_1": pct1,
        "surface_classe_0_km2": surf0,
        "surface_classe_1_km2": surf1,
        "surface_totale_km2": total_surf,
    }


def score_histogram(scores: Any, bins: Any = 50) -> tuple[np.ndarray, np.ndarray]:
    """Histogramme des scores valides (counts, edges)."""
    arr = _as_array(scores)
    valid = arr[~np.isnan(arr)]
    counts, edges = np.histogram(valid, bins=bins, range=(0.0, 1.0))
    return counts, edges


def _palette_score() -> tuple[np.ndarray, np.ndarray]:
    """Récupère stops et couleurs (depuis src.ui.colors si possible)."""
    try:
        from src.ui.colors import SCORE_COLOR_RGB, SCORE_COLOR_STOPS

        return np.asarray(SCORE_COLOR_STOPS, dtype=np.float64), np.asarray(
            SCORE_COLOR_RGB, dtype=np.float64
        )
    except Exception:  # noqa: BLE001 — environnement sans src.ui
        return (
            np.array([0.0, 0.25, 0.5, 0.75, 1.0], dtype=np.float64),
            np.array(
                [
                    [255, 245, 200],
                    [255, 165, 0],
                    [220, 50, 50],
                    [139, 0, 0],
                    [75, 0, 130],
                ],
                dtype=np.float64,
            ),
        )


def render_score_rgba(
    scores: Any,
    alpha: int = 180,
    score_min_visible: float = 0.05,
    echelle: str = "racine",
) -> np.ndarray:
    """Image RGBA (H, W, 4) du score continu, NoData transparent.

    ``score_min_visible`` masque (alpha 0) les scores strictement inférieurs.
    ``echelle`` vaut ``"racine"`` (couleur selon sqrt(score)) ou ``"lineaire"``.
    """
    arr = _as_array(scores)
    h, w = arr.shape
    out = np.zeros((h, w, 4), dtype=np.uint8)
    valid = ~np.isnan(arr)
    stops, colors = _palette_score()
    # Valeur utilisée pour la couleur.
    clamped = np.clip(np.where(valid, arr, 0.0), 0.0, 1.0)
    if echelle == "racine":
        color_value = np.sqrt(clamped)
    else:
        color_value = clamped
    # Interpolation canal par canal.
    for channel in range(3):
        out[:, :, channel] = np.interp(
            color_value, stops, colors[:, channel]
        ).astype(np.uint8)
    visible = valid & (arr >= float(score_min_visible))
    out[:, :, 3] = np.where(visible, alpha, 0).astype(np.uint8)
    # NoData toujours transparent.
    out[:, :, 3] = np.where(valid, out[:, :, 3], 0).astype(np.uint8)
    return out


def render_class_rgba(classes: Any, alpha: int = 180) -> np.ndarray:
    """Image RGBA (H, W, 4) des classes, NoData transparent."""
    arr = _as_array(classes)
    h, w = arr.shape
    out = np.zeros((h, w, 4), dtype=np.uint8)
    valid = arr != CLASS_NODATA
    # classe 0 : frost discret, classe 1 : violet contrasté.
    out[:, :, 0] = np.where(valid & (arr == 1), 107, np.where(valid, 139, 0)).astype(np.uint8)
    out[:, :, 1] = np.where(valid & (arr == 1), 45, np.where(valid, 163, 0)).astype(np.uint8)
    out[:, :, 2] = np.where(valid & (arr == 1), 92, np.where(valid, 197, 0)).astype(np.uint8)
    out[:, :, 3] = np.where(valid, alpha, 0).astype(np.uint8)
    return out


def _reproject(data: np.ndarray, transform: Any, crs: Any) -> tuple[np.ndarray, Any]:
    height, width = data.shape[:2]
    src_bounds = array_bounds(height, width, transform)
    dst_crs = "EPSG:3857"
    dst_transform, dst_width, dst_height = calculate_default_transform(
        crs, dst_crs, width, height, *src_bounds
    )
    if data.ndim == 2:
        destination = np.zeros((dst_height, dst_width), dtype=data.dtype)
        reproject(
            source=data,
            destination=destination,
            src_transform=transform,
            src_crs=crs,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            resampling=Resampling.nearest,
        )
    else:
        destination = np.zeros((dst_height, dst_width, data.shape[2]), dtype=data.dtype)
        for band in range(data.shape[2]):
            reproject(
                source=data[:, :, band],
                destination=destination[:, :, band],
                src_transform=transform,
                src_crs=crs,
                dst_transform=dst_transform,
                dst_crs=dst_crs,
                resampling=Resampling.nearest,
            )
    left, bottom, right, top = transform_bounds(
        dst_crs, "EPSG:4326", *array_bounds(dst_height, dst_width, dst_transform)
    )
    bounds_latlon = [[bottom, left], [top, right]]
    return destination, bounds_latlon


def reproject_to_web_mercator(
    data: Any,
    transform: Any = None,
    crs: Any = None,
    meta: dict[str, Any] | None = None,
) -> tuple[np.ndarray, Any]:
    """Reprojette un raster vers EPSG:3857 et renvoie (tableau, emprise lat/lon)."""
    arr = _as_array(data)
    if meta is not None:
        transform = meta.get("transform", transform)
        crs = meta.get("crs", crs)
    if transform is None or crs is None:
        # Tente de récupérer depuis load_scores().
        s, m = _read_scores()
        if transform is None:
            transform = m["transform"]
        if crs is None:
            crs = m["crs"]
        if arr.shape != s.shape and arr.ndim == 2:
            pass
    return _reproject(arr, transform, crs)


