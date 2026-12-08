"""Fiche de zone — profil d'un village à partir des fonctions de ``src``.

Le module ne calcule aucun modèle : il agrège des résultats existants (scores
RoadRisk, événements documentés, ``travel_time``) pour un village donné et les
présente. Il est partagé par FloodMap et la page « Fiche de zone ».
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd
import streamlit as st

from ..gis.loader import corridor_contains, village_hors_corridor
from ..roads.graph import DESTINATIONS, edge_label, nearest_edge, snap_destinations
from ..roads.risk import risk_class, sensitive_roads_near_village
from ..roads.speeds import haversine_km
from ..routing import travel_time
from ..demo.flood import susceptibility_level_at
from .events import detail_evenement_html, lien_source_html, trier_evenements
from .style import metric_row, panel, status_badge

#: Rayon de recherche des tronçons et des événements autour du village (km).
RAYON_TRONCONS_KM: float = 4.0
RAYON_EVENEMENTS_KM: float = 15.0

#: Libellé affiché pour un village situé hors de l'emprise du corridor.
HORS_CORRIDOR: str = "Hors corridor"
#: Libellé affiché quand la couche de susceptibilité n'est pas disponible.
SUSCEPTIBILITE_INCONNUE: str = "—"


def niveau_susceptibilite(lat: float, lon: float, nom: str | None = None) -> str:
    """Niveau de susceptibilité d'un point, ou « Hors corridor » hors emprise.

    Aucune valeur n'est inventée : sans couche d'emprise ou sans polygones, la
    fonction renvoie « — » ; hors corridor, elle renvoie « Hors corridor ».
    Les villages confirmés hors corridor le restent même sans couche d'emprise.
    """
    if nom is not None and village_hors_corridor(nom):
        return HORS_CORRIDOR
    dedans = corridor_contains(lat, lon)
    if dedans is None:
        return SUSCEPTIBILITE_INCONNUE
    if not dedans:
        return HORS_CORRIDOR
    return susceptibility_level_at(lat, lon) or SUSCEPTIBILITE_INCONNUE


def niveaux_villages(
    villages: pd.DataFrame,
    *,
    graph: object | None = None,
    sensitive_roads: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Tableau village → niveau de susceptibilité (ou « Hors corridor »).

    Quand la table du Pack 3 est fournie avec le graphe, une colonne
    « Tronçons sensibles » donne le nombre de routes sensibles physiques dans
    le rayon de la fiche. Sans fichier, la colonne n'existe pas.
    """
    lignes = []
    for row in villages.itertuples(index=False):
        ligne = {
            "Village": str(row.nom),
            "Latitude": round(float(row.lat), 4),
            "Longitude": round(float(row.lon), 4),
            "Susceptibilité": niveau_susceptibilite(
                float(row.lat), float(row.lon), str(row.nom)
            ),
        }
        if graph is not None and sensitive_roads is not None:
            ligne["Tronçons sensibles"] = sensitive_roads_near_village(
                graph,
                sensitive_roads,
                float(row.lat),
                float(row.lon),
                RAYON_TRONCONS_KM,
            )
        lignes.append(ligne)
    colonnes = ["Village", "Latitude", "Longitude", "Susceptibilité"]
    if graph is not None and sensitive_roads is not None:
        colonnes.append("Tronçons sensibles")
    return pd.DataFrame(lignes, columns=colonnes)


def _note_susceptibilite(niveau: str) -> str | None:
    """Précision affichée sous le niveau de susceptibilité d'une fiche."""
    if niveau == HORS_CORRIDOR:
        return "hors de l'emprise du corridor"
    if niveau == SUSCEPTIBILITE_INCONNUE:
        return "couche indisponible"
    return "niveau au point"

#: Destinations affichées dans la fiche (nom, libellé court).
DESTINATIONS_FICHE: tuple[tuple[str, str], ...] = (
    ("Tétouan", "Tétouan"),
    ("Port de Tanger Med", "Port de Tanger Med"),
)

_NIVEAUX_BADGE: dict[str, str] = {
    "Faible": "ok",
    "Moyen": "info",
    "Élevé": "attention",
    "Très élevé": "critique",
}


@dataclass
class ZoneProfile:
    """Instantané d'une zone : risque, tronçons, événements et temps de trajet."""

    nom: str
    lat: float
    lon: float
    risk_score: float | None = None
    risk_level: str = "—"
    susceptibilite: str = SUSCEPTIBILITE_INCONNUE
    troncons: list[tuple[str, float, str, float]] = field(default_factory=list)
    troncons_sensibles: int | None = None
    evenements: pd.DataFrame | None = None
    temps: dict[str, float | None] = field(default_factory=dict)


