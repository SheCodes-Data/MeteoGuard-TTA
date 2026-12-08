"""Façade machine learning (contrat avec LSI 1 et LSI 2).

Maquette conservée pour compatibilité ; l'interface n'utilise plus ces
données fictives.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import plotly.graph_objects as go

from src.demo.model import (
    CONFUSION_MATRICES,
    get_confusion_matrix,
    get_model_metrics,
    get_roc_curves,
    get_shap_importance,
)
from src.ui.colors import PALETTE
from src.ui.plotly_theme import TEMPLATE_NAME


def get_model_results() -> dict[str, Any]:
    """Résultats du modèle de susceptibilité (maquette)."""
    methods = list(CONFUSION_MATRICES)
    return {
        "metrics": get_model_metrics(),
        "roc": get_roc_curves(),
        "confusion": {method: get_confusion_matrix(method) for method in methods},
        "shap": get_shap_importance(),
        "disponible": bool(rasters_ml_disponibles()),
    }


def source_donnees() -> dict[str, str]:
    """Source des données ML en lecture seule (réel ou démonstration)."""
    try:
        ml_statut = "reel" if rasters_ml_disponibles() else "demonstration"
    except Exception:  # noqa: BLE001
        ml_statut = "demonstration"
    try:
        from src.demo.flood import is_available as _susc_dispo

        susceptibilite = "reelle" if _susc_dispo() else "demonstration"
    except Exception:  # noqa: BLE001
        susceptibilite = "demonstration"
    return {"susceptibilite": susceptibilite, "ml": ml_statut}


PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]
DATA_ML_DIR: Path = PROJECT_ROOT / "data" / "ml"
SCORE_PATH: Path = DATA_ML_DIR / "score_detection_sentinel1_v2.tif"
CLASS_PATH: Path = DATA_ML_DIR / "classe_detection_sentinel1_v2.tif"


def _chemins_rasters_ml() -> list[Path]:
    """Chemins candidats des deux rasters ML (facade et module raster)."""
    chemins: list[Path] = []
    for nom_module in (__name__, "src.ml.raster"):
        try:
            module = sys.modules.get(nom_module)
            if module is None:
                module = __import__(nom_module, fromlist=["*"])
        except Exception:  # noqa: BLE001
            continue
        for attribut in ("SCORE_PATH", "CLASS_PATH"):
            valeur = getattr(module, attribut, None)
            if valeur is not None:
                chemins.append(Path(valeur))
    # Repli si aucun module n'expose les chemins.
    if not chemins:
        racine = Path(__file__).resolve().parents[2]
        chemins = [
            racine / "data" / "ml" / "score_detection_sentinel1_v2.tif",
            racine / "data" / "ml" / "classe_detection_sentinel1_v2.tif",
        ]
    # Déduplique sans changer l'ordre.
    uniques: list[Path] = []
    for chemin in chemins:
        if chemin not in uniques:
            uniques.append(chemin)
    return uniques


def _raster_lisible(chemin: Path) -> bool:
    """Vrai si le raster existe et peut être lu (métadonnées + données)."""
    try:
        if not chemin.is_file():
            return False
        import rasterio

        with rasterio.open(chemin) as source:
            source.read(1)
        return True
    except Exception:  # noqa: BLE001
        return False


def rasters_ml_disponibles() -> bool:
    """Vrai si les deux rasters ML sont présents et lisibles."""
    chemins = _chemins_rasters_ml()
    if len(chemins) < 2:
        return False
    return all(_raster_lisible(chemin) for chemin in chemins)


def is_available() -> bool:
    """Compatibilité : disponibilité réelle du ML selon les rasters."""
    return rasters_ml_disponibles()


def get_shap_figure() -> go.Figure:
    """Figure Plotly de l'importance des variables (maquette)."""
    importance = get_shap_importance()
    figure = go.Figure(
        go.Bar(
            x=importance["importance"],
            y=importance["variable"],
            orientation="h",
            marker={"color": PALETTE["storm"]},
        )
    )
    figure.update_layout(
        xaxis_title="Importance relative",
        yaxis_title="",
        template=TEMPLATE_NAME,
        height=360,
        margin={"l": 140, "r": 20, "t": 20, "b": 40},
        yaxis={"autorange": "reversed"},
    )
    return figure