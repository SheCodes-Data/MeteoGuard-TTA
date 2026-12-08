"""Susceptibilité aux inondations (FloodMap).

L'interface est volontairement stable : ``get_susceptibility(method)`` renvoie
une liste de zones. Les vraies couches de la Géoinformation (Pack 1) sont lues
dans ``data/gis/`` par :mod:`src.gis.loader` ; si un fichier manque, la fonction
retombe sur les zones circulaires de démonstration ci-dessous.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Final

from ..ui.colors import SUSCEPTIBILITY_COLORS

#: Nom de la méthode SIG multicritère (identique au champ des couches).
SIG_METHOD: Final[str] = "SIG multicritère"
#: Nom de la méthode Machine learning.
ML_METHOD: Final[str] = "Machine learning"

#: Niveaux de susceptibilité, du plus faible au plus fort.
SUSCEPTIBILITY_LEVELS: Final[tuple[str, ...]] = (
    "Faible",
    "Moyen",
    "Élevé",
    "Très élevé",
)

#: Méthodes proposées dans le sélecteur de la page FloodMap.
METHODS: Final[tuple[str, str]] = (SIG_METHOD, ML_METHOD)


@dataclass(frozen=True)
class FloodZone:
    """Zone de susceptibilité.

    ``geometrie`` porte le polygone réel de la Géoinformation (déjà simplifié
    pour l'affichage) ; quand il est absent, la zone est un cercle de
    démonstration défini par ``lat``, ``lon`` et ``rayon_km``. Ces trois
    attributs restent toujours renseignés : ``lat``/``lon`` donnent le point
    représentatif et ``rayon_km`` l'emprise indicative (cercle de même surface).
    """

    nom: str
    niveau: str
    lat: float
    lon: float
    rayon_km: float
    geometrie: Any | None = None
    provisoire: bool = False
    lsi: float | None = None


#: Zones « SIG multicritère » de démonstration, le long des oueds.
_SIG_ZONES: Final[tuple[FloodZone, ...]] = (
    FloodZone("Oued Smir — aval de M'diq", "Très élevé", 35.6900, -5.3300, 2.6),
    FloodZone("Plaine de Martil", "Très élevé", 35.6180, -5.2820, 3.2),
    FloodZone("Oued Martil — embouchure", "Élevé", 35.6050, -5.2700, 2.0),
    FloodZone("Oued M'diq — zone urbanisée", "Élevé", 35.6780, -5.3180, 1.8),
    FloodZone("Quartier bas de Fnideq", "Moyen", 35.8490, -5.3600, 1.8),
    FloodZone("Oued Negro — Fnideq sud", "Moyen", 35.8380, -5.3650, 1.6),
    FloodZone("Zone industrielle Tanger Med", "Moyen", 35.8800, -5.5100, 2.4),
    FloodZone("Plaine de Jouamaa", "Moyen", 35.6540, -5.5050, 2.8),
    FloodZone("Bas-fonds de Ksar Sghir", "Moyen", 35.8450, -5.5560, 1.9),
    FloodZone("Périphérie ouest de Tétouan", "Faible", 35.5760, -5.3900, 2.4),
    FloodZone("Oued Martil — amont", "Faible", 35.5900, -5.3300, 2.2),
)

#: Zones « Machine learning » de démonstration : mêmes points, emprises et
#: niveaux légèrement différents pour que la comparaison soit visible.
_ML_ZONES: Final[tuple[FloodZone, ...]] = (
    FloodZone("Oued Smir — aval de M'diq", "Très élevé", 35.6900, -5.3300, 3.0),
    FloodZone("Plaine de Martil", "Très élevé", 35.6180, -5.2820, 3.6),
    FloodZone("Oued Martil — embouchure", "Très élevé", 35.6050, -5.2700, 2.4),
    FloodZone("Oued M'diq — zone urbanisée", "Élevé", 35.6780, -5.3180, 2.2),
    FloodZone("Quartier bas de Fnideq", "Élevé", 35.8490, -5.3600, 2.2),
    FloodZone("Oued Negro — Fnideq sud", "Moyen", 35.8380, -5.3650, 1.8),
    FloodZone("Zone industrielle Tanger Med", "Élevé", 35.8800, -5.5100, 2.8),
    FloodZone("Plaine de Jouamaa", "Moyen", 35.6540, -5.5050, 3.0),
    FloodZone("Bas-fonds de Ksar Sghir", "Moyen", 35.8450, -5.5560, 2.1),
    FloodZone("Périphérie ouest de Tétouan", "Moyen", 35.5760, -5.3900, 2.6),
    FloodZone("Oued Martil — amont", "Moyen", 35.5900, -5.3300, 2.4),
)

#: Libellé du nom de zone pour un niveau donné.
_ZONE_NAMES: Final[dict[str, str]] = {
    "Faible": "Susceptibilité faible",
    "Moyen": "Susceptibilité moyenne",
    "Élevé": "Susceptibilité élevée",
    "Très élevé": "Susceptibilité très élevée",
}


def _rayon_equivalent_km(surface_km2: float) -> float:
    """Rayon d'un cercle de même surface que la zone (km)."""
    return math.sqrt(max(surface_km2, 0.0) / math.pi)


def _zones_reelles(method: str) -> list[FloodZone]:
    """Zones issues des couches de la Géoinformation (vide si absentes)."""
    # Import différé : ``src.gis`` dépend de ce module via ``src.roads.risk``.
    from ..gis.loader import load_susceptibility_polygons

    zones: list[FloodZone] = []
    for polygone in load_susceptibility_polygons(method):
        lat, lon = polygone.centre
        zones.append(
            FloodZone(
                nom=_ZONE_NAMES.get(polygone.niveau, f"Zone {polygone.niveau.lower()}"),
                niveau=polygone.niveau,
                lat=lat,
                lon=lon,
                rayon_km=round(_rayon_equivalent_km(polygone.surface_km2), 1),
                geometrie=polygone.geometry_affichee,
                provisoire=polygone.provisoire,
                lsi=polygone.lsi,
            )
        )
    return zones


def get_susceptibility(method: str) -> list[FloodZone]:
    """Zones de susceptibilité pour la méthode choisie.

    Les polygones de la Géoinformation sont utilisés quand ils sont présents ;
    sinon, les zones circulaires de démonstration sont renvoyées.

    :param method: « SIG multicritère » ou « Machine learning ».
    :raises ValueError: si la méthode est inconnue.
    """
    if method not in METHODS:
        raise ValueError(f"Méthode de susceptibilité inconnue : {method!r}")
    reelles = _zones_reelles(method)
    if reelles:
        return reelles
    return list(_SIG_ZONES if method == SIG_METHOD else _ML_ZONES)


def susceptibility_zones(levels: list[str] | tuple[str, ...] | None = None) -> list[FloodZone]:
    """Zones SIG filtrées par niveau (toutes si ``levels`` est vide)."""
    zones = get_susceptibility(SIG_METHOD)
    if not levels:
        return zones
    selection = set(levels)
    return [zone for zone in zones if zone.niveau in selection]


def susceptibility_level_at(
    lat: float, lon: float, zones: list[FloodZone] | None = None
) -> str | None:
    """Niveau de susceptibilité en un point, ou ``None`` sans couche réelle.

    Aucune valeur n'est inventée : sans polygones (mode démonstration), la
    fonction renvoie ``None``.
    """
    from shapely.geometry import Point

    selection = list(zones) if zones is not None else get_susceptibility(SIG_METHOD)
    if not selection or any(getattr(zone, "geometrie", None) is None for zone in selection):
        return None
    point = Point(float(lon), float(lat))
    niveau: str | None = None
    for zone in selection:
        if zone.geometrie is not None and zone.geometrie.covers(point):
            if niveau is None or level_index(zone.niveau) > level_index(niveau):
                niveau = zone.niveau
    return niveau


def level_index(niveau: str) -> int:
    """Position d'un niveau dans l'échelle (0 = faible, 4 = très élevé)."""
    try:
        return SUSCEPTIBILITY_LEVELS.index(niveau)
    except ValueError:
        return 0


def level_color(niveau: str) -> str:
    """Couleur associée à un niveau de susceptibilité."""
    return SUSCEPTIBILITY_COLORS.get(niveau, SUSCEPTIBILITY_COLORS["Faible"])


def zone_counts(zones: list[FloodZone]) -> dict[str, int]:
    """Nombre de zones par niveau de susceptibilité (toutes les clés présentes)."""
    counts = {niveau: 0 for niveau in SUSCEPTIBILITY_LEVELS}
    for zone in zones:
        counts[zone.niveau] = counts.get(zone.niveau, 0) + 1
    return counts


def high_level_count(zones: list[FloodZone]) -> int:
    """Nombre de zones de niveau « Élevé » ou « Très élevé »."""
    counts = zone_counts(zones)
    return counts["Élevé"] + counts["Très élevé"]


def is_available() -> bool:
    """Vrai si les couches réelles de susceptibilité sont branchées."""
    from ..gis.loader import has_susceptibility

    return has_susceptibility(SIG_METHOD)


def layer_is_provisional(method: str) -> bool:
    """Vrai si la couche de cette méthode est provisoire (ML non finalisé)."""
    from ..gis.loader import is_provisional

    return is_provisional(method)