def construire_profil_zone(
    graph: object,
    villages: pd.DataFrame,
    events: pd.DataFrame,
    risk_scores: dict,
    nom: str,
    sensitive_roads: pd.DataFrame | None = None,
) -> ZoneProfile | None:
    """Agrège le profil d'un village, ou ``None`` s'il est inconnu."""
    ligne = villages.loc[villages["nom"].astype(str) == str(nom)]
    if ligne.empty:
        return None
    lat = float(ligne.iloc[0]["lat"])
    lon = float(ligne.iloc[0]["lon"])
    profile = ZoneProfile(
        nom=str(nom),
        lat=lat,
        lon=lon,
        susceptibilite=niveau_susceptibilite(lat, lon, str(nom)),
    )
    if sensitive_roads is not None and not sensitive_roads.empty:
        profile.troncons_sensibles = sensitive_roads_near_village(
            graph, sensitive_roads, lat, lon, RAYON_TRONCONS_KM
        )

    # Tronçons proches : extrémités du graphe, distance au village.
    proches: list[tuple[str, float, str, float]] = []
    for (u, v, key), score in risk_scores.items():
        if u not in graph.nodes or v not in graph.nodes:
            continue
        debut, fin = graph.nodes[u], graph.nodes[v]
        milieu_lat = (float(debut["y"]) + float(fin["y"])) / 2.0
        milieu_lon = (float(debut["x"]) + float(fin["x"])) / 2.0
        distance = haversine_km(lat, lon, milieu_lat, milieu_lon)
        if distance > RAYON_TRONCONS_KM:
            continue
        proches.append(
            (
                edge_label(graph, (u, v, key)),
                float(score),
                risk_class(float(score)),
                distance,
            )
        )
    proches.sort(key=lambda item: item[1], reverse=True)
    profile.troncons = proches[:6]
    if proches:
        profile.risk_score = proches[0][1]
        profile.risk_level = proches[0][2]

    # Événements documentés proches (tous types, y compris de démonstration).
    if events is not None and not events.empty:
        distances = [
            haversine_km(lat, lon, float(item.lat), float(item.lon))
            for item in events.itertuples(index=False)
        ]
        proches_evenements = events.assign(distance_km=distances)
        profile.evenements = trier_evenements(
            proches_evenements.loc[
                proches_evenements["distance_km"] <= RAYON_EVENEMENTS_KM
            ]
        ).head(6)
    else:
        profile.evenements = events

    # Temps de trajet vers les destinations de référence.
    troncon = nearest_edge(graph, lat, lon)
    if troncon is not None:
        origine = troncon[0]
        destinations = snap_destinations(graph)
        for destination, libelle in DESTINATIONS_FICHE:
            if destination not in DESTINATIONS or destination not in destinations:
                continue
            minutes, _chemin = travel_time(
                graph, origine, destinations[destination]
            )
            profile.temps[libelle] = minutes
    return profile


def _libelle_temps(minutes: float | None) -> str:
    return "—" if minutes is None else f"{minutes:.0f} min"


def render_zone_fiche(profile: ZoneProfile, compact: bool = False) -> None:
    """Affiche la fiche de zone (version complète ou compacte dans FloodMap)."""
    entete, badge = st.columns([3, 1])
    entete.markdown(f"**{profile.nom}** — {profile.lat:.4f}, {profile.lon:.4f}")
    with badge:
        status_badge(
            f"Risque {profile.risk_level.lower()}"
            if profile.risk_level != "—"
            else "Risque non calculé",
            _NIVEAUX_BADGE.get(profile.risk_level, "info"),
        )

    temps_teouan = profile.temps.get("Tétouan")
    temps_port = profile.temps.get("Port de Tanger Med")
    metriques = [
            (
                "Risque routier maximal",
                f"{profile.risk_score:.0f}/100" if profile.risk_score is not None else "—",
                f"classé {profile.risk_level}" if profile.risk_score is not None else None,
            ),
            (
                "Tronçons à proximité",
                len(profile.troncons),
                f"dans un rayon de {RAYON_TRONCONS_KM:.0f} km",
            ),
            (
                "Événements proches",
                len(profile.evenements) if profile.evenements is not None else 0,
                f"dans un rayon de {RAYON_EVENEMENTS_KM:.0f} km",
            ),
            ("Temps vers Tétouan", _libelle_temps(temps_teouan), "estimé"),
            ("Temps vers le port", _libelle_temps(temps_port), "estimé"),
            (
                "Susceptibilité",
                profile.susceptibilite,
                _note_susceptibilite(profile.susceptibilite),
            ),
        ]
    if profile.troncons_sensibles is not None:
        metriques.append(
            (
                "Tronçons sensibles",
                profile.troncons_sensibles,
                f"dans un rayon de {RAYON_TRONCONS_KM:.0f} km",
            )
        )
    metric_row(metriques)

    col_evenements, col_troncons = st.columns(2)
    with col_evenements:
        with panel("Événements documentés proches"):
            if profile.evenements is None or profile.evenements.empty:
                st.caption("Aucun événement documenté dans ce rayon.")
            else:
                nombre = 4 if compact else 6
                for evenement in profile.evenements.head(nombre).itertuples(index=False):
                    st.markdown(
                        f"**{evenement.lieu}** — {evenement.date}  \n"
                        f"{detail_evenement_html(evenement)} · "
                        f"{evenement.distance_km:.1f} km",
                        unsafe_allow_html=True,
                    )
                    st.markdown(
                        '<div class="mg-event-source">Source : '
                        f"{lien_source_html(evenement.source, getattr(evenement, 'source_url', ''))}</div>",
                        unsafe_allow_html=True,
                    )
    with col_troncons:
        with panel("Tronçons concernés"):
            if not profile.troncons:
                st.caption("Aucun tronçon dans ce rayon.")
            else:
                nombre = 4 if compact else 6
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Tronçon": libelle,
                                "Score": round(score),
                                "Classe": classe,
                                "Distance": f"{distance:.1f} km",
                            }
                            for libelle, score, classe, distance in profile.troncons[:nombre]
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                )
    st.caption(
        "Temps de trajet estimés à partir de vitesses par type de route. "
        "Scores RoadRisk et événements issus des couches existantes."
    )
