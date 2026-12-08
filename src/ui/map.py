"""Cartes Folium de la plateforme. Aucun calcul métier ici : uniquement du rendu."""

from __future__ import annotations

import html
from typing import Mapping, Sequence

import folium
from folium.plugins import Fullscreen, LocateControl
import networkx as nx
import pandas as pd
from branca.element import Element

from ..gis.loader import geometry_to_geojson
from ..roads.graph import (
    DESTINATIONS,
    ZONE_BOUNDS,
    EdgeKey,
    canonical,
    edge_label,
    short_labels,
)
from ..roads.risk import (
    RISK_CLASSES,
    risk_class,
    sensitive_motif,
)
from ..roads.simulator import (
    STATUS_ISOLATED,
    STATUS_LABELS,
    STATUS_LONGER,
    STATUS_UNCHANGED,
)
from .events import badge_precision
from .zone import HORS_CORRIDOR, niveau_susceptibilite
from .colors import (
    CITIZEN_EVENT_COLOR,
    PALETTE,
    PRESS_EVENT_COLOR,
    RISK_COLORS,
    SENSITIVE_ROAD_COLORS,
    STATUS_COLORS,
    SUSCEPTIBILITY_COLORS,
    VILLAGE_COLOR,
    rgba,
)
from .style import legend_html

# Fichiers Leaflet servis localement (hors ligne) via Streamlit.
_LEAFLET_JS_LOCAL = "/app/static/vendor/leaflet.js"
_LEAFLET_CSS_LOCAL = "/app/static/vendor/leaflet.css"
folium.Map.default_js = [
    ("leaflet", _LEAFLET_JS_LOCAL),
    ("jquery", "https://code.jquery.com/jquery-3.7.1.min.js"),
    ("bootstrap", "https://cdn.jsdelivr.net/npm/bootstrap@5.2.2/dist/js/bootstrap.bundle.min.js"),
    ("awesome_markers", "https://cdnjs.cloudflare.com/ajax/libs/Leaflet.awesome-markers/2.0.2/leaflet.awesome-markers.js"),
]
folium.Map.default_css = [
    ("leaflet_css", _LEAFLET_CSS_LOCAL),
    ("bootstrap_css", "https://cdn.jsdelivr.net/npm/bootstrap@5.2.2/dist/css/bootstrap.min.css"),
    ("awesome_markers_font_css", "https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.2.0/css/all.min.css"),
    ("awesome_markers_css", "https://cdnjs.cloudflare.com/ajax/libs/Leaflet.awesome-markers/2.0.2/leaflet.awesome-markers.css"),
    ("awesome_rotate_css", "https://cdn.jsdelivr.net/gh/python-visualization/folium/folium/templates/leaflet.awesome.rotate.min.css"),
]


def _edge_coords(graph: nx.MultiDiGraph, u: int, v: int, data: Mapping[str, object]) -> list[list[float]]:
    """Coordonnées [lon, lat] d'une arête : géométrie OSM ou segment direct."""
    geometry = data.get("geometry")
    if geometry is not None and hasattr(geometry, "coords"):
        return [[round(float(point[0]), 6), round(float(point[1]), 6)] for point in geometry.coords]
    start, end = graph.nodes[u], graph.nodes[v]
    return [
        [round(float(start["x"]), 6), round(float(start["y"]), 6)],
        [round(float(end["x"]), 6), round(float(end["y"]), 6)],
    ]


def _edge_name(data: Mapping[str, object]) -> str:
    """Nom court d'une arête : partie latine, sinon référence, sinon type."""
    for field in ("name", "ref"):
        labels = short_labels(data.get(field))
        if labels:
            return " / ".join(labels)
    return _highway_label(data)


def _highway_tag(data: Mapping[str, object]) -> str:
    """Tag highway principal d'une arête."""
    raw = data.get("highway")
    if isinstance(raw, (list, tuple)):
        raw = raw[0] if raw else ""
    return str(raw or "").split(";")[0].strip().lower()


def _corridor_center(villages: pd.DataFrame) -> tuple[float, float]:
    """Centre approximatif du corridor, calculé sur les villages suivis."""
    if villages.empty:
        return 35.72, -5.42
    return float(villages["lat"].mean()), float(villages["lon"].mean())


def _segment_count(graph: nx.MultiDiGraph) -> int:
    """Nombre de tronçons physiques (chaque route comptée une seule fois)."""
    return len({frozenset((u, v)) for u, v, _key in graph.edges(keys=True)})


#: Types de route du réseau principal dessiné par défaut (autoroutes,
#: nationales, régionales et secondaires, bretelles comprises).
MAIN_NETWORK_TAGS: frozenset[str] = frozenset(
    {
        "motorway",
        "motorway_link",
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
    }
)


def _base_network_collection(
    graph: nx.MultiDiGraph, *, main_only: bool | None = None
) -> dict:
    """FeatureCollection du réseau de fond, une feature par tronçon physique.

    ``main_only=True`` ne garde que les routes principales et secondaires ;
    ``None`` filtre automatiquement les grands réseaux (> 3000 tronçons).
    """
    filtre = _segment_count(graph) > 3000 if main_only is None else main_only
    types_gardes = MAIN_NETWORK_TAGS if filtre else None
    seen: set[frozenset[int]] = set()
    features: list[dict] = []
    for u, v, _key, data in graph.edges(keys=True, data=True):
        reference = frozenset((u, v))
        if reference in seen:
            continue
        seen.add(reference)
        if types_gardes is not None and _highway_tag(data) not in types_gardes:
            continue
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": _edge_coords(graph, u, v, data)},
                "properties": {"name": html.escape(_edge_name(data))},
            }
        )
    return {"type": "FeatureCollection", "features": features}


_BASE_TILES: dict[str, dict[str, object]] = {
    "Neutre": {
        # Esri World Light Gray Base : fond gris clair, sans clé API.
        "tiles": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        "attr": "Tiles © Esri — World Light Gray Base",
        "subdomains": "",
        "max_native_zoom": 16,
    },
    "Plan": {
        "tiles": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attr": "© OpenStreetMap contributors",
        "subdomains": "",
    },
    "Relief": {
        "tiles": "https://tile.opentopomap.org/{z}/{x}/{y}.png",
        "attr": "© OpenTopoMap (CC-BY-SA)",
        "subdomains": "",
    },
    "Photo aérienne": {
        "tiles": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "attr": "Tiles © Esri",
        "subdomains": "",
    },
}


