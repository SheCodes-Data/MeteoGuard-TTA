"""Façade géoinformation (contrat avec la Géoinformation).

Ce module expose ``get_susceptibility_layer``, ``get_road_risk_layer``,
``get_impacted_villages`` et ``get_critical_roads_ranking``. Aujourd'hui il
délègue aux maquettes de ``src/demo/flood.py`` et ``src/roads/risk.py`` ; la
Géoinformation remplacera seulement le corps des fonctions sans changer les
signatures ni la forme des retours.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from src.roads.graph import EdgeKey, load_graph, load_villages
from src.roads.ranking import rank_critical_edges
from src.roads.risk import road_risk_score
from src.roads.simulator import (
    STATUS_ISOLATED,
    STATUS_LABELS,
    STATUS_LONGER,
    STATUS_UNCHANGED,
    simulate,
    village_statuses,
)
from src.gis.loader import (
    load_corridor,
    load_road_risk_table,
    load_sensitive_roads,
    load_susceptibility_polygons,
    susceptibility_report,
)
from src.demo.flood import (
    METHODS,
    SUSCEPTIBILITY_LEVELS,
    FloodZone,
    get_susceptibility,
    high_level_count,
    is_available,
    layer_is_provisional,
    level_color,
    level_index,
    susceptibility_level_at,
    susceptibility_zones,
    zone_counts,
)
from src.demo.reports import (
    csv_bytes,
    flood_reports,
    geojson_bytes,
    load_flood_events,
    load_validated_reports,
    merged_flood_events,
    network_geojson,
    ranking_csv_bytes,
)
from src.roads.risk import (
    RISK_CLASSES,
    assessed_segment_count,
    high_risk_count,
    risk_class,
    risk_counts,
    road_risk_score,
    sensitive_motif_counts,
    sensitive_road_score,
    sensitive_roads_near_village,
    sensitive_roads_scores,
    sensitive_segment_count,
    unassessed_segment_count,
)
from src.roads.graph import (
    ZONE_BOUNDS,
    DESTINATIONS,
    is_demo,
    load_graph,
    load_villages,
)


def get_susceptibility_layer(methode: str) -> Any:
    """Couche de susceptibilité pour la méthode choisie.

    Les polygones de la Géoinformation (``data/gis``) sont utilisés lorsqu'ils
    sont présents ; sinon la maquette de ``src/demo/flood.py`` prend le relais.
    """
    return get_susceptibility(methode)


def get_road_risk_layer(graph: Any, methode: str) -> dict[EdgeKey, float]:
    """Scores RoadRisk 0-100 par tronçon (délégation à ``road_risk_score``).

    L'emprise du corridor (``data/gis/corridor_tta.geojson``) est transmise
    lorsqu'elle existe : les tronçons qui en sortent ne sont pas évalués et
    n'ont donc pas de score.
    """
    susceptibility = get_susceptibility_layer(methode)
    return road_risk_score(graph, susceptibility, load_corridor())


def get_impacted_villages(
    closed_edges: Any,
    graph: Any = None,
    villages: Any = None,
) -> pd.DataFrame:
    """Villages impactés par la fermeture de tronçons.

    Renvoie un DataFrame ``village, statut, delta_t, population``. La colonne
    ``population`` peut être vide si non renseignée.
    """
    if graph is None:
        graph = load_graph(warn=False)
    if villages is None:
        villages = load_villages()

    simulation = simulate(graph, villages, closed_edges=closed_edges)
    statuses = village_statuses(simulation)
    table = simulation.table

    rows: list[dict[str, Any]] = []
    for _, village_row in villages.iterrows():
        name = str(village_row["nom"])
        statut = statuses.get(name, STATUS_UNCHANGED)
        if statut not in (STATUS_LONGER, STATUS_ISOLATED):
            continue
        deltas = table.loc[table["village"] == name, "delta_t"]
        numeric = pd.to_numeric(deltas, errors="coerce").dropna()
        delta = float(numeric.max()) if not numeric.empty else None
        population = village_row.get("population", None)
        if pd.isna(population):
            population = None
        rows.append(
            {
                "village": name,
                # Statut au niveau du village : « Isolé d'au moins une destination ».
                "statut": STATUS_LABELS.get(statut, statut),
                "delta_t": delta,
                "population": population,
            }
        )
    return pd.DataFrame(rows, columns=["village", "statut", "delta_t", "population"])


def get_critical_roads_ranking(
    graph: Any = None,
    villages: Any = None,
) -> Any:
    """Classement des tronçons critiques (délégation à ``rank_critical_edges``)."""
    if graph is None:
        graph = load_graph(warn=False)
    if villages is None:
        villages = load_villages()
    return rank_critical_edges(graph, villages)


def source_donnees() -> dict[str, str]:
    """Source des données en lecture seule (réelle ou démonstration)."""
    try:
        from src.demo.flood import is_available as _susc_dispo

        susceptibilite = "reelle" if _susc_dispo() else "demonstration"
    except Exception:  # noqa: BLE001
        susceptibilite = "demonstration"
    try:
        from src.ml.facade import source_donnees as _ml_sd

        ml_statut = _ml_sd().get("ml", "demonstration")
    except Exception:  # noqa: BLE001
        ml_statut = "demonstration"
    return {"susceptibilite": susceptibilite, "ml": ml_statut}


__all__ = [
    "METHODS",
    "SUSCEPTIBILITY_LEVELS",
    "FloodZone",
    "get_susceptibility",
    "high_level_count",
    "is_available",
    "layer_is_provisional",
    "level_color",
    "level_index",
    "susceptibility_level_at",
    "susceptibility_zones",
    "zone_counts",
    "csv_bytes",
    "flood_reports",
    "geojson_bytes",
    "load_flood_events",
    "load_validated_reports",
    "merged_flood_events",
    "network_geojson",
    "ranking_csv_bytes",
    "RISK_CLASSES",
    "assessed_segment_count",
    "high_risk_count",
    "risk_class",
    "risk_counts",
    "road_risk_score",
    "unassessed_segment_count",
    "ZONE_BOUNDS",
    "DESTINATIONS",
    "is_demo",
    "load_graph",
    "load_villages",
    "get_susceptibility_layer",
    "get_road_risk_layer",
    "get_impacted_villages",
    "get_critical_roads_ranking",
    "source_donnees",
    "load_corridor",
    "load_road_risk_table",
    "load_sensitive_roads",
    "load_susceptibility_polygons",
    "susceptibility_report",
    "sensitive_motif_counts",
    "sensitive_road_score",
    "sensitive_roads_near_village",
    "sensitive_roads_scores",
    "sensitive_segment_count",
    "EdgeKey",
    "load_graph",
    "load_villages",
]