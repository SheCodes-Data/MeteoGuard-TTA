"""RoadWatch — simulateur de fermeture de tronçons.

La page ne calcule rien : elle appelle le moteur de ``src/roads`` (simulation,
détour, classement) et l'habillage de ``src/ui``.
"""

from __future__ import annotations

import streamlit as st

from src.roads.graph import (
    DESTINATIONS,
    SEUIL_RATTACHEMENT_M,
    edge_label,
    load_villages,
    nearest_edge,
    rattachements_table,
    snap_destinations,
    snap_villages,
)
from src.routing import build_graph, find_detour, simulate_closure, travel_time
from src.gis import (
    METHODS,
    get_critical_roads_ranking,
    get_road_risk_layer,
    load_road_risk_table,
)
from src.gis.loader import HORS_CORRIDOR_VILLAGES
from src.roads.ranking import (
    MODE_RISK,
    MODE_SENSITIVE,
    SCENARIO_MODE_LABELS,
    extreme_scenario,
    ponts_exclus,
)
from src.roads.simulator import (
    AXIS_CATEGORIES,
    MAIN_AXIS_CATEGORIES,
    close_street_by_name,
    destination_phrase,
    merge_closed,
    scenario_csv_bytes,
    street_axes,
    village_destination_statuses,
    village_statuses,
)
from src.gis import get_susceptibility_layer, merged_flood_events
from src.ui.layers import credits_fonds, panneau_calques
from src.ui.map import roadwatch_map
from src.ui.pdf import scenario_pdf_bytes
from src.ui.situation import etat_donnees, afficher_etat_donnees
from src.ui.style import (
    callout,
    link_card,
    map_page_layout,
    metric_row,
    page_header,
    panel,
    result_card,
    scenario_table_style,
    section,
    show_map,
    system_status,
)
from src.ui.summary import scenario_reading, scenario_summary

#: Hauteur de la carte RoadWatch (px).
HAUTEUR_CARTE = 720

map_page_layout()

graph = build_graph(warn=False)
villages = load_villages()
village_nodes = snap_villages(graph, villages)
dest_nodes = snap_destinations(graph)
methode = METHODS[0] if METHODS else "SIG multicritère"

_table_rattachements = rattachements_table(graph, villages, seuil_m=SEUIL_RATTACHEMENT_M)

libelle_etat, niveau_etat = system_status(graph)

page_header(
    "RoadWatch — simulateur de fermeture",
    "Fermez un axe ou cliquez sur un tronçon : les villages touchés, les minutes "
    "perdues et l'itinéraire alternatif sont recalculés immédiatement.",
    compact=True,
    statut=(libelle_etat, niveau_etat),
    aide=f"{graph.number_of_nodes()} nœuds · {graph.number_of_edges()} arêtes",
)

afficher_etat_donnees(etat_donnees(graph, methode))


def _cle_classement(graph_cache, villages_cache) -> tuple:
    """Clé de cache basée sur la signature du graphe et des villages."""
    return (
        str(graph_cache.graph.get("source", "")),
        graph_cache.number_of_nodes(),
        graph_cache.number_of_edges(),
        len(villages_cache),
        tuple(villages_cache["nom"].astype(str).tolist())
        if "nom" in villages_cache.columns
        else (),
    )


@st.cache_resource(show_spinner=False)
def _charger_classement(cle: tuple) -> object:
    """Classement critique mis en cache (clé = signature graphe + villages)."""
    graph_cache = build_graph(warn=False)
    villages_cache = load_villages()
    st.info("Premier calcul du classement des tronçons critiques… (environ 30 s)")
    with st.spinner("Calcul du classement des tronçons critiques…"):
        return get_critical_roads_ranking(graph_cache, villages_cache)


@st.cache_data(show_spinner=False)
def _calcul_scores_risque(signature_graphe: tuple) -> dict:
    """Scores RoadRisk mis en cache (clé = signature du graphe)."""
    graph_cache = build_graph(warn=False)
    with st.spinner("Calcul des scores de risque…"):
        return get_road_risk_layer(graph_cache, "SIG multicritère")