#: Noms des fonds de carte proposés, dans l'ordre d'affichage.
BASE_TILE_NAMES: tuple[str, ...] = tuple(_BASE_TILES)

#: Attribution de chaque fond de carte (rappelée dans les sources).
BASE_TILE_ATTR: dict[str, str] = {
    nom: str(config["attr"]) for nom, config in _BASE_TILES.items()
}


def _tiles_disponibles() -> bool:
    """Vérifie (une fois) si les tuiles de fond sont joignables."""
    global _TILES_OK
    if _TILES_OK is not None:
        return _TILES_OK
    import urllib.request

    try:
        urllib.request.urlopen(
            "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/"
            "World_Light_Gray_Base/MapServer/tile/0/0/0",
            timeout=2,
        )
        _TILES_OK = True
    except Exception:  # noqa: BLE001
        _TILES_OK = False
    return _TILES_OK


_TILES_OK: bool | None = None


def base_tile_layers(carte: folium.Map, choix: str = "Neutre") -> folium.Map:
    """Ajoute les fonds de carte proposés (Neutre, Plan, Relief, Photo aérienne).

    ``choix`` désigne le fond affiché par défaut. L'attribution de chaque fond
    est conservée sur la carte. Si les tuiles ne sont pas joignables, aucun
    fond n'est ajouté et un message est affiché.
    """
    if not _tiles_disponibles():
        try:
            import streamlit as st

            st.warning("Fond de carte indisponible hors ligne")
        except Exception:  # noqa: BLE001
            pass
        return carte
    for nom, config in _BASE_TILES.items():
        options: dict[str, object] = {}
        if "max_native_zoom" in config:
            options["max_native_zoom"] = config["max_native_zoom"]
        folium.TileLayer(
            tiles=str(config["tiles"]),
            attr=str(config["attr"]),
            name=nom,
            overlay=False,
            control=True,
            show=(nom == choix),
            subdomains=str(config.get("subdomains", "abc")),
            **options,
        ).add_to(carte)
    return carte


_TOOLTIP_STYLE: str = (
    f"font-family: Inter, system-ui, sans-serif; font-size: 12px; "
    f"color: {PALETTE['oxford']};"
)


def _tooltip(text: object) -> folium.Tooltip:
    """Infobulle stylée selon la charte, avec texte échappé."""
    return folium.Tooltip(html.escape(str(text)), style=_TOOLTIP_STYLE)


def _tooltip_markup(markup: str) -> folium.Tooltip:
    """Infobulle stylée à partir d'un HTML déjà échappé par l'appelant."""
    return folium.Tooltip(markup, style=_TOOLTIP_STYLE)


#: Libellés français des types de route OSM utilisés dans les infobulles.
_HIGHWAY_LABELS: dict[str, str] = {
    "motorway": "Autoroute",
    "motorway_link": "Bretelle d'autoroute",
    "trunk": "Voie rapide",
    "trunk_link": "Bretelle de voie rapide",
    "primary": "Nationale",
    "primary_link": "Bretelle de nationale",
    "secondary": "Route secondaire",
    "secondary_link": "Bretelle secondaire",
    "tertiary": "Route tertiaire",
    "tertiary_link": "Bretelle tertiaire",
    "residential": "Desserte locale",
    "unclassified": "Route non classée",
    "track": "Piste",
    "service": "Voie de service",
    "living_street": "Zone résidentielle",
    "busway": "Voie de bus",
}


def _highway_label(data: Mapping[str, object]) -> str:
    """Type de route lisible d'une arête (tag OSM traduit)."""
    tag = _highway_tag(data)
    return _HIGHWAY_LABELS.get(tag, tag.replace("_", " ").capitalize() if tag else "Route")


def _edge_speed_label(data: Mapping[str, object]) -> str:
    """Vitesse estimée d'une arête, prête pour une infobulle."""
    try:
        speed = float(data.get("speed_kmh"))
    except (TypeError, ValueError):
        return "—"
    return f"{speed:.0f} km/h"


def _add_susceptibility_layer(
    carte: folium.Map, susceptibility: Sequence[object], *, show: bool = True
) -> tuple[str, list[tuple[str, str]]] | None:
    """Dessine les zones de susceptibilité et renvoie leur entrée de légende."""
    zones = list(susceptibility or [])
    if not zones:
        return None
    couche = folium.FeatureGroup(name="Susceptibilité", show=show)
    niveaux_vus: list[str] = []
    provisoire_vue = False
    for zone in zones:
        niveau = str(getattr(zone, "niveau", "Faible"))
        couleur = SUSCEPTIBILITY_COLORS.get(niveau, SUSCEPTIBILITY_COLORS["Faible"])
        if niveau not in niveaux_vus:
            niveaux_vus.append(niveau)
        nom = str(getattr(zone, "nom", "Zone"))
        rayon = float(getattr(zone, "rayon_km", 0.0) or 0.0)
        geometrie = getattr(zone, "geometrie", None)
        provisoire = bool(getattr(zone, "provisoire", False))
        provisoire_vue = provisoire_vue or provisoire
        lsi = getattr(zone, "lsi", None)
        infobulle = (
            f"<strong>{html.escape(nom)}</strong><br>"
            f"Susceptibilité : {html.escape(niveau)}"
        )
        if geometrie is not None:
            details = "Polygone de la Géoinformation"
            if lsi is not None:
                details += f" · LSI {float(lsi):.2f}"
            if provisoire:
                details += " · couche provisoire"
            contenu = (
                f'<div style="font-family: Inter, system-ui, sans-serif; '
                f'color: {PALETTE["oxford"]}; font-size: 13px;">'
                f'<strong style="color: {PALETTE["storm"]};">{html.escape(nom)}</strong><br>'
                f"Susceptibilité : {html.escape(niveau)}<br>"
                f"{html.escape(details)}</div>"
            )
            folium.GeoJson(
                {
                    "type": "Feature",
                    "geometry": geometry_to_geojson(geometrie),
                    "properties": {"niveau": niveau, "nom": nom},
                },
                name=nom,
                style_function=lambda _feature, c=couleur: {
                    "color": c,
                    "weight": 1,
                    "fillColor": c,
                    "fillOpacity": 0.35,
                },
                tooltip=_tooltip_markup(infobulle),
                popup=folium.Popup(contenu, max_width=280),
            ).add_to(couche)
            continue
        contenu = (
            f'<div style="font-family: Inter, system-ui, sans-serif; '
            f'color: {PALETTE["oxford"]}; font-size: 13px;">'
            f'<strong style="color: {PALETTE["storm"]};">{html.escape(nom)}</strong><br>'
            f"Susceptibilité : {html.escape(niveau)}<br>"
            f"Emprise indicative : {rayon:.1f} km</div>"
        )
        folium.Circle(
            location=(float(getattr(zone, "lat")), float(getattr(zone, "lon"))),
            radius=rayon * 1000.0,
            color=couleur,
            weight=1,
            fill=True,
            fill_color=couleur,
            fill_opacity=0.35,
            tooltip=_tooltip_markup(infobulle),
            popup=folium.Popup(contenu, max_width=280),
        ).add_to(couche)
    couche.add_to(carte)
    ordre = [niveau for niveau in SUSCEPTIBILITY_COLORS if niveau in niveaux_vus]
    entrees = [(niveau, SUSCEPTIBILITY_COLORS[niveau]) for niveau in ordre]
    if provisoire_vue:
        entrees.append(("Couche ML provisoire", PALETTE["allonge"]))
    return "Susceptibilité", entrees


