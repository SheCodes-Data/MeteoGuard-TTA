"""Situation — page d'accueil centrée sur la carte du corridor TTA.

La page ne calcule aucun indicateur métier : ``src/roads`` fournit les
statistiques et le classement, ``src/gis`` les couches, ``src/ui/map.py`` la
carte et ``src/ui/situation.py`` l'état des données et le bandeau d'urgence.
Aucune donnée flux en direct n'est affichée : tout vient des fichiers du projet.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.gis import (
    get_road_risk_layer,
    get_susceptibility_layer,
    load_corridor,
    load_road_risk_table,
    sensitive_segment_count,
)
from src.roads.graph import load_villages
from src.roads.ranking import RANKING_COLUMNS, rank_critical_edges
from src.roads.stats import network_summary, village_times
from src.routing import build_graph
from src.gis import METHODS, layer_is_provisional, merged_flood_events
from src.ui.map import BASE_TILE_NAMES, overview_map
from src.ui.map3d import afficher_carte_3d, charger_donnees_3d, construire_html_3d
from src.ui.situation import (
    afficher_etat_donnees,
    bandeau_urgences,
    etat_donnees,
    formater_date,
    nombre_ponts,
    part_risque_eleve,
)
from src.database.reports import (
    MESSAGE_ERREUR_LECTURE,
    list_reports,
    signalements_lecture_en_erreur,
)
from src.ui.style import metric_card, page_header, panel, section, show_map, system_status

#: Hauteur de repli de la carte (px) ; le CSS la porte à 74 % de l'écran.
HAUTEUR_CARTE = 560


@st.cache_data(show_spinner=False)
def _html_carte_3d(signature: str) -> str:
    """Page MapLibre 3D (GeoJSON WGS84 du projet), mémorisée par signature."""
    return construire_html_3d(
        charger_donnees_3d(villages=load_villages(), evenements=merged_flood_events())
    )

graph = build_graph(warn=False)
villages = load_villages()
methode = METHODS[0] if METHODS else "SIG multicritère"


def _signature(graph, villages: pd.DataFrame) -> str:
    """Clé de cache : signature du graphe, des villages et de la méthode."""
    noms = tuple(str(nom) for nom in villages["nom"]) if "nom" in villages.columns else ()
    return "|".join(
        (
            str(graph.graph.get("source", "")),
            str(graph.number_of_nodes()),
            str(graph.number_of_edges()),
            f"{graph.size(weight='length'):.0f}",
            str(len(noms)),
            "~".join(noms),
        )
    )


@st.cache_data(show_spinner=False)
def _donnees(signature: str, methode_cache: str) -> dict:
    """Couches et résultats de la page, mémorisés par signature."""
    graph = build_graph(warn=False)
    villages = load_villages()
    graphe_vide = graph.number_of_nodes() == 0
    if graphe_vide:
        classement = pd.DataFrame(columns=list(RANKING_COLUMNS))
    else:
        with st.spinner("Calcul du classement des tronçons critiques…"):
            classement = rank_critical_edges(graph, villages)
    return {
        "reseau": network_summary(graph),
        "temps": (
            pd.DataFrame(columns=["village", "minutes"])
            if graphe_vide
            else village_times(graph, villages)
        ),
        "classement": classement,
        "risque": {} if graphe_vide else get_road_risk_layer(graph, methode_cache),
        "zones": get_susceptibility_layer(methode_cache),
        "evenements": merged_flood_events(),
        "routes_sensibles": load_road_risk_table(),
    }


donnees = _donnees(_signature(graph, villages), methode)
etat = etat_donnees(graph, methode)
libelle_etat, niveau_etat = system_status(graph)

page_header(
    "Situation",
    "MeteoGuard TTA — l'état du corridor Tanger Med → Tétouan, sur une seule carte.",
    compact=True,
    statut=(libelle_etat, niveau_etat),
    aide=f"{graph.number_of_nodes()} nœuds · {graph.number_of_edges()} arêtes",
)

# --- Page d'accueil animée -------------------------------------------------

# --- État des données et consignes de sécurité -----------------------------
afficher_etat_donnees(etat)
bandeau_urgences()
st.caption(
    "Modèle Random Forest V2 (voir page Susceptibilité ML) : résultats "
    "exploratoires, labels Sentinel-1, pas de prévision."
)

# --- Quatre chiffres clés ---------------------------------------------------
reseau = donnees["reseau"]
part, troncons_hauts, troncons_total = part_risque_eleve(
    donnees["risque"], reseau["troncons"]
)
ponts = nombre_ponts(donnees["classement"])
provisoire = layer_is_provisional(methode)
badge_etat = {"Démonstration": "DÉMO", "Provisoire": "PROVISOIRE"}.get(etat.libelle)

zones_hauts = sum(
    1 for z in donnees["zones"]
    if str(getattr(z, "niveau", "")).casefold() in ("élevé", "très élevé")
)
sensibles_total = (
    sensitive_segment_count(donnees["routes_sensibles"])
    if donnees["routes_sensibles"] is not None
    else None
)

colonnes = st.columns(5 if sensibles_total is not None else 4, gap="small")
with colonnes[0]:
    metric_card(
        "Zones à risque élevé",
        zones_hauts,
        "susceptibilité élevée ou très élevée",
        niveau="eleve",
    )
with colonnes[1]:
    metric_card(
        "Événements documentés",
        len(donnees["evenements"]),
        "points d'inondation référencés",
    )
with colonnes[2]:
    metric_card(
        "Villages surveillés",
        len(villages),
        "rattachés au réseau du corridor",
    )
with colonnes[3]:
    metric_card(
        "Signalements validés",
        len(list_reports("validé")),
        "citoyens validés par l'administration",
        niveau="ok",
    )
if sensibles_total is not None:
    with colonnes[4]:
        metric_card(
            "Tronçons sensibles",
            sensibles_total,
            "routes sensibles physiques (Pack 3)",
            niveau="eleve",
        )

if signalements_lecture_en_erreur():
    st.warning(MESSAGE_ERREUR_LECTURE)

# --- La carte, au centre de la page ----------------------------------------
section(
    "Le corridor en un regard",
    "Réseau routier, villages suivis et couche de susceptibilité par défaut.",
)

col_carte, col_panneau = st.columns([3.2, 1.1], gap="medium")

with col_panneau:
    with panel("Calques et fond"):
        montrer_susceptibilite = st.checkbox(
            "Susceptibilité", value=True, key="situation_susceptibilite"
        )
        montrer_evenements = st.checkbox(
            "Points d'inondation", value=True, key="situation_evenements"
        )
        montrer_villages = st.checkbox(
            "Villages suivis", value=True, key="situation_villages"
        )
        montrer_temps = st.checkbox(
            "Temps vers Tétouan",
            value=True,
            key="situation_temps",
            help="Temps estimés à partir des vitesses par type de route.",
        )
        fond = st.selectbox(
            "Fond de carte", list(BASE_TILE_NAMES), key="situation_fond"
        )
        vue_3d = st.toggle(
            "Vue 3D (bâtiments en relief)",
            value=False,
            key="situation_vue_3d",
            help="Carte inclinée avec bâtiments en relief (MapLibre + OpenFreeMap, "
            "sans clé API). Le bouton 2D / 3D de la carte règle l'inclinaison. "
            "Nécessite une connexion Internet.",
        )
    st.caption(
        f"{len(donnees['zones'])} zone(s) de susceptibilité · "
        f"{troncons_total} tronçons physiques · "
        f"{len(donnees['evenements'])} point(s) d'inondation référencé(s)."
    )
    if provisoire:
        st.caption("Couche de susceptibilité provisoire.")
    with panel("Zones les plus exposées"):
        zones_triees = sorted(
            donnees["zones"],
            key=lambda z: 0 if str(getattr(z, "niveau", "")) in ("Très élevé", "Élevé") else 1,
        )
        affiche = False
        for z in zones_triees:
            if str(getattr(z, "niveau", "")) in ("Très élevé", "Élevé"):
                st.markdown(f"- **{z.nom}** — {z.niveau}")
                affiche = True
        if not affiche:
            st.caption("Aucune zone à risque élevé.")
    with panel("Derniers événements"):
        evenements = donnees["evenements"]
        if not evenements.empty:
            for _, ligne in evenements.head(5).iterrows():
                st.markdown(
                    f"- {str(ligne.get('date', ''))[:10]} — {ligne.get('lieu', '')}"
                )
        else:
            st.caption("Aucun événement documenté.")

mode_leger = bool(st.session_state.get("mode_leger", False))
if mode_leger:
    montrer_susceptibilite = False
    montrer_evenements = False

with col_carte:
    if vue_3d:
        afficher_carte_3d(_html_carte_3d(_signature(graph, villages)), HAUTEUR_CARTE)
        st.caption(
            "Vue 3D : fond OpenFreeMap, données © contributeurs OpenStreetMap. "
            "Routes sensibles (Pack 3) : rouge = crue Sentinel-1 historique, "
            "orange = croisement d'oued. Couches de la Géoinformation en WGS84."
        )
    else:
        carte = overview_map(
            graph,
            villages,
            donnees["temps"] if (montrer_temps and not mode_leger) else None,
            susceptibility=donnees["zones"],
            events=donnees["evenements"],
            corridor=load_corridor(),
            show_susceptibility=montrer_susceptibilite,
            show_events=montrer_evenements,
            show_villages=montrer_villages,
            base_tiles=str(fond),
            height=f"{HAUTEUR_CARTE}px",
        )
        show_map(carte, HAUTEUR_CARTE, key="carte_situation", returned_objects=[])
        st.caption(
            "Sources : OpenStreetMap pour le réseau, couches de susceptibilité et "
            "événements du projet. Fonds de carte crédités dans le sélecteur de "
            "couches, en haut à droite de la carte."
        )

# --- Lecture de la carte ----------------------------------------------------
with st.expander("En savoir plus"):
    st.markdown(
        "Les lignes bleu-gris dessinent le réseau routier du corridor, et les zones "
        "colorées indiquent la susceptibilité à l'inondation de la couche disponible : "
        "plus le bleu est sombre, plus le niveau est élevé. Les villages suivis sont "
        "marqués en bleu foncé, les destinations de référence (Tétouan, port de Tanger "
        "Med, hôpital) en noir, et les points rouges ou ambrés sont des événements "
        "d'inondation déjà documentés. La carte ne dit ni quand ni avec quelle "
        "intensité une inondation surviendra : aucun flux en direct n'y est branché, "
        "et elle ne remplace ni une consigne de sécurité ni une observation de terrain."
    )
    st.markdown(
        "- **Réseau routier** : OpenStreetMap (ODbL).\n"
        "- **Susceptibilité** : couche de la Géoinformation (SIG). La sortie réelle "
        "du modèle Machine learning est le raster de scores (data/ml/).\n"
        "- **Points d'inondation** : presse géolocalisée et signalements validés.\n"
        "- **Temps de trajet** : estimés à partir de vitesses par type de route.\n"
        "Un indice est un calcul, pas une consigne officielle."
    )