ranking = _charger_classement(_cle_classement(graph, villages))
signature_graphe = (
    graph.number_of_nodes(),
    graph.number_of_edges(),
    graph.graph.get("source"),
)
scores_risque = _calcul_scores_risque(signature_graphe)
risque_routier = load_road_risk_table()
sensibles_disponibles = bool(
    risque_routier is not None and not risque_routier.empty
)

closed = list(st.session_state.setdefault("closed_edges", []))

scenario_extreme = str(st.session_state.get("scenario_extreme", "Aucun"))
mode_extreme = next(
    (cle for cle, libelle in SCENARIO_MODE_LABELS.items() if libelle == scenario_extreme),
    None,
)
if mode_extreme == MODE_SENSITIVE and not sensibles_disponibles:
    # Le fichier peut disparaître entre deux exécutions : on revient au mode
    # « Aucun » au lieu de laisser une option absente de la liste.
    st.session_state["scenario_extreme"] = "Aucun"
    mode_extreme = None
selection_extreme = None
extreme_edges: list[tuple[int, int, int]] = []
if mode_extreme is not None:
    with st.spinner("Évaluation du scénario extrême…"):
        selection_extreme = extreme_scenario(
            ranking,
            n=3,
            mode=mode_extreme,
            graph=graph,
            risk_scores=scores_risque if mode_extreme == MODE_RISK else None,
            risk_table=risque_routier,
        )
    extreme_edges = selection_extreme.edges
closures = merge_closed(closed, extreme_edges)

simulation = simulate_closure(
    graph,
    villages,
    closures,
    destinations=DESTINATIONS,
    nodes=village_nodes,
    dest_nodes=dest_nodes,
)
indicateurs = simulation.indicators

# --- Contrôles en une seule rangée ------------------------------------------
col_fermeture, col_extreme, col_itineraire = st.columns(
    [1.7, 1.0, 1.3], gap="small"
)

detour_path = None
village_choisi = None
destination_choisie = None

with col_fermeture:
    with panel("Fermetures"):
        reseau_complet = st.toggle(
            "Afficher tout le réseau",
            value=False,
            key="reseau_complet_roadwatch",
            help="Par défaut, seules les routes principales et secondaires sont "
            "dessinées ; les tronçons fermés, le détour et les villages restent "
            "toujours affichés.",
        )
        categories = st.multiselect(
            "Types d'axes",
            options=list(AXIS_CATEGORIES),
            default=list(MAIN_AXIS_CATEGORIES),
            key="types_axes_roadwatch",
            help="Par défaut, seuls les axes principaux sont proposés : les "
            "rues résidentielles restent hors de la liste.",
        )
        axes = street_axes(graph, categories)
        axe = st.selectbox(
            "Fermer un axe entier",
            axes,
            index=None,
            placeholder="Choisir une route…",
            key="axe_fermeture",
        )
        if not categories:
            st.caption("Sélectionnez au moins un type d'axe pour fermer une route.")
        if st.button(
            "Sélectionner une route",
            disabled=axe is None,
            width="stretch",
            key="btn_selectionner_route",
        ):
            if axe is not None:
                st.session_state["troncon_selectionne"] = axe
                st.session_state["route_selectionnee"] = axe

        if st.button(
            "Fermer la route",
            type="primary",
            disabled=axe is None,
            width="stretch",
            key="btn_fermer_axe",
        ):
            st.session_state["closed_edges"] = merge_closed(
                closed, close_street_by_name(graph, axe)
            )
            st.rerun()

        if st.button(
            "Fermer la route",
            disabled=axe is None,
            width="stretch",
            key="btn_fermer_route",
        ):
            if axe is not None:
                st.session_state["closed_edges"] = merge_closed(
                    closed, close_street_by_name(graph, axe)
                )
                st.rerun()

        if closed:
            labels: dict[str, tuple[int, int, int]] = {}
            for index, edge in enumerate(closed):
                label = edge_label(graph, edge)
                if label in labels:
                    label = f"{label} · {index + 1}"
                labels[label] = edge
            gardees = st.multiselect(
                "Tronçons fermés — décochez pour rouvrir",
                options=list(labels),
                default=list(labels),
                key="troncons_fermes",
            )
            if len(gardees) != len(labels):
                st.session_state["closed_edges"] = [labels[label] for label in gardees]
                st.rerun()
            if st.button("Réinitialiser la simulation", width="stretch", key="btn_reinitialiser"):
                st.session_state["closed_edges"] = []
                st.rerun()
            if st.button("Réinitialiser la simulation", width="stretch", key="btn_reinitialiser_simulation"):
                st.session_state["closed_edges"] = []
                st.rerun()
        else:
            st.caption("Aucun tronçon fermé pour l'instant.")
    st.caption("Temps de trajet estimés à partir de vitesses par type de route.")