#: Nom de la couche d'emprise et couleur de son contour (palette uniquement).
CORRIDOR_LAYER_NAME: str = "Corridor TTA"


def _add_corridor_layer(
    carte: folium.Map, corridor: object | None, *, show: bool = True
) -> tuple[str, list[tuple[str, str]]] | None:
    """Trace le contour de l'emprise du corridor TTA (sans remplissage)."""
    if corridor is None:
        return None
    couche = folium.FeatureGroup(name=CORRIDOR_LAYER_NAME, show=show)
    folium.GeoJson(
        {
            "type": "Feature",
            "geometry": geometry_to_geojson(corridor),
            "properties": {"nom": CORRIDOR_LAYER_NAME},
        },
        name="Limite du corridor",
        style_function=lambda _feature: {
            "color": PALETTE["storm"],
            "weight": 2,
            "dashArray": "7 5",
            "fillOpacity": 0,
        },
        tooltip=_tooltip("Limite du corridor TTA"),
    ).add_to(couche)
    couche.add_to(carte)
    return CORRIDOR_LAYER_NAME, [("Limite du corridor", PALETTE["storm"])]


def _add_events_layer(
    carte: folium.Map, events: pd.DataFrame | None, *, show: bool = True
) -> tuple[str, list[tuple[str, str]]] | None:
    """Dessine presse et signalements citoyens validés, avec leur légende."""
    if events is None or events.empty:
        return None
    couche = folium.FeatureGroup(name="Points d'inondation", show=show)
    presse_vue = False
    citoyen_vu = False
    for evenement in events.itertuples(index=False):
        lieu = html.escape(str(getattr(evenement, "lieu", "")))
        date = html.escape(str(getattr(evenement, "date", "")))
        type_evt = html.escape(str(getattr(evenement, "type", "")))
        source_brute = str(getattr(evenement, "source", ""))
        source = html.escape(source_brute)
        citoyen = source_brute.casefold().startswith("signalement citoyen")
        couleur_point = CITIZEN_EVENT_COLOR if citoyen else PRESS_EVENT_COLOR
        libelle_point = "Signalement citoyen validé" if citoyen else "Point de presse"
        presse_vue = presse_vue or not citoyen
        citoyen_vu = citoyen_vu or citoyen
        badge = badge_precision(getattr(evenement, "precision", ""))
        adresse = str(getattr(evenement, "source_url", "") or "").strip()
        lien = (
            f'<br><a href="{html.escape(adresse)}" target="_blank" '
            'rel="noopener">Ouvrir la source</a>'
            if adresse.startswith(("http://", "https://"))
            else ""
        )
        detail = f"{date} — {type_evt}"
        contenu = (
            f'<div style="font-family: Inter, system-ui, sans-serif; '
            f'color: {PALETTE["oxford"]}; font-size: 13px;">'
            f'<strong style="color: {PALETTE["storm"]};">{lieu}</strong><br>'
            f"{detail}{badge}<br>"
            f"<em>{source}</em>{lien}</div>"
        )
        folium.CircleMarker(
            location=(float(evenement.lat), float(evenement.lon)),
            radius=5,
            color=PALETTE["blanc"],
            weight=2,
            fill=True,
            fill_color=couleur_point,
            fill_opacity=0.9,
            tooltip=_tooltip_markup(
                f"<strong>{lieu}</strong><br>{detail}{badge}<br><em>{source}</em>"
            ),
            popup=folium.Popup(contenu, max_width=300),
        ).add_to(couche)
    couche.add_to(carte)
    legendes: list[tuple[str, str]] = []
    if presse_vue:
        legendes.append(("Point de presse", PRESS_EVENT_COLOR))
    if citoyen_vu:
        legendes.append(("Signalement citoyen validé", CITIZEN_EVENT_COLOR))
    return "Points d'inondation", legendes


def _add_critical_layer(
    carte: folium.Map,
    graph: nx.MultiDiGraph,
    critical_edges: Sequence[tuple[EdgeKey, str]],
    *,
    show: bool = True,
) -> tuple[str, list[tuple[str, str]]] | None:
    """Dessine les tronçons critiques du classement (ligne violette)."""
    if not critical_edges:
        return None
    couche = folium.FeatureGroup(name="Tronçons critiques", show=show)
    dessines = False
    for edge, libelle in critical_edges:
        u, v, key = edge
        data = graph.get_edge_data(u, v, key)
        if data is None:
            continue
        dessines = True
        folium.PolyLine(
            locations=[
                (point[1], point[0]) for point in _edge_coords(graph, u, v, data)
            ],
            color=PALETTE["isole"],
            weight=5,
            opacity=0.85,
            tooltip=_tooltip(f"{libelle} — tronçon critique"),
            popup=folium.Popup(
                html.escape(f"{libelle} — tronçon critique"), max_width=260
            ),
        ).add_to(couche)
    if not dessines:
        return None
    couche.add_to(carte)
    return (
        "Tronçons critiques",
        [("Fermeture très impactante", PALETTE["isole"])],
    )


