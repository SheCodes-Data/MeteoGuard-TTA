"""FloodMap — carte des risques d'inondation et de l'exposition du réseau."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st
from PIL import Image
import folium

from src.gis import (
    METHODS,
    RISK_CLASSES,
    SUSCEPTIBILITY_LEVELS,
    get_critical_roads_ranking,
    get_road_risk_layer,
    get_susceptibility_layer,
    high_level_count,
    high_risk_count,
    is_available,
    is_demo,
    layer_is_provisional,
    load_corridor,
    load_road_risk_table,
    load_villages,
    merged_flood_events,
    risk_counts,
    sensitive_motif_counts,
    sensitive_segment_count,
    susceptibility_report,
    unassessed_segment_count,
    zone_counts,
)
from src.routing import build_graph
from src.ui.events import (
    TOUTES_ANNEES,
    annees_evenements,
    filtrer_evenements,
    filtrer_par_precision,
    tableau_evenements_html,
)
from src.ui.colors import (
    CITIZEN_EVENT_COLOR,
    PALETTE,
    PRESS_EVENT_COLOR,
    RISK_COLORS,
    SENSITIVE_ROAD_COLORS,
    SUSCEPTIBILITY_COLORS,
)
from src.ui.layers import credits_fonds, panneau_calques, signalements_valides
from src.ui.map import flood_map
from src.ui.raster_layer import (
    carte_classification_ml,
    carte_score_ml,
    score_ml_au_point,
)
from src.ui.plotly_theme import TEMPLATE_NAME
from src.ui.style import (
    callout,
    link_card,
    map_page_layout,
    metric_row,
    page_header,
    panel,
    result_card,
    section,
    show_map,
    system_status,
)
from src.ui.summary import flood_summary
from src.database.reports import (
    MESSAGE_ERREUR_LECTURE,
    signalements_lecture_en_erreur,
)
from src.ui.situation import etat_donnees, afficher_etat_donnees
from src.ui.zone import (
    construire_profil_zone,
    niveau_susceptibilite,
    render_zone_fiche,
)

#: Hauteur de la carte FloodMap (px).
HAUTEUR_CARTE = 720
#: Hauteur du graphique de répartition (px).
HAUTEUR_GRAPHIQUE = 320

#: Types de route proposés au filtre RoadRisk : libellé -> tags OSM.
TYPES_ROUTE: dict[str, frozenset[str]] = {
    "Autoroute": frozenset({"motorway", "motorway_link"}),
    "Voie rapide": frozenset({"trunk", "trunk_link"}),
    "Nationale": frozenset({"primary", "primary_link"}),
    "Route secondaire": frozenset({"secondary", "secondary_link"}),
    "Route tertiaire": frozenset({"tertiary", "tertiary_link"}),
    "Desserte locale": frozenset({"residential", "living_street", "service"}),
    "Route non classée": frozenset({"unclassified"}),
    "Piste": frozenset({"track"}),
}

graph = build_graph(warn=False)
villages = load_villages()
evenements = merged_flood_events()
risque_routier = load_road_risk_table()
sensibles_disponibles = bool(
    risque_routier is not None and not risque_routier.empty
)
methode_defaut = METHODS[0] if METHODS else None

libelle_etat, niveau_etat = system_status(graph)

page_header(
    "FloodMap — carte des risques",
    "Où sont les zones les plus exposées, et quels tronçons traversent ces zones ?",
    compact=True,
    statut=(libelle_etat, niveau_etat),
    aide=f"{graph.number_of_nodes()} nœuds · {graph.number_of_edges()} arêtes",
)
map_page_layout()

afficher_etat_donnees(etat_donnees(graph, methode_defaut))

if not evenements.empty and evenements["source"].astype(str).str.lower().str.contains("fictif").any():
    callout(
        "Points d'inondation de démonstration : à remplacer par les événements "
        "réels de la presse",
        "demonstration",
    )


@st.cache_data(show_spinner=False)
def _calcul_scores_risque(methode_cache: str, signature_graphe: tuple) -> dict:
    """Scores RoadRisk mémorisés par méthode et par graphe."""
    graph_cache = build_graph(warn=False)
    with st.spinner("Calcul des scores de risque…"):
        return get_road_risk_layer(graph_cache, methode_cache)


@st.cache_resource(show_spinner=False)
def _charger_classement(cle: tuple) -> object:
    """Classement critique mis en cache (clé = signature graphe + villages)."""
    graph_cache = build_graph(warn=False)
    villages_cache = load_villages()
    with st.spinner("Calcul du classement des tronçons critiques…"):
        return get_critical_roads_ranking(graph_cache, villages_cache)


# --- Contrôles en une seule rangée ---------------------------------------
col_recherche, col_periode, col_niveaux, col_types, col_validation = st.columns(
    [2.0, 1.0, 1.3, 1.3, 1.2], gap="small"
)
with col_recherche:
    zone_choisie = st.selectbox(
        "Rechercher une commune ou un village",
        [str(nom) for nom in villages["nom"]],
        index=None,
        placeholder="Nom du village ou de la commune…",
        key="recherche_zone",
    )
with col_periode:
    annee_choisie = st.selectbox(
        "Période des événements",
        [TOUTES_ANNEES, *annees_evenements(evenements)],
        key="periode_floodmap",
    )
with col_niveaux:
    niveaux_choisis = st.multiselect(
        "Niveaux de risque",
        [nom for nom, _bas, _haut in RISK_CLASSES],
        default=[nom for nom, _bas, _haut in RISK_CLASSES],
        key="niveaux_risque_floodmap",
    )
with col_types:
    types_choisis = st.multiselect(
        "Types de route (RoadRisk)",
        list(TYPES_ROUTE),
        default=list(TYPES_ROUTE),
        key="types_route_floodmap",
    )
with col_validation:
    precision_validation = st.toggle(
        "Points exacts et de quartier seulement",
        value=False,
        key="precision_validation_floodmap",
        help="Filtre de validation, désactivé par défaut : tous les points "
        "restent affichés tant qu'il n'est pas activé.",
    )

with st.expander("Couches et filtres", expanded=False):
    selection = panneau_calques(
        graph,
        cle_prefixe="floodmap",
        alea_defaut=methode_defaut,
        cle_alea="source_susceptibilite",
        defauts={
            "reseau": True,
            "roadrisk": True,
            "routes_sensibles": False,
            "critiques": True,
            "villages": True,
            "evenements": True,
            "signalements": True,
            "equipements": True,
        },
    )
methode = selection.alea or methode_defaut

def _afficher_carte(carte, cle):
    """Affiche une carte en capturant le dernier clic si la mémoire le permet."""
    try:
        return show_map(carte, HAUTEUR_CARTE, key=cle, returned_objects=["last_clicked"])
    except MemoryError:
        return show_map(carte, HAUTEUR_CARTE, key=cle, returned_objects=[])


# --- Vue cartographique : SIG, ML continu, classification ML ou comparaison ---
col_mode_carte, col_seuil_ml = st.columns([1.6, 1.6])
with col_mode_carte:
    mode_carte = st.selectbox(
        "Vue cartographique",
        ["Score ML continu", "Classification ML"],
        key="mode_carte_floodmap",
    )
with col_seuil_ml:
    seuil_ml = st.slider(
        "Seuil de classification ML",
        0.0,
        1.0,
        0.5,
        0.05,
        key="seuil_ml_floodmap",
    )
masquer_faibles_ml = st.checkbox(
    "Masquer les scores très faibles (< 0,05)",
    value=True,
    key="masquer_faibles_floodmap",
)
echelle_ml = st.selectbox(
    "Échelle du score",
    ["Racine carrée", "Linéaire"],
    key="echelle_score_floodmap",
)

signature_graphe = (
    graph.number_of_nodes(),
    graph.number_of_edges(),
    graph.graph.get("source"),
)
zones = get_susceptibility_layer(methode)
scores = _calcul_scores_risque(methode, signature_graphe)
provisoire = layer_is_provisional(methode)
rapport_susceptibilite = susceptibility_report(methode)
niveaux_inconnus = rapport_susceptibilite["niveaux_inconnus"]
evenements_periode = filtrer_evenements(evenements, annee_choisie)
evenements_filtres = (
    filtrer_par_precision(evenements_periode)
    if precision_validation
    else evenements_periode
)
evenements_masques = len(evenements_periode) - len(evenements_filtres)
profil_zone = (
    construire_profil_zone(
        graph,
        villages,
        evenements_filtres,
        scores,
        zone_choisie,
        sensitive_roads=risque_routier,
    )
    if zone_choisie
    else None
)

# Tous les types sélectionnés : aucun filtre (les tags non listés restent visibles).
types_tags = (
    sorted({tag for libelle in types_choisis for tag in TYPES_ROUTE[libelle]})
    if len(types_choisis) < len(TYPES_ROUTE)
    else None
)

# --- Synthèse --------------------------------------------------------------
afficher_score_ml = st.checkbox(
    "Afficher le score ML — Random Forest V2",
    value=False,
    key="afficher_score_ml_floodmap",
)
parts_sources = ["OpenStreetMap"]
if is_available():
    parts_sources.append("couches de susceptibilité de Géoinformation")
if sensibles_disponibles:
    parts_sources.append("routes sensibles (Pack 3)")
if afficher_score_ml:
    parts_sources.append("score ML — Random Forest V2 (LSI1, raster Sentinel-1)")
sources = "Sources : " + ", ".join(parts_sources)
demo = is_demo(graph) or not is_available()
if demo:
    sources += " (données de démonstration)"
if provisoire:
    sources += " · couche ML provisoire"

if provisoire:
    callout(
        "Couche ML provisoire : identique au SIG en attendant le modèle final — "
        "remplacée par la page Susceptibilité ML",
        "demonstration",
    )

if niveaux_inconnus:
    callout(
        "Niveau(x) de susceptibilité inconnu(s) ignoré(s) : "
        + ", ".join(str(niveau) for niveau in niveaux_inconnus)
        + ". Vérifier le nom des niveaux avec la Géoinformation.",
        "attention",
        titre="Niveaux non reconnus",
    )

result_card(
    *flood_summary(
        high_level_count(zones), high_risk_count(scores), len(evenements_filtres)
    ),
    sources=sources,
)

metric_row(
    [
        ("Villages", len(villages), None),
        (
            "Zones à risque élevé",
            high_level_count(zones),
            f"sur {len(zones)} zones",
        ),
        (
            "Tronçons à risque élevé",
            high_risk_count(scores),
            "score ≥ 50",
        ),
        (
            "Points documentés",
            len(evenements_filtres),
            annee_choisie if annee_choisie != TOUTES_ANNEES else None,
        ),
    ]
)

# --- Carte pleine largeur --------------------------------------------------
critiques: list[tuple[tuple[int, int, int], str]] = []
if selection.actif("critiques"):
    classement = _charger_classement(
        (
            graph.number_of_nodes(),
            graph.number_of_edges(),
            graph.graph.get("source"),
            len(villages),
            tuple(str(nom) for nom in villages["nom"]),
        )
    )
    critiques = [
        ((int(ligne.u), int(ligne.v), int(ligne.key)), str(ligne.troncon))
        for ligne in classement.head(10).itertuples(index=False)
    ]

reports = signalements_valides() if selection.actif("signalements") else None
if signalements_lecture_en_erreur():
    st.warning(MESSAGE_ERREUR_LECTURE)

mode_leger = bool(st.session_state.get("mode_leger", False))
show_susceptibility = (not mode_leger) and bool(selection.alea)
show_events = (not mode_leger) and selection.actif("evenements")
show_reports = (not mode_leger) and selection.actif("signalements")

def _carte_base(afficher_susceptibilite: bool) -> object:
    return flood_map(
        graph,
        villages,
        susceptibility=zones if afficher_susceptibilite else (),
        risk_scores=scores,
        sensitive_roads=risque_routier if sensibles_disponibles else None,
        show_sensitive=selection.actif("routes_sensibles") and not mode_leger,
        corridor=load_corridor(),
        events=evenements_filtres,
        focus=(profil_zone.lat, profil_zone.lon, profil_zone.nom) if profil_zone else None,
        risk_classes=niveaux_choisis,
        road_types=types_tags,
        show_network=selection.actif("reseau"),
        show_susceptibility=afficher_susceptibilite,
        show_risk=selection.actif("roadrisk") and not mode_leger,
        show_villages=selection.actif("villages"),
        show_events=show_events,
        critical_edges=critiques,
        show_critical=selection.actif("critiques"),
        reports=reports,
        show_reports=show_reports,
        base_tiles=selection.couche_fond,
        height=f"{HAUTEUR_CARTE}px",
    )


clic_carte = None
if mode_carte == "Score ML continu":
    carte = _carte_base(False)
    carte = carte_score_ml(carte, masquer_faibles_ml, echelle_ml)
    clic_carte = _afficher_carte(carte, "carte_floodmap")
elif mode_carte == "Classification ML":
    carte = _carte_base(False)
    carte = carte_classification_ml(carte, float(seuil_ml))
    clic_carte = _afficher_carte(carte, "carte_floodmap")
else:
    carte = _carte_base(True)
    if afficher_score_ml:
        carte = carte_score_ml(carte, masquer_faibles_ml, echelle_ml)
    clic_carte = _afficher_carte(carte, "carte_floodmap")

# --- Informations au clic --------------------------------------------------
if isinstance(clic_carte, dict) and clic_carte.get("last_clicked"):
    point = clic_carte["last_clicked"]
    lat = float(point.get("lat"))
    lon = float(point.get("lng"))
    niveau_sig = niveau_susceptibilite(lat, lon)
    score = score_ml_au_point(lat, lon)
    texte_score = f"{score:.3f}" if score is not None else "indisponible"
    st.info(
        f"Point cliqué : latitude {lat:.5f}, longitude {lon:.5f} — "
        f"susceptibilité SIG : {niveau_sig} — score ML : {texte_score}."
    )
st.caption(
    "Fond affiché : " + selection.attribution_fond + ". Crédits de tous les fonds — "
    + credits_fonds()
    + ". Un clic sur un tronçon affiche son score et sa vitesse estimée."
)

if profil_zone is not None:
    section(
        f"Fiche de zone — {profil_zone.nom}",
        "Risque à proximité, événements documentés, tronçons concernés et temps de trajet.",
    )
    with st.container(border=True):
        render_zone_fiche(profil_zone, compact=True)


def _figure_repartition(comptes: dict[str, int]) -> go.Figure:
    """Barres des tronçons par classe de RoadRisk Score."""
    niveaux = [nom for nom, _bas, _haut in RISK_CLASSES]
    figure = go.Figure(
        go.Bar(
            x=niveaux,
            y=[int(comptes.get(niveau, 0)) for niveau in niveaux],
            marker_color=[RISK_COLORS[niveau] for niveau in niveaux],
            text=[int(comptes.get(niveau, 0)) for niveau in niveaux],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{x} : %{y} tronçon(s)<extra></extra>",
        )
    )
    figure.update_layout(
        template=TEMPLATE_NAME,
        height=HAUTEUR_GRAPHIQUE,
        showlegend=False,
        margin=dict(l=8, r=8, t=16, b=8),
        yaxis=dict(showticklabels=False, showgrid=False, zeroline=False),
        xaxis=dict(title=None),
    )
    return figure


# --- Répartition et légende ------------------------------------------------
col_graphique, col_legende = st.columns([1.2, 1])

with col_graphique:
    section(
        "Répartition des niveaux de risque",
        "Nombre de tronçons du réseau par classe de RoadRisk Score.",
    )
    with panel("Tronçons par classe"):
        st.plotly_chart(
            _figure_repartition(risk_counts(scores)),
            width="stretch",
            config={"displayModeBar": False},
        )

with col_legende, st.expander("Légende", expanded=False):
    st.markdown("**Légende et lecture**")
    with st.container(border=True):
        st.markdown("**Susceptibilité**")
        comptes_zones = zone_counts(zones)
        for niveau in SUSCEPTIBILITY_LEVELS:
            couleur = SUSCEPTIBILITY_COLORS.get(niveau, PALETTE["steel"])
            st.markdown(
                f'<span style="display:inline-block;width:10px;height:10px;'
                f'background:{couleur};border-radius:2px;margin-right:6px;"></span>'
                f"{niveau} — {comptes_zones[niveau]} zone(s)",
                unsafe_allow_html=True,
            )
        st.markdown("**RoadRisk Score**")
        comptes_risque = risk_counts(scores)
        for niveau, _bas, _haut in RISK_CLASSES:
            couleur = RISK_COLORS[niveau]
            st.markdown(
                f'<span style="display:inline-block;width:10px;height:10px;'
                f'background:{couleur};border-radius:2px;margin-right:6px;"></span>'
                f"{niveau} — {comptes_risque[niveau]} tronçon(s)",
                unsafe_allow_html=True,
            )
        if sensibles_disponibles:
            st.markdown("**Routes sensibles (Pack 3)**")
            comptes_sensibles = sensitive_motif_counts(risque_routier)
            for motif, couleur in SENSITIVE_ROAD_COLORS.items():
                nombre = comptes_sensibles.get(motif, 0)
                if not nombre:
                    continue
                st.markdown(
                    f'<span style="display:inline-block;width:10px;height:10px;'
                    f'background:{couleur};border-radius:2px;margin-right:6px;"></span>'
                    f"{motif} — {nombre} tronçon(s) physique(s)",
                    unsafe_allow_html=True,
                )
            st.caption(
                f"{sensitive_segment_count(risque_routier)} tronçon(s) sensible(s) "
                "physique(s) au total. Le niveau de susceptibilité SIG n'est pas "
                "utilisé seul : 69 % du réseau est classé « Très élevé », ce qui "
                "ne discrimine pas les routes."
            )
        st.markdown("**Points d'inondation**")
        for libelle, couleur in (
            ("Point de presse", PRESS_EVENT_COLOR),
            ("Signalement citoyen validé", CITIZEN_EVENT_COLOR),
        ):
            st.markdown(
                f'<span style="display:inline-block;width:10px;height:10px;'
                f'background:{couleur};border-radius:50%;margin-right:6px;"></span>'
                f"{libelle}",
                unsafe_allow_html=True,
            )
        st.caption(
            "Le RoadRisk Score de démonstration croise la proximité des zones de "
            "susceptibilité avec le type de route ; il sera remplacé par le "
            "croisement réel sur le raster."
        )
        non_evalues = unassessed_segment_count(graph, scores)
        if non_evalues:
            st.caption(
                f"{non_evalues} tronçon(s) hors corridor : non évalués."
            )
        if is_available():
            st.caption(
                "Susceptibilité issue des couches de la Géoinformation (polygones "
                "SIG multicritère)."
            )
        else:
            st.caption(
                "Couches de susceptibilité et points d'inondation de démonstration. "
                "Les équipements (hôpitaux, écoles) ne sont pas encore fournis : "
                "seuls les villages sont affichés."
            )

# --- Points documentés -----------------------------------------------------
section(
    "Points documentés",
    "Presse et signalements citoyens validés, avec leur source.",
)
if evenements_filtres.empty:
    st.caption("Aucun point documenté pour cette période.")
else:
    st.markdown(
        tableau_evenements_html(evenements_filtres), unsafe_allow_html=True
    )
    st.caption(
        f"{len(evenements_filtres)} événement(s) affiché(s) · la précision du "
        "point est indiquée en pastille (exacte, quartier, ville)."
    )
    if precision_validation:
        st.caption(
            f"Filtre de validation actif : {evenements_masques} point(s) écarté(s) "
            "(précision « ville » ou inconnue). Désactivez-le pour tout réafficher."
        )

# --- Sources et méthode -----------------------------------------------------
with st.expander("Sources et méthode"):
    st.markdown(
        "- **Susceptibilité** : polygones et niveaux fournis par la Géoinformation "
        "(SIG multicritère). La sortie réelle du modèle Machine learning est "
        "le raster de scores (data/ml/).\n"
        "- **RoadRisk Score** : calculé dans le module de risque routier sur la couche de "
        "susceptibilité, croisé avec le type de route.\n"
        "- **Routes sensibles (Pack 3)** : tronçons qui croisent un oued ou ont "
        "été touchés par une crue Sentinel-1. Le motif est lu dans la table, "
        "jamais déduit du seul niveau de susceptibilité SIG.\n"
        "- **Réseau routier** : OpenStreetMap (ODbL).\n"
        "- **Points d'inondation** : presse géolocalisée et signalements citoyens "
        "validés.\n"
        "- **Limites** : classes relatives par quartiles, temps de trajet estimés "
        "(vitesses par type de route), pas mesurés sur le terrain.\n"
        "Un indice est un calcul, pas une consigne officielle."
    )

# --- Accès -----------------------------------------------------------------
col_insights, col_methode, col_signalement = st.columns(3)
with col_insights:
    link_card(
        "Model Insights",
        "Résultats du modèle ML",
        "pages/ModelInsights.py",
        "insights",
        key="lien_insights",
    )
with col_methode:
    link_card(
        "Données et méthode",
        "Méthode et sources",
        "pages/DataMethod.py",
        "description",
        key="lien_datamethod",
    )
with col_signalement:
    link_card(
        "Signalement",
        "Signaler un événement",
        "pages/Signalement.py",
        "report",
        key="lien_signalement",
    )
