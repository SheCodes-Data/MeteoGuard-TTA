"""Statistiques du réseau routier, sans dépendance à Streamlit ni à Folium.

Ce module ne fait que lire le graphe : aucune fermeture n'est appliquée au
graphe d'origine. Il alimente l'aperçu de la page d'accueil et les cartes
synthétiques de la plateforme.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Final, Mapping

import networkx as nx
import pandas as pd

from .graph import (
    DESTINATIONS,
    EdgeKey,
    ensure_travel_times,
    segment_count,
    short_labels,
    snap_destinations,
    snap_villages,
    tag_values,
)
from .simulator import close_street_by_name, simulate
from .speeds import haversine_km
from .travel import travel_time

#: Type retenu lorsqu'un tronçon n'a pas de tag ``highway`` exploitable.
UNKNOWN_TYPE: str = "inconnu"


def part_du_reseau(numerateur: int, denominateur: int) -> float:
    """Part bornée entre 0 et 1, avec un dénominateur vide traité comme 0.

    Tous les affichages de part de réseau (risque élevé, scénarios) passent
    par cette fonction : le numérateur ne peut jamais dépasser le total affiché.
    """
    total = max(0, int(denominateur))
    if total == 0:
        return 0.0
    return min(1.0, max(0.0, int(numerateur) / total))


def _highway_label(highway: object) -> str:
    """Type principal d'un tronçon, en gérant listes et valeurs multiples.

    Les tags OSM peuvent être une chaîne, une liste ou une chaîne qui contient
    une liste ; la même souplesse que ``speed_for`` est appliquée ici.
    """
    if isinstance(highway, (list, tuple)):
        values = [str(item) for item in highway]
    elif isinstance(highway, str):
        text = highway.strip()
        if text.startswith("[") and text.endswith("]"):
            try:
                import ast

                parsed = ast.literal_eval(text)
            except (SyntaxError, ValueError):
                parsed = None
            values = [str(item) for item in parsed] if isinstance(parsed, list) else [text]
        else:
            values = [text]
    else:
        values = []

    for value in values:
        for part in value.replace("|", ";").replace(";", ",").split(","):
            label = part.strip().lower()
            if label:
                return label
    return UNKNOWN_TYPE


def _length_m(graph: nx.MultiDiGraph, u: int, v: int, data: Mapping[str, object]) -> float:
    """Longueur d'un tronçon en mètres, avec repli sur les extrémités."""
    try:
        length = float(data.get("length", 0.0) or 0.0)
    except (TypeError, ValueError):
        length = 0.0
    if length > 0:
        return length
    start, end = graph.nodes[u], graph.nodes[v]
    return 1000.0 * haversine_km(start["y"], start["x"], end["y"], end["x"])


def network_summary(graph: nx.MultiDiGraph) -> dict:
    """Résumé du réseau : tronçons physiques, longueur totale et part par type.

    Une route à double sens n'est comptée qu'une seule fois, comme dans le
    nombre de tronçons affiché sur les cartes. ``par_type`` associe chaque tag
    ``highway`` à sa longueur en kilomètres, du plus long au plus court.
    """
    seen: set[frozenset[int]] = set()
    par_type: dict[str, float] = {}
    total_km = 0.0

    for u, v, _key, data in graph.edges(keys=True, data=True):
        reference = frozenset((u, v))
        if reference in seen:
            continue
        seen.add(reference)
        length_km = _length_m(graph, u, v, data) / 1000.0
        total_km += length_km
        label = _highway_label(data.get("highway"))
        par_type[label] = par_type.get(label, 0.0) + length_km

    ordonne = dict(
        sorted(
            ((label, round(km, 1)) for label, km in par_type.items()),
            key=lambda item: item[1],
            reverse=True,
        )
    )
    return {
        "troncons": segment_count(graph),
        "longueur_km": round(total_km, 1),
        "par_type": ordonne,
    }


def _destination_node(graph: nx.MultiDiGraph, destination: str) -> int | None:
    """Nœud routier de la destination demandée, avec message d'erreur clair."""
    if destination not in DESTINATIONS:
        raise ValueError(
            f"Destination inconnue : {destination!r}. "
            f"Destinations disponibles : {sorted(DESTINATIONS)}."
        )
    mapping = snap_destinations(graph, {destination: DESTINATIONS[destination]})
    return mapping.get(destination)