def _add_sensitive_roads_layer(
    carte: folium.Map,
    graph: nx.MultiDiGraph,
    sensitive_roads: pd.DataFrame | None,
    *,
    show: bool = True,
) -> tuple[str, list[tuple[str, str]]] | None:
    """Dessine les routes sensibles du Pack 3, colorées par motif.

    La table est déjà filtrée sur ``point_sensible`` par ``src/roads/risk.py``.
    Chaque tronçon physique n'est dessiné qu'une fois ; une clé absente du
    graphe est ignorée, sans géométrie inventée.
    """
    if sensitive_roads is None or sensitive_roads.empty:
        return None
    from ..roads.risk import sensitive_roads_rows

    features: list[dict] = []
    motifs_vus: list[str] = []
    dessines: set[frozenset[int]] = set()
    for index, row in sensitive_roads_rows(sensitive_roads).iterrows():
        try:
            u, v, key = int(index[0]), int(index[1]), int(index[2])
        except (TypeError, ValueError, IndexError):
            continue
        reference = frozenset((u, v))
        if reference in dessines:
            continue
        draw_u, draw_v = u, v
        data = graph.get_edge_data(u, v, key)
        if data is None:
            data = graph.get_edge_data(v, u, key)
            draw_u, draw_v = v, u
        if data is None:
            continue
        dessines.add(reference)
        motif = sensitive_motif(row)
        if motif not in motifs_vus:
            motifs_vus.append(motif)
        distance = row.get("dist_oued_m")
        frequence = row.get("s1_freq_max")
        distance_txt = (
            f"{float(distance):.0f} m"
            if distance is not None and not pd.isna(distance)
            else "—"
        )
        frequence_txt = (
            f"{float(frequence):g}"
            if frequence is not None and not pd.isna(frequence)
            else "—"
        )
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": _edge_coords(graph, draw_u, draw_v, data),
                },
                "properties": {
                    "route": edge_label(graph, (draw_u, draw_v, key)),
                    "type": _highway_label(row if str(row.get("highway", "")) else data),
                    "motif": motif,
                    "distance": distance_txt,
                    "frequence": frequence_txt,
                },
            }
        )
    if not features:
        return None

    couche = folium.FeatureGroup(name="Routes sensibles", show=show)
    folium.GeoJson(
        {"type": "FeatureCollection", "features": features},
        style_function=lambda feature: {
            "color": SENSITIVE_ROAD_COLORS.get(
                str(feature.get("properties", {}).get("motif", "")),
                PALETTE["steel"],
            ),
            "weight": 5,
            "opacity": 0.9,
        },
        tooltip=folium.GeoJsonTooltip(
            fields=["route", "type", "motif", "distance", "frequence"],
            aliases=[
                "Route",
                "Type",
                "Motif",
                "Distance à l'oued",
                "Fréquence Sentinel-1",
            ],
            style=_TOOLTIP_STYLE,
        ),
    ).add_to(couche)
    couche.add_to(carte)
    legendes = [
        (motif, couleur)
        for motif, couleur in SENSITIVE_ROAD_COLORS.items()
        if motif in motifs_vus
    ]
    return ("Routes sensibles (Pack 3)", legendes)


def _add_reports_layer(
    carte: folium.Map, reports: pd.DataFrame | None, *, show: bool = True
) -> tuple[str, list[tuple[str, str]]] | None:
    """Dessine les signalements citoyens validés, couche distincte de la presse."""
    if reports is None or reports.empty:
        return None
    couche = folium.FeatureGroup(name="Signalements validés", show=show)
    dessines = False
    for rapport in reports.itertuples(index=False):
        lat = getattr(rapport, "lat", None)
        lon = getattr(rapport, "lon", None)
        if lat is None or lon is None or pd.isna(lat) or pd.isna(lon):
            continue
        dessines = True
        reference = html.escape(str(getattr(rapport, "reference", "")))
        lieu = html.escape(str(getattr(rapport, "lieu", "")))
        date = html.escape(str(getattr(rapport, "date", "")))
        type_evt = html.escape(str(getattr(rapport, "type", "")))
        contenu = (
            f'<div style="font-family: Inter, system-ui, sans-serif; '
            f'color: {PALETTE["oxford"]}; font-size: 13px;">'
            f'<strong style="color: {PALETTE["storm"]};">{lieu}</strong><br>'
            f"{date} — {type_evt}<br>"
            f"Signalement citoyen validé — Validé par un modérateur<br><em>{reference}</em></div>"
        )
        folium.CircleMarker(
            location=(float(lat), float(lon)),
            radius=6,
            color=PALETTE["blanc"],
            weight=2,
            fill=True,
            fill_color=CITIZEN_EVENT_COLOR,
            fill_opacity=0.9,
            tooltip=_tooltip_markup(
                f"<strong>{lieu}</strong><br>{date} — {type_evt}"
                f"<br><em>{reference}</em>"
            ),
            popup=folium.Popup(contenu, max_width=300),
        ).add_to(couche)
    if not dessines:
        return None
    couche.add_to(carte)
    return ("Signalements validés", [("Signalement validé", CITIZEN_EVENT_COLOR)])


def _add_equipment_layer(
    carte: folium.Map, *, show: bool = True
) -> tuple[str, list[tuple[str, str]]] | None:
    """Dessine les équipements et destinations de référence (hôpital, port)."""
    equipements = [
        (nom, coordonnees)
        for nom, coordonnees in DESTINATIONS.items()
        if nom.startswith("Hôpital") or nom in {"Tétouan", "Port de Tanger Med"}
    ]
    if not equipements:
        return None
    couche = folium.FeatureGroup(name="Équipements", show=show)
    for nom, (lat, lon) in equipements:
        folium.CircleMarker(
            location=(lat, lon),
            radius=9,
            color=PALETTE["blanc"],
            weight=2,
            fill=True,
            fill_color=PALETTE["oxford"],
            fill_opacity=1.0,
            tooltip=_tooltip(f"Équipement : {nom}"),
            popup=folium.Popup(html.escape(f"Équipement : {nom}"), max_width=260),
        ).add_to(couche)
    couche.add_to(carte)
    return ("Équipements", [("Hôpital, port, ville", PALETTE["oxford"])])