with col_extreme:
    with panel("Scénario extrême"):
        options_scenarios = ["Aucun", *SCENARIO_MODE_LABELS.values()]
        if not sensibles_disponibles:
            options_scenarios = [
                option
                for option in options_scenarios
                if option != SCENARIO_MODE_LABELS[MODE_SENSITIVE]
            ]
        st.selectbox(
            "Scénario extrême",
            options=options_scenarios,
            key="scenario_extreme",
            help="Ferme d'un coup un ensemble de tronçons vulnérables aux inondations.",
        )
        if selection_extreme is not None:
            st.caption(selection_extreme.explanation)
            if mode_extreme == MODE_SENSITIVE:
                st.caption(
                    f"{int(selection_extreme.details.get('troncons_physiques', 0))} "
                    "tronçon(s) physique(s) fermé(s) — une route à double sens "
                    "compte une fois."
                )

with col_itineraire:
    noms_villages = list(village_nodes)
    with panel("Itinéraire alternatif"):
        if noms_villages:
            index_defaut = noms_villages.index("Fnideq") if "Fnideq" in noms_villages else 0
            village_choisi = st.selectbox(
                "Depuis", noms_villages, index=index_defaut, key="village_depart"
            )
            destination_choisie = st.selectbox(
                "Vers", list(dest_nodes), key="destination_arrivee"
            )
        else:
            st.caption("Aucun village suivi : rattachement impossible.")
            village_choisi = None
            destination_choisie = None

        if noms_villages and village_choisi is not None and destination_choisie is not None:
            detour = find_detour(
                graph, closures, village_nodes[village_choisi], dest_nodes[destination_choisie]
            )
            detour_path = detour.path if detour.found else None
            normal_minutes, _ = travel_time(
                graph, village_nodes[village_choisi], dest_nodes[destination_choisie]
            )
            if detour.found:
                ecart = detour.minutes - normal_minutes if normal_minutes is not None else None
                legende_ecart = (
                    f" — écart : {ecart:+.0f} min par rapport au trajet normal"
                    if ecart is not None
                    else ""
                )
                st.caption(
                    f"Détour {village_choisi} → {destination_choisie} : {detour.minutes:.0f} min "
                    f"(trajet normal : {normal_minutes:.0f} min{legende_ecart}) "
                    "(tracé en vert sur la carte)."
                )
            else:
                st.caption(
                    f"Aucun itinéraire alternatif de {village_choisi} vers {destination_choisie} "
                    "avec les fermetures actuelles."
                )

# --- Carte pleine largeur ---------------------------------------------------
mode_leger = bool(st.session_state.get("mode_leger", False))
carte = roadwatch_map(
    graph,
    villages,
    closed_edges=closures,
    detour_path=detour_path,
    statuses=village_statuses(simulation),
    destination_details=village_destination_statuses(simulation),
    risk_scores=scores_risque if not mode_leger else None,
    show_all_network=reseau_complet and not mode_leger,
    show_susceptibility=False if mode_leger else False,
    show_events=False if mode_leger else False,
    show_reports=False if mode_leger else False,
    base_tiles="Neutre",
    height=f"{HAUTEUR_CARTE}px",
)
resultat_carte = show_map(
    carte,
    HAUTEUR_CARTE,
    key="carte_roadwatch",
    returned_objects=["last_clicked"],
)
st.caption(
    "Couleurs : réseau normal en gris, risque en orange, fermetures en rouge, "
    "villages isolés en violet. Un clic sur la carte ferme le tronçon le plus "
    "proche du point cliqué."
)

clic = (resultat_carte or {}).get("last_clicked")
if clic:
    point = (round(float(clic["lat"]), 5), round(float(clic["lng"]), 5))
    if point != st.session_state.get("dernier_clic_roadwatch"):
        troncon = nearest_edge(graph, point[0], point[1])
        if troncon is None:
            st.toast("Aucun tronçon à proximité du clic")
        else:
            st.session_state["closed_edges"] = merge_closed(closed, [troncon])
        st.session_state["dernier_clic_roadwatch"] = point
        st.rerun()