def village_times(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    destination: str = "Tétouan",
) -> pd.DataFrame:
    """Temps de trajet normal de chaque village vers une destination.

    Un seul Dijkstra est lancé, sur le graphe inversé depuis la destination :
    le coût est donc linéaire en nombre de nœuds, et non en nombre de villages.
    Les villages sans chemin sont exclus. Le tableau ``village, minutes`` est
    trié du temps le plus long au plus court.
    """
    target = _destination_node(graph, destination)
    if target is None:
        return pd.DataFrame(columns=["village", "minutes"])
    graph = ensure_travel_times(graph)
    reversed_graph = graph.reverse(copy=False)
    if target not in reversed_graph:
        return pd.DataFrame(columns=["village", "minutes"])

    distances = nx.single_source_dijkstra_path_length(
        reversed_graph, target, weight="travel_time"
    )
    villages_map = snap_villages(graph, villages)

    rows: list[dict[str, object]] = []
    for village_name, node in villages_map.items():
        minutes = distances.get(node)
        if minutes is None:
            continue
        rows.append({"village": village_name, "minutes": round(float(minutes), 1)})

    table = pd.DataFrame(rows, columns=["village", "minutes"])
    return table.sort_values("minutes", ascending=False, ignore_index=True)


def reference_trip(
    graph: nx.MultiDiGraph,
    origin: str = "Port de Tanger Med",
    destination: str = "Tétouan",
) -> float | None:
    """Temps de trajet de référence (minutes), ou ``None`` s'il est impossible."""
    nodes = snap_destinations(graph)
    start = nodes.get(origin)
    end = nodes.get(destination)
    if start is None or end is None:
        return None
    minutes, _path = travel_time(graph, start, end)
    return None if minutes is None else round(float(minutes), 1)


#: Références d'axes nationaux : RN16, RN2 (Maroc) ou N-352, N13 (démonstration).
_NATIONAL_AXIS_RE: Final[re.Pattern[str]] = re.compile(
    r"^(?:RN|N)-?\d+[A-Z]?$", re.IGNORECASE
)


def _ordered_axes(comptes: Counter[str]) -> list[str]:
    """Axes du plus fréquent au moins fréquent, puis par ordre alphabétique."""
    return sorted(comptes, key=lambda value: (-comptes[value], value.upper()))


def main_axis(graph: nx.MultiDiGraph) -> str | None:
    """Axe principal présent dans le graphe, ou ``None`` s'il n'y en a pas.

    ``RN16`` est retenu en priorité, sinon l'axe national qui porte le plus de
    tronçons (``N13`` dans la démonstration). Les références OSM sont examinées
    avant les noms, car le graphe de démonstration ne porte que des noms. Sur le
    vrai réseau, la ``N13`` de la démonstration n'existe pas : c'est ``RN16``
    qui est choisi.
    """
    refs: Counter[str] = Counter()
    names: Counter[str] = Counter()
    for _, _, _, data in graph.edges(keys=True, data=True):
        refs.update(
            value
            for value in tag_values(data.get("ref"))
            if _NATIONAL_AXIS_RE.match(value)
        )
        names.update(
            value
            for value in tag_values(data.get("name"))
            if _NATIONAL_AXIS_RE.match(value)
        )

    for candidats in (refs, names):
        if not candidats:
            continue
        ordonnes = _ordered_axes(candidats)
        for value in ordonnes:
            if value.upper() == "RN16":
                return value
        return ordonnes[0]
    return None


def busiest_axes(graph: nx.MultiDiGraph, limit: int = 3) -> list[str]:
    """Axes portant le plus de tronçons : références d'abord, puis noms."""
    refs: Counter[str] = Counter()
    names: Counter[str] = Counter()
    for _, _, _, data in graph.edges(keys=True, data=True):
        refs.update(short_labels(data.get("ref")))
        names.update(short_labels(data.get("name")))
    comptes = refs or names
    return [label for label, _ in comptes.most_common(limit)]


def flagship_scenario(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    axe: str | None = None,
) -> dict | None:
    """Scénario phare : fermeture de l'axe principal du graphe.

    Sans axe imposé, ``main_axis`` choisit l'axe structurant : ``RN16`` s'il est
    présent, sinon le premier axe national, sinon le tronçon n°1 du classement
    critique. Un axe imposé mais absent du graphe retombe aussi sur ce
    classement. L'axe est fermé en entier par ``close_street_by_name``, qui
    accepte un nom ou une référence. Le graphe d'origine n'est jamais modifié :
    ``simulate`` travaille sur une copie. Renvoie ``None`` si aucun tronçon ne
    peut être fermé.
    """
    choisi = axe or main_axis(graph)
    closed: list[EdgeKey] = close_street_by_name(graph, choisi) if choisi else []
    label = choisi or ""

    if not closed:
        from .ranking import rank_critical_edges

        ranking = rank_critical_edges(graph, villages)
        if ranking.empty:
            return None
        first = ranking.iloc[0]
        closed = [(int(first["u"]), int(first["v"]), int(first["key"]))]
        label = str(first["troncon"])

    simulation = simulate(graph, villages, closed_edges=closed)
    if not simulation.closed_edges:
        return None
    return {
        "axe": label,
        "indicateurs": dict(simulation.indicators),
        "closed_edges": list(simulation.closed_edges),
    }