def _village_detail_html(
    nom: str, libelle: str, detail: Mapping[str, str] | None
) -> str:
    """Contenu d'infobulle d'un village : statut global puis détail par destination."""
    lignes = [f"<strong>{html.escape(nom)}</strong> — {html.escape(libelle)}"]
    for destination, statut in (detail or {}).items():
        lignes.append(f"{html.escape(destination)} : {html.escape(statut)}")
    return "<br>".join(lignes)


def _add_base_network(
    carte: folium.Map,
    graph: nx.MultiDiGraph,
    group: folium.FeatureGroup | None = None,
    *,
    main_only: bool | None = None,
) -> None:
    """Dessine le réseau routier de fond en un seul GeoJson."""
    collection = _base_network_collection(graph, main_only=main_only)
    filtre = _segment_count(graph) > 3000 if main_only is None else main_only
    geojson = folium.GeoJson(
        collection,
        name="Réseau principal" if filtre else "Réseau routier",
        style_function=lambda _feature: {
            "color": PALETTE["route"],
            "weight": 1.2,
            "opacity": 0.6,
        },
        tooltip=folium.GeoJsonTooltip(
            fields=["name"],
            aliases=["Route"],
            style=_TOOLTIP_STYLE,
        ),
    )
    if group is not None:
        geojson.add_to(group)
    else:
        geojson.add_to(carte)


def _add_legends(
    carte: folium.Map,
    legends: list[tuple[str, list[tuple[str, str]]]],
    ouvert: bool = False,
) -> None:
    """Légende repliable unique, en bas à gauche, listant toutes les couches."""
    if not legends:
        return
    items: list[str] = []
    for titre, entries in legends:
        items.append(
            f'<div style="margin:4px 0 2px 0;font-weight:600;">{html.escape(str(titre))}</div>'
        )
        for libelle, couleur in entries:
            items.append(
                f'<div><span class="dot" style="background:{couleur};"></span>'
                f'{html.escape(str(libelle))}</div>'
            )
    contenu = "".join(items)
    legende = (
        '<details class="mg-legend"'
        f'{" open" if ouvert else ""} '
        'style="position:fixed;bottom:48px;left:18px;'
        'z-index:9999;max-width:250px;max-height:55vh;overflow:auto;">'
        '<summary style="cursor:pointer;">Légende</summary>'
        f'<div style="margin-top:6px;display:flex;flex-direction:column;gap:4px;">{contenu}</div>'
        '</details>'
    )
    carte.get_root().html.add_child(Element(legende))


def _add_sources_badge(carte: folium.Map, graph: nx.MultiDiGraph | None = None) -> None:
    """Pastille « Sources » dépliable, en bas à gauche."""
    demo = bool(graph is not None and graph.graph.get("source") == "demo")
    texte = "OpenStreetMap · HCP · données de démonstration" if demo else "OpenStreetMap · HCP"
    badge = (
        '<details style="position:fixed;bottom:10px;left:18px;z-index:9999;'
        'font-family:Inter,system-ui,sans-serif;font-size:11px;">'
        '<summary style="cursor:pointer;list-style:none;display:inline-block;'
        f'background:{PALETTE["oxford"]};color:{PALETTE["moonlight"]};'
        'border-radius:999px;padding:4px 10px;'
        f'box-shadow:0 1px 3px {rgba(PALETTE["oxford"], 0.12)};">Sources</summary>'
        f'<div style="margin-top:6px;background:{PALETTE["surface"]};'
        f'border:1px solid {PALETTE["bordure"]};'
        f'border-radius:8px;padding:6px 10px;color:{PALETTE["oxford"]};max-width:260px;">'
        + texte +
        '</div></details>'
    )
    carte.get_root().html.add_child(Element(badge))


def _times_lookup(times: object) -> dict[str, float]:
    """Convertit un tableau ou un mapping de temps en dictionnaire village -> minutes."""
    if times is None:
        return {}
    if isinstance(times, pd.DataFrame):
        if "village" not in times.columns or "minutes" not in times.columns:
            raise ValueError("Le tableau des temps doit avoir les colonnes village et minutes.")
        return {
            str(row.village): float(row.minutes)
            for row in times.itertuples(index=False)
            if pd.notna(row.minutes)
        }
    return {
        str(village): float(minutes)
        for village, minutes in dict(times).items()  # type: ignore[arg-type]
        if minutes is not None
    }


