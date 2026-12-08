"""Vitesses estimées par type de route et calcul des temps de trajet.

Les vitesses sont des estimations annoncées comme telles dans l'interface :
elles ne proviennent pas de mesures terrain.

Hypothèse pour les bretelles : un tag ``*_link`` (motorway_link, trunk_link,
primary_link, secondary_link, tertiary_link) n'a pas de vitesse propre dans la
table. Il reçoit 60 % de la vitesse de sa route parente, borné entre 30 et
60 km/h : une bretelle d'autoroute ne se prend pas à 100 km/h, et une bretelle
de route tertiaire reste au moins à la vitesse par défaut (30 km/h).
"""

from __future__ import annotations

import math
from typing import Any, Final

import networkx as nx

#: Vitesses moyennes estimées, en km/h, par valeur du tag OSM ``highway``.
SPEEDS_KMH: Final[dict[str, float]] = {
    "motorway": 100.0,
    "trunk": 80.0,
    "primary": 70.0,
    "secondary": 50.0,
    "tertiary": 40.0,
    "busway": 30.0,
    "residential": 30.0,
    "unclassified": 30.0,
    "living_street": 20.0,
    "track": 20.0,
}

#: Types parents dont une bretelle ``*_link`` dérive sa vitesse.
LINK_PARENTS: Final[tuple[str, ...]] = (
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
)

#: Part de la vitesse du type parent retenue pour une bretelle.
LINK_SPEED_RATIO: Final[float] = 0.6

#: Bornes de la vitesse d'une bretelle (km/h).
LINK_SPEED_MIN_KMH: Final[float] = 30.0
LINK_SPEED_MAX_KMH: Final[float] = 60.0

#: Vitesse retenue quand le type de route est inconnu (km/h).
DEFAULT_SPEED_KMH: Final[float] = 30.0

#: Rayon terrestre moyen utilisé pour les distances à vol d'oiseau (km).
_EARTH_RADIUS_KM: Final[float] = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance à vol d'oiseau entre deux points géographiques, en km."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def _link_speed(value: str) -> float | None:
    """Vitesse d'une bretelle ``*_link``, ou ``None`` si le parent est inconnu."""
    label = value.strip().lower()
    if label.endswith("_link"):
        label = label[: -len("_link")]
    parent_speed = SPEEDS_KMH.get(label)
    if parent_speed is None:
        return None
    return min(max(parent_speed * LINK_SPEED_RATIO, LINK_SPEED_MIN_KMH), LINK_SPEED_MAX_KMH)


def _known_speed(value: str) -> float | None:
    """Vitesse de la table pour une valeur de tag, ou ``None`` si inconnue."""
    label = value.strip().lower()
    if not label:
        return None
    if label.endswith("_link"):
        return _link_speed(label)
    return SPEEDS_KMH.get(label)


def _text_speeds(text: str) -> list[float]:
    """Vitesses reconnues dans un tag texte, gérant « | », « ; » et « , »."""
    speeds: list[float] = []
    for group in text.replace("|", ";").split(";"):
        for value in group.split(","):
            speed = _known_speed(value)
            if speed is not None:
                speeds.append(speed)
    return speeds


def speed_for(highway: str | list[str] | None) -> float:
    """Renvoie la vitesse estimée (km/h) pour un tag ``highway`` OSM.

    Accepte un texte, une liste ou un texte qui contient une liste. Lorsqu'un
    tag porte plusieurs valeurs (« trunk|primary », « secondary;primary »), la
    vitesse la plus élevée l'emporte : c'est le classement le plus favorable
    de la voie qui décide, comme pour les listes OSMnx.
    """
    if isinstance(highway, (list, tuple, set)):
        return max((speed_for(item) for item in highway), default=DEFAULT_SPEED_KMH)
    if not highway:
        return DEFAULT_SPEED_KMH
    text = str(highway).strip()
    if text.startswith("[") and text.endswith("]"):
        try:
            import ast

            parsed = ast.literal_eval(text)
        except (SyntaxError, ValueError):
            parsed = None
        if isinstance(parsed, list):
            return max((speed_for(item) for item in parsed), default=DEFAULT_SPEED_KMH)
    speeds = _text_speeds(text)
    return max(speeds) if speeds else DEFAULT_SPEED_KMH


def _edge_length_m(graph: nx.MultiDiGraph, u: int, v: int, data: dict[str, Any]) -> float:
    """Longueur d'une arête en mètres (attribut OSM ou distance des extrémités)."""
    try:
        length = float(data.get("length", 0.0))
    except (TypeError, ValueError):
        length = 0.0
    if length > 0:
        return length
    start, end = graph.nodes[u], graph.nodes[v]
    return 1000.0 * haversine_km(start["y"], start["x"], end["y"], end["x"])


def add_travel_times(graph: nx.MultiDiGraph) -> nx.MultiDiGraph:
    """Ajoute ``speed_kmh`` et ``travel_time`` (minutes) à chaque arête du graphe.

    Le graphe est modifié sur place puis renvoyé, ce qui permet d'enchaîner
    ``add_travel_times(graphe)`` directement dans le script de construction.
    """
    for u, v, _key, data in graph.edges(keys=True, data=True):
        speed = speed_for(data.get("highway"))
        length_km = _edge_length_m(graph, u, v, data) / 1000.0
        data["speed_kmh"] = speed
        data["travel_time"] = (length_km / speed) * 60.0 if speed > 0 else 0.0
    graph.graph["_travel_times_ok"] = True
    return graph


def speeds_table() -> list[tuple[str, float]]:
    """Table type → vitesse (km/h), bretelles ``*_link`` incluses, triée.

    Les bretelles sont calculées à partir de ``LINK_SPEED_RATIO`` : la table
    affichée dans « Données et méthode » reste ainsi la seule source, sans
    recopie de valeurs dans la page.
    """
    rows = dict(SPEEDS_KMH)
    for parent in LINK_PARENTS:
        link = f"{parent}_link"
        speed = _link_speed(link)
        rows[link] = speed if speed is not None else DEFAULT_SPEED_KMH
    return sorted(rows.items(), key=lambda item: (-item[1], item[0]))