# --- Panneau du tronçon sélectionné ----------------------------------------
if st.session_state.get("troncon_selectionne"):
    with panel("Tronçon sélectionné"):
        st.caption(str(st.session_state["troncon_selectionne"]))

# --- Résultats -------------------------------------------------------------
section(
    "Résultats de la simulation",
    "Impact des fermetures sur l'accès des villages aux destinations de référence.",
)

if st.button(
    "Lancer la simulation",
    type="primary",
    width="stretch",
    key="btn_lancer_simulation",
):
    st.session_state["simulation_lancee"] = True

if st.button(
    "Afficher l'itinéraire alternatif",
    width="stretch",
    key="btn_afficher_itineraire",
):
    st.session_state["afficher_itineraire"] = True

result_card(
    *scenario_summary(indicateurs),
    sources="Temps de trajet estimés à partir de vitesses par type de route",
)

metric_row(
    [
        ("Tronçons fermés", int(indicateurs["troncons_fermes"]), None),
        ("Villages impactés", int(indicateurs["villages_impactes"]), None),
        (
            "Isolés d'au moins une destination",
            int(indicateurs["villages_isoles_au_moins_une"]),
            None,
        ),
        (
            "Isolés de toutes les destinations",
            int(indicateurs["villages_isoles_toutes"]),
            None,
        ),
        (
            "Allongement maximal",
            f"{float(indicateurs['allongement_max']):.0f} min"
            if float(indicateurs["allongement_max"]) > 0
            else "—",
            "sur un trajet restant accessible",
        ),
    ]
)

detail_isolement = indicateurs["isoles_par_destination"]
if isinstance(detail_isolement, dict) and detail_isolement:
    st.caption("Villages isolés, destination par destination")
    metric_row(
        [
            (
                f"Isolés {destination_phrase(destination)}",
                int(nombre),
                "village(s) sans itinéraire",
            )
            for destination, nombre in detail_isolement.items()
        ]
    )

if st.session_state.get("simulation_lancee"):
    try:
        _temps_initial = float(normal_minutes) if normal_minutes is not None else None
    except Exception:
        _temps_initial = None
    try:
        _temps_apres = float(detour.minutes) if detour.found else None
    except Exception:
        _temps_apres = None
    _delta = (
        _temps_apres - _temps_initial
        if _temps_initial is not None and _temps_apres is not None
        else None
    )
    _pct = (
        (_delta / _temps_initial * 100.0)
        if _temps_initial not in (None, 0) and _delta is not None
        else None
    )
    _alt_dispo = bool(detour.found) if "detour" in globals() else None
    metric_row(
        [
            (
                "Temps de trajet initial",
                f"{_temps_initial:.0f} min" if _temps_initial is not None else "—",
                None,
            ),
            (
                "Temps de trajet après fermeture",
                f"{_temps_apres:.0f} min" if _temps_apres is not None else "Inaccessible",
                None,
            ),
            (
                "Temps supplémentaire",
                f"{_delta:.0f} min" if _delta is not None else "—",
                None,
            ),
            (
                "Augmentation",
                f"{_pct:.1f} %" if _pct is not None else "—",
                None,
            ),
            ("Villages affectés", int(indicateurs["villages_impactes"]), None),
            (
                "Population concernée",
                "n.c.",
                None,
            ),
            (
                "Itinéraire alternatif",
                "Disponible" if _alt_dispo else "Indisponible",
                None,
            ),
        ]
    )

callout(
    scenario_reading(indicateurs),
    "info",
    titre="Que montre ce résultat ?",
)
st.caption(
    "Rappel : temps de trajet estimés à partir de vitesses par type de route, "
    "non mesurés sur le terrain."
)
st.caption(
    "Villages hors corridor (" + ", ".join(HORS_CORRIDOR_VILLAGES) + ") : leur "
    "niveau de risque n'est pas évalué, mais leur simulation d'accessibilité reste "
    "valable."
)

