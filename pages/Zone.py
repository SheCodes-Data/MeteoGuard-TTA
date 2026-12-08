"""Fiche de zone — profil détaillé d'un village ou d'une commune.

La page réutilise les fonctions existantes : scores RoadRisk (``src.gis``),
événements documentés (module de rapports) et ``travel_time`` (``src.routing``).
"""

from __future__ import annotations

import streamlit as st

from src.roads.graph import load_villages
from src.routing import build_graph
from src.gis import get_road_risk_layer, load_road_risk_table
from src.gis.loader import HORS_CORRIDOR_VILLAGES
from src.gis import METHODS, merged_flood_events
from src.ui.style import (
    link_card,
    page_header,
    panel,
    section,
    system_status,
)
from src.ui.zone import construire_profil_zone, niveaux_villages, render_zone_fiche
from src.ui.situation import etat_donnees, afficher_etat_donnees

graph = build_graph(warn=False)
villages = load_villages()
evenements = merged_flood_events()
methode = METHODS[0] if METHODS else "SIG multicritère"

libelle_etat, niveau_etat = system_status(graph)

page_header(
    "Fiche de zone",
    "Risque routier à proximité, événements documentés, tronçons concernés et "
    "temps de trajet vers Tétouan et le port.",
    compact=True,
    statut=(libelle_etat, niveau_etat),
)

afficher_etat_donnees(etat_donnees(graph, methode))


@st.cache_data(show_spinner=False)
def _scores_risque(methode_cache: str, signature: tuple) -> dict:
    """Scores RoadRisk mémorisés par méthode et par graphe."""
    graph_cache = build_graph(warn=False)
    return get_road_risk_layer(graph_cache, methode_cache)


signature = (
    graph.number_of_nodes(),
    graph.number_of_edges(),
    graph.graph.get("source"),
)
with st.spinner("Calcul des scores RoadRisk…"):
    scores = _scores_risque(methode, signature)
risque_routier = load_road_risk_table()

section(
    "Choisir une zone",
    "Liste issue de villages.csv ; les informations sont calculées à la demande.",
)
with panel("Commune ou village"):
    noms = [str(nom) for nom in villages["nom"]]
    zone_choisie = st.selectbox(
        "Commune ou village",
        noms,
        index=0 if noms else None,
        key="zone_page_choix",
    )

profil = (
    construire_profil_zone(
        graph,
        villages,
        evenements,
        scores,
        zone_choisie,
        sensitive_roads=risque_routier,
    )
    if zone_choisie
    else None
)

if profil is None:
    st.caption("Aucune zone disponible.")
else:
    with st.container(border=True):
        render_zone_fiche(profil)

with st.expander("Sources et méthode"):
    st.markdown(
        "- **Risque routier** : scores RoadRisk calculés sur la couche de "
        "susceptibilité (Géoinformation).\n"
        "- **Événements** : points documentés par la presse et signalements "
        "citoyens validés.\n"
        "- **Temps de trajet** : estimés à partir de vitesses par type de route.\n"
        "- **Limites** : rayons de recherche fixes, niveaux relatifs.\n"
        "Un indice est un calcul, pas une consigne officielle."
    )

section(
    "Susceptibilité des villages",
    "Niveau lu dans les polygones pour chaque village suivi.",
)
with panel("Villages et niveau de susceptibilité"):
    st.caption(
        "Les villages hors de l'emprise du corridor — dont la liste confirmée par "
        "la Géoinformation : " + ", ".join(HORS_CORRIDOR_VILLAGES) + " — sont "
        "indiqués « Hors corridor » : aucun niveau ne leur est attribué. Le tiret "
        "signale une couche indisponible, jamais une valeur estimée."
    )
    tableau_niveaux = niveaux_villages(
        villages, graph=graph, sensitive_roads=risque_routier
    )
    st.dataframe(tableau_niveaux, hide_index=True, width="stretch")
    st.download_button(
        "Exporter les niveaux (CSV)",
        data=tableau_niveaux.to_csv(index=False).encode("utf-8-sig"),
        file_name="susceptibilite_villages.csv",
        mime="text/csv",
        width="stretch",
        key="export_niveaux_villages",
    )

col_floodmap, col_roadwatch = st.columns(2)
with col_floodmap:
    link_card(
        "FloodMap",
        "Voir la zone sur la carte des risques",
        "pages/FloodMap.py",
        "map",
        key="zone_lien_floodmap",
    )
with col_roadwatch:
    link_card(
        "RoadWatch",
        "Simuler la fermeture d'un tronçon proche",
        "pages/RoadWatch.py",
        "route",
        key="zone_lien_roadwatch",
    )