def overview_map(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    times: object = None,
    *,
    susceptibility: Sequence[object] = (),
    events: pd.DataFrame | None = None,
    corridor: object | None = None,
    show_susceptibility: bool = True,
    show_events: bool = True,
    show_villages: bool = True,
    base_tiles: str = "Neutre",
    height: str = "600px",
) -> folium.Map:
    """Carte d'aperçu du corridor : réseau fin, villages et destinations.

    ``times`` accepte le tableau de ``village_times`` (colonnes village et
    minutes) ou un simple dictionnaire village -> minutes ; l'infobulle des
    villages indique alors le temps vers Tétouan.     ``susceptibility`` et
    ``events`` ajoutent les zones et les points d'inondation, avec leur
    légende ; ``corridor`` trace le contour de l'emprise étudiée.
    ``show_villages=False`` masque les villages suivis (panneau de calques).
    Aucun calcul métier n'est fait ici : la carte ne fait que rendre les
    données reçues.
    """
    carte = folium.Map(
        location=_corridor_center(villages),
        zoom_start=10,
        tiles=None,
        control_scale=True,
        height=height,
        prefer_canvas=True,
        bounds=[[ZONE_BOUNDS[0], ZONE_BOUNDS[1]], [ZONE_BOUNDS[2], ZONE_BOUNDS[3]]],
    )
    base_tile_layers(carte, base_tiles)
    _add_base_network(carte, graph)

    legends: list[tuple[str, list[tuple[str, str]]]] = [
        ("Réseau", [("Réseau routier", PALETTE["route"])]),
    ]
    corridor_legende = _add_corridor_layer(carte, corridor)
    if corridor_legende is not None:
        legends.append(corridor_legende)
    zone_legende = _add_susceptibility_layer(
        carte, susceptibility, show=show_susceptibility
    )
    if zone_legende is not None:
        legends.append(zone_legende)
    events_legende = _add_events_layer(carte, events, show=show_events)
    if events_legende is not None:
        legends.append(events_legende)

    minutes_par_village = _times_lookup(times)
    couche_villages = folium.FeatureGroup(name="Villages", show=show_villages)
    villages_affiches = villages.itertuples(index=False) if show_villages else ()
    for village in villages_affiches:
        nom = str(village.nom)
        minutes = minutes_par_village.get(nom)
        infobulle = f"{nom} · {minutes:g} min vers Tétouan" if minutes is not None else nom
        folium.CircleMarker(
            location=(float(village.lat), float(village.lon)),
            radius=5,
            color=PALETTE["blanc"],
            weight=2,
            fill=True,
            fill_color=VILLAGE_COLOR,
            fill_opacity=0.85,
            tooltip=_tooltip(infobulle),
            popup=folium.Popup(html.escape(infobulle), max_width=260),
        ).add_to(couche_villages)
    couche_villages.add_to(carte)

    couche_destinations = folium.FeatureGroup(name="Destinations", show=True)
    for nom, (lat, lon) in DESTINATIONS.items():
        folium.CircleMarker(
            location=(lat, lon),
            radius=9,
            color=PALETTE["blanc"],
            weight=2,
            fill=True,
            fill_color=PALETTE["oxford"],
            fill_opacity=1.0,
            tooltip=_tooltip(f"Destination : {nom}"),
            popup=folium.Popup(html.escape(f"Destination : {nom}"), max_width=260),
        ).add_to(couche_destinations)
    couche_destinations.add_to(carte)

    legends.append(
        ("Destinations", [("Destination de référence", PALETTE["oxford"])])
    )
    if show_villages:
        legends.append(("Villages", [("Village suivi", VILLAGE_COLOR)]))
    _add_legends(carte, legends)
    _add_sources_badge(carte, graph)
    Fullscreen(position="topright").add_to(carte)
    return carte