onglets = st.tabs(["Temps avant / après", "Classement des tronçons critiques"])
with onglets[0]:
    st.caption(
        "Une ligne par village et par destination : un village peut être isolé de "
        "l'hôpital tout en gardant l'accès à Tétouan. « Inaccessible » signale un "
        "trajet impossible ; l'écart n'est alors pas calculable."
    )
    st.dataframe(
        scenario_table_style(simulation.table),
        hide_index=True,
        width="stretch",
        height=320,
        column_order=[
            "village",
            "destination",
            "statut",
            "temps_avant",
            "temps_apres",
            "delta_t",
        ],
        column_config={
            "village": "Village",
            "destination": "Destination",
            "statut": "Statut",
            "temps_avant": st.column_config.TextColumn("Avant (min)"),
            "temps_apres": st.column_config.TextColumn("Après (min)"),
            "delta_t": st.column_config.TextColumn("Écart (min)"),
        },
    )
    col_pdf, col_csv = st.columns(2)
    with col_pdf:
        st.download_button(
            "Exporter le scénario (PDF)",
            data=scenario_pdf_bytes(
                scenario_summary(indicateurs)[1],
                scenario_reading(indicateurs),
                indicateurs,
                [edge_label(graph, edge) for edge in closures],
                simulation.table,
            ),
            file_name="scenario_roadwatch.pdf",
            mime="application/pdf",
            width="stretch",
            key="export_scenario_pdf",
        )
    with col_csv:
        st.download_button(
            "Exporter le scénario (CSV)",
            data=scenario_csv_bytes(simulation.table),
            file_name="scenario_roadwatch.csv",
            mime="text/csv",
            width="stretch",
            key="export_scenario",
        )
with onglets[1]:
    st.caption(
        "Chaque tronçon emprunté par les trajets de référence est fermé seul, puis "
        "l'allongement total, les trajets coupés et les villages touchés sont cumulés."
    )
    st.dataframe(
        ranking.drop(columns=["u", "v", "key", "isole_tous"]).head(10),
        hide_index=True,
        width="stretch",
        height=320,
        column_config={
            "troncon": "Tronçon",
            "nom": "Route",
            "allongement_total": st.column_config.NumberColumn(
                "Allongement total (min)", format="%.0f"
            ),
            "trajets_coupes": st.column_config.NumberColumn("Trajets coupés"),
            "villages_touches": st.column_config.NumberColumn("Villages touchés"),
        },
    )

with st.expander("Tronçons exclus du classement"):
    try:
        exclus = ponts_exclus(graph, villages)
        st.dataframe(exclus, hide_index=True, width="stretch")
    except Exception:  # noqa: BLE001
        st.dataframe(ponts_exclus(graph, villages), hide_index=True, width="stretch")
    st.caption(
        "Ces ponts desservent uniquement une destination de référence (ex. port "
        "de Tanger Med). Ils sont exclus du classement mais restent simulables."
    )

with st.expander("Rattachements des villages et destinations"):
    st.dataframe(
        _table_rattachements,
        hide_index=True,
        width="stretch",
        column_config={
            "type": "Type",
            "nom": "Nom",
            "noeud": "Nœud",
            "distance_m": st.column_config.NumberColumn("Distance (m)", format="%.0f"),
            "statut": "Statut",
        },
    )
    st.caption(
        f"Seuil de rattachement : {SEUIL_RATTACHEMENT_M:.0f} m. « rattachement à vérifier » "
        "si la distance dépasse le seuil."
    )

with st.expander("Sources et méthode"):
    st.markdown(
        "- **Réseau routier et temps de trajet** : OpenStreetMap (ODbL), vitesses "
        "estimées par type de route.\n"
        "- **Risque routier** : scores RoadRisk calculés sur la couche de "
        "susceptibilité.\n"
        "- **Classement critique** : simulation de fermeture de chaque tronçon sur "
        "les trajets de référence. Les routes qui desservent à elles seules une "
        "destination (par exemple l'hôpital) sont exclues du classement : leur "
        "coupure isole forcément la destination.\n"
        "- **Limites** : temps estimés, non mesurés ; scénarios de démonstration "
        "sur graphe de démonstration possible.\n"
        "Un indice est un calcul, pas une consigne officielle."
    )

col_methode, col_signalement = st.columns(2)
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