def roadwatch_map(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    *,
    closed_edges: Sequence[EdgeKey] = (),
    detour_path: Sequence[int] | None = None,
    statuses: Mapping[str, str] | None = None,
    destination_details: Mapping[str, Mapping[str, str]] | None = None,
    risk_scores: Mapping[EdgeKey, float] | None = None,
    critical_edges: Sequence[tuple[EdgeKey, str]] = (),
    susceptibility: Sequence[object] = (),
    events: pd.DataFrame | None = None,
    reports: pd.DataFrame | None = None,
    show_events: bool = False,
    show_reports: bool = False,
    show_equipment: bool = True,
    show_all_network: bool = False,
    show_network: bool = True,
    show_risk: bool = True,
    show_critical: bool = True,
    show_villages: bool = True,
    show_susceptibility: bool = False,
    show_closures: bool = True,
    base_tiles: str = "Neutre",
    zoom_start: int = 10,
    height: str = "540px",
) -> folium.Map:
    """Carte RoadWatch : réseau Frost, risque, fermetures rouges, détour vert.

    Par défaut, seules les routes principales et secondaires sont dessinées ;
    ``show_all_network=True`` affiche tout le réseau. Les tronçons fermés, le
    détour et les villages restent toujours visibles.
    ``risk_scores`` ajoute en surcouche fine les tronçons de classe « Très
    élevé » (ambre). ``statuses`` donne le pire statut de chaque village : il
    fixe sa couleur.
    ``destination_details`` ajoute, sous ce statut, le détail par destination
    dans l'infobulle (par exemple « Hôpital de Tétouan : Inaccessible »).
    """
    carte = folium.Map(
        location=_corridor_center(villages),
        zoom_start=zoom_start,
        tiles=None,
        control_scale=True,
        height=height,
        prefer_canvas=True,
    )
    base_tile_layers(carte, base_tiles)

    couche_reseau = folium.FeatureGroup(name="Réseau", show=True)
    if show_network:
        _add_base_network(
            carte, graph, couche_reseau, main_only=not show_all_network
        )
        couche_reseau.add_to(carte)

    # Surcouche « risque très élevé » : fine, sous les fermetures et le détour.
    risque_eleve = False
    if risk_scores and show_risk:
        excedent: dict[frozenset[int], float] = {}
        for (u, v, _key), score in risk_scores.items():
            if risk_class(float(score)) != RISK_CLASSES[-1][0]:
                continue
            reference = frozenset((u, v))
            excedent[reference] = max(excedent.get(reference, 0.0), float(score))
        if excedent:
            risque_eleve = True
            # Rendu en un seul GeoJson (au lieu d'un PolyLine par tronçon) :
            # charge utile plus compacte et rendu canvas plus rapide.
            features_risque: list[dict] = []
            vus: set[frozenset[int]] = set()
            for u, v, _key, data in graph.edges(keys=True, data=True):
                reference = frozenset((u, v))
                if reference in vus or reference not in excedent:
                    continue
                vus.add(reference)
                coords = _edge_coords(graph, u, v, data)
                features_risque.append(
                    {
                        "type": "Feature",
                        "geometry": {
                            "type": "LineString",
                            "coordinates": coords,
                        },
                        "properties": {
                            "name": html.escape(_edge_name(data)),
                            "score": f"{excedent[reference]:.0f}",
                        },
                    }
                )
            couche_risque = folium.GeoJson(
                {"type": "FeatureCollection", "features": features_risque},
                name="Tronçons à risque très élevé",
                show=True,
                style_function=lambda _f: {
                    "color": PALETTE["allonge"],
                    "weight": 2.5,
                    "opacity": 0.6,
                },
                tooltip=folium.GeoJsonTooltip(
                    fields=["name", "score"],
                    aliases=["Route", "Risque"],
                    style=_TOOLTIP_STYLE,
                ),
            )
            couche_risque.add_to(carte)

    # Tronçons critiques du classement (avant les fermetures et le détour).
    crit_legende = _add_critical_layer(
        carte, graph, critical_edges, show=show_critical
    ) if show_critical else None

    fermes = {canonical(edge) for edge in closed_edges}
    couche_fermees = folium.FeatureGroup(name="Tronçons fermés", show=show_closures)
    dessines: set[frozenset[int]] = set()
    # Seules les fermetures sont parcourues : pas de balayage des 24 000 tronçons.
    for u, v, key in sorted(fermes):
        reference = frozenset((u, v))
        if reference in dessines:
            continue
        data = graph.get_edge_data(u, v, key)
        if data is None:
            u, v = v, u
            data = graph.get_edge_data(u, v, key)
        if data is None:
            continue
        dessines.add(reference)
        folium.PolyLine(
            locations=[(point[1], point[0]) for point in _edge_coords(graph, u, v, data)],
            color=PALETTE["ferme"],
            weight=6,
            opacity=0.95,
            tooltip=_tooltip(f"{_edge_name(data)} — fermé"),
            popup=folium.Popup(html.escape(f"{_edge_name(data)} — fermé"), max_width=260),
        ).add_to(couche_fermees)

    couche_detour = folium.FeatureGroup(name="Itinéraire alternatif", show=bool(detour_path))
    if detour_path:
        folium.PolyLine(
            locations=[(graph.nodes[node]["y"], graph.nodes[node]["x"]) for node in detour_path],
            color=PALETTE["detour"],
            weight=6,
            opacity=0.95,
            tooltip=_tooltip("Itinéraire alternatif"),
            popup=folium.Popup(html.escape("Itinéraire alternatif"), max_width=260),
        ).add_to(couche_detour)
    couche_detour.add_to(carte)

    couche_villages = folium.FeatureGroup(name="Villages", show=show_villages)
    villages_affiches = villages.itertuples(index=False) if show_villages else ()
    for village in villages_affiches:
        statut = (statuses or {}).get(str(village.nom), STATUS_UNCHANGED)
        libelle = STATUS_LABELS.get(statut, statut)
        if statut in {STATUS_LONGER, STATUS_ISOLATED}:
            couleur = STATUS_COLORS[statut]
        else:
            couleur = VILLAGE_COLOR
        contenu = _village_detail_html(
            str(village.nom),
            libelle,
            (destination_details or {}).get(str(village.nom)),
        )
        folium.CircleMarker(
            location=(float(village.lat), float(village.lon)),
            radius=6,
            color=PALETTE["blanc"],
            weight=2,
            fill=True,
            fill_color=couleur,
            fill_opacity=0.85,
            tooltip=_tooltip_markup(contenu),
            popup=folium.Popup(contenu, max_width=320),
        ).add_to(couche_villages)

    if show_closures:
        couche_fermees.add_to(carte)
    couche_villages.add_to(carte)

    zone_legende = _add_susceptibility_layer(
        carte, susceptibility, show=show_susceptibility
    )

    legends: list[tuple[str, list[tuple[str, str]]]] = []
    if show_network:
        legends.append(
            (
                "Réseau",
                [
                    (
                        "Réseau complet" if show_all_network else "Réseau principal",
                        PALETTE["route"],
                    )
                ],
            )
        )
    if zone_legende is not None:
        legends.append(zone_legende)
    if risque_eleve:
        legends.append(
            ("Exposition", [("Risque très élevé", PALETTE["allonge"])])
        )
    if crit_legende is not None:
        legends.append(crit_legende)
    if fermes and show_closures:
        legends.append(("Tronçons fermés", [("Tronçon fermé", PALETTE["ferme"])]))
    if detour_path:
        legends.append(("Itinéraire alternatif", [("Itinéraire alternatif", PALETTE["detour"])]))
    if not villages.empty and show_villages:
        legendes_villages = [("Village inchangé", VILLAGE_COLOR)]
        legendes_villages += [
            (f"Village {STATUS_LABELS[statut].lower()}", STATUS_COLORS[statut])
            for statut in (STATUS_LONGER, STATUS_ISOLATED)
        ]
        legends.append(("Villages", legendes_villages))
    if show_events:
        legende_evenements = _add_events_layer(carte, events)
        if legende_evenements is not None:
            legends.append(legende_evenements)
    if show_reports:
        legende_signalements = _add_reports_layer(carte, reports)
        if legende_signalements is not None:
            legends.append(legende_signalements)
    if show_equipment:
        legende_equipements = _add_equipment_layer(carte)
        if legende_equipements is not None:
            legends.append(legende_equipements)
    _add_legends(carte, legends, ouvert=True)
    _add_sources_badge(carte, graph)
    Fullscreen(position="topright").add_to(carte)
    LocateControl(auto_start=False, position="topright").add_to(carte)
    folium.LayerControl(collapsed=True, position="topright").add_to(carte)
    return carte



def flood_map(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    *,
    susceptibility: Sequence[object],
    risk_scores: Mapping[EdgeKey, float] | None = None,
    events: pd.DataFrame | None = None,
    risk_classes: Sequence[str] | None = None,
    road_types: Sequence[str] | None = None,
    corridor: object | None = None,
    show_susceptibility: bool = True,
    show_risk: bool = True,
    sensitive_roads: pd.DataFrame | None = None,
    show_sensitive: bool = True,
    show_villages: bool = True,
    show_events: bool = True,
    show_network: bool = True,
    critical_edges: Sequence[tuple[EdgeKey, str]] = (),
    show_critical: bool = True,
    reports: pd.DataFrame | None = None,
    show_reports: bool = True,
    show_equipment: bool = True,
    focus: tuple[float, float, str] | None = None,
    base_tiles: str = "Neutre",
    zoom_start: int = 10,
    height: str = "600px",
) -> folium.Map:
    """Carte FloodMap : susceptibilité, RoadRisk Score, villages et événements.

    Chaque couche est un ``FeatureGroup`` activable via le contrôle de couches
    Folium. Les paramètres ``show_*`` fixent l'état initial. ``risk_classes``
    (noms de ``RISK_CLASSES``) et ``road_types`` (tags OSM) restreignent les
    tronçons dessinés dans la couche RoadRisk ; ``None`` affiche tout.
    ``sensitive_roads`` ajoute la couche « Routes sensibles » du Pack 3,
    colorée par motif ; elle reste activable dans le contrôle de couches.
    ``focus`` (latitude, longitude, libellé) centre la carte sur une zone et y
    place un repère.
    """
    carte = folium.Map(
        location=list(focus[:2]) if focus else _corridor_center(villages),
        zoom_start=13 if focus else zoom_start,
        tiles=None,
        control_scale=True,
        height=height,
        prefer_canvas=True,
    )
    base_tile_layers(carte, base_tiles)

    if focus:
        folium.CircleMarker(
            location=list(focus[:2]),
            radius=9,
            color=PALETTE["blanc"],
            weight=3,
            fill=True,
            fill_color=PALETTE["oxford"],
            fill_opacity=0.9,
            tooltip=_tooltip(f"Zone recherchée : {focus[2]}"),
        ).add_to(carte)

    if show_network:
        _add_base_network(carte, graph)

    legends: list[tuple[str, list[tuple[str, str]]]] = []
    if show_network:
        legends.append(("Réseau routier", [("Réseau routier", PALETTE["route"])]))

    corridor_legende = _add_corridor_layer(carte, corridor)
    if corridor_legende is not None:
        legends.append(corridor_legende)

    # Susceptibilité
    zone_legende = _add_susceptibility_layer(
        carte, susceptibility, show=show_susceptibility
    )
    if zone_legende is not None:
        legends.append(zone_legende)

    # RoadRisk Score
    couche_risque = folium.FeatureGroup(name="RoadRisk Score", show=show_risk)
    if risk_scores:
        classes_autorisees = set(risk_classes) if risk_classes is not None else None
        types_autorises = (
            {str(tag).lower() for tag in road_types} if road_types is not None else None
        )
        par_segment: dict[frozenset[int], float] = {}
        for (u, v, _key), score in risk_scores.items():
            reference = frozenset((u, v))
            par_segment[reference] = max(par_segment.get(reference, 0.0), float(score))
        par_classe: dict[str, list[dict]] = {name: [] for name, _low, _high in RISK_CLASSES}
        dessines: set[frozenset[int]] = set()
        for u, v, _key, data in graph.edges(keys=True, data=True):
            reference = frozenset((u, v))
            if reference in dessines or reference not in par_segment:
                continue
            dessines.add(reference)
            score = par_segment[reference]
            if score <= 0:
                continue
            classe = risk_class(score)
            if classes_autorisees is not None and classe not in classes_autorisees:
                continue
            if types_autorises is not None and _highway_tag(data) not in types_autorises:
                continue
            par_classe.setdefault(classe, []).append(
                {
                    "type": "Feature",
                    "geometry": {"type": "LineString", "coordinates": _edge_coords(graph, u, v, data)},
                    "properties": {
                        "name": html.escape(_edge_name(data)),
                        "type": html.escape(_highway_label(data)),
                        "score": score,
                        "classe": classe,
                        "vitesse": _edge_speed_label(data),
                    },
                }
            )
        for classe, _low, _high in RISK_CLASSES:
            features = par_classe.get(classe, [])
            if not features:
                continue
            couleur = RISK_COLORS[classe]
            folium.GeoJson(
                {"type": "FeatureCollection", "features": features},
                name=f"RoadRisk — {classe}",
                style_function=lambda _f, c=couleur: {"color": c, "weight": 4, "opacity": 0.9},
                tooltip=folium.GeoJsonTooltip(
                    fields=["name", "type", "score", "classe", "vitesse"],
                    aliases=["Route", "Type", "Score", "Classe", "Vitesse estimée"],
                    style=_TOOLTIP_STYLE,
                ),
                popup=folium.GeoJsonPopup(
                    fields=["name", "type", "score", "classe", "vitesse"],
                    aliases=["Route", "Type", "Score", "Classe", "Vitesse estimée"],
                ),
            ).add_to(couche_risque)
        legendes_risque = [
            (name, RISK_COLORS[name])
            for name, _low, _high in RISK_CLASSES
            if par_classe.get(name)
        ]
        if legendes_risque:
            legends.append(("RoadRisk Score", legendes_risque))
    couche_risque.add_to(carte)

    # Routes sensibles du Pack 3 (une ligne par tronçon physique).
    sensitive_legende = _add_sensitive_roads_layer(
        carte, graph, sensitive_roads, show=show_sensitive
    )
    if sensitive_legende is not None:
        legends.append(sensitive_legende)

    # Tronçons critiques du classement
    if show_critical:
        crit_legende = _add_critical_layer(carte, graph, critical_edges)
        if crit_legende is not None:
            legends.append(crit_legende)

    # Villages
    couche_villages = folium.FeatureGroup(name="Villages", show=show_villages)
    for village in villages.itertuples(index=False):
        nom = html.escape(str(village.nom))
        niveau = html.escape(
            niveau_susceptibilite(float(village.lat), float(village.lon), str(village.nom))
        )
        detail_niveau = (
            f"{HORS_CORRIDOR} — niveau de risque non évalué"
            if niveau == HORS_CORRIDOR
            else f"Susceptibilité : {niveau}"
        )
        folium.CircleMarker(
            location=(float(village.lat), float(village.lon)),
            radius=5,
            color=PALETTE["blanc"],
            weight=2,
            fill=True,
            fill_color=VILLAGE_COLOR,
            fill_opacity=0.85,
            tooltip=_tooltip_markup(f"<strong>{nom}</strong><br>{detail_niveau}"),
            popup=folium.Popup(f"<strong>{nom}</strong><br>{detail_niveau}", max_width=260),
        ).add_to(couche_villages)
    couche_villages.add_to(carte)
    if not villages.empty:
        legends.append(("Villages", [("Village suivi", VILLAGE_COLOR)]))

    # Points d'inondation : presse (CSV) et signalements citoyens validés.
    events_legende = _add_events_layer(carte, events, show=show_events)
    if events_legende is not None:
        legends.append(events_legende)

    # Signalements citoyens validés, couche séparée des points de presse.
    if show_reports:
        reports_legende = _add_reports_layer(carte, reports)
        if reports_legende is not None:
            legends.append(reports_legende)

    if show_equipment:
        equip_legende = _add_equipment_layer(carte)
        if equip_legende is not None:
            legends.append(equip_legende)

    _add_legends(carte, legends)
    _add_sources_badge(carte, graph)
    Fullscreen(position="topright").add_to(carte)
    LocateControl(auto_start=False, position="topright").add_to(carte)
    folium.LayerControl(collapsed=True, position="topright").add_to(carte)
    return carte
