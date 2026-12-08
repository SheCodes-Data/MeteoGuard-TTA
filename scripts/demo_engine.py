"""Test manuel du moteur routier, exécuté hors Streamlit.

Affiche dans le terminal : un trajet normal village → Tétouan, la fermeture
d'un tronçon, la fermeture de plusieurs tronçons, le classement critique et le
scénario extrême.

    python scripts/test_engine.py
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

# Hors Streamlit, les caches émettent un avertissement « No runtime » inutile ici.
logging.getLogger("streamlit").setLevel(logging.ERROR)

import pandas as pd  # noqa: E402

from src.roads.detour import find_detour  # noqa: E402
from src.roads.graph import (  # noqa: E402
    DESTINATIONS,
    edge_label,
    is_demo,
    load_graph,
    load_villages,
    snap_destinations,
    snap_villages,
)
from src.roads.ranking import (  # noqa: E402
    MODE_CRITICAL,
    MODE_RISK,
    RANKING_CACHE_PATH,
    extreme_scenario,
    rank_critical_edges,
)
from src.roads.stats import busiest_axes  # noqa: E402
from src.roads.simulator import (  # noqa: E402
    STATUS_ISOLATED,
    close_street_by_name,
    destination_isolation_labels,
    display_table,
    merge_closed,
    simulate,
)
from src.roads.travel import path_edges, travel_time  # noqa: E402

pd.set_option("display.width", 140)
pd.set_option("display.max_colwidth", 40)

VILLAGE_TEST = "Fnideq"
DESTINATION_TEST = "Tétouan"


def titre(texte: str) -> None:
    """Affiche un titre de section lisible dans le terminal."""
    print(f"\n{'=' * 78}\n{texte}\n{'=' * 78}")


def afficher_simulation(simulation, titre_tableau: str) -> None:
    """Affiche les indicateurs puis les lignes impactées d'une simulation."""
    indicateurs = simulation.indicators
    print(
        f"{titre_tableau} — tronçons fermés : {int(indicateurs['troncons_fermes'])} | "
        f"villages impactés : {int(indicateurs['villages_impactes'])} | "
        f"villages allongés : {int(indicateurs['villages_allonges'])} | "
        f"isolés d'au moins une destination : {int(indicateurs['villages_isoles_au_moins_une'])} | "
        f"isolés de toutes les destinations : {int(indicateurs['villages_isoles_toutes'])} | "
        f"allongement max : {float(indicateurs['allongement_max']):.1f} min"
    )
    print("Détail par destination : " + " · ".join(destination_isolation_labels(indicateurs)))
    impactes = simulation.table[simulation.table["statut"] != "Inchangé"]
    if impactes.empty:
        print("Aucun village impacté.")
        return
    print(display_table(impactes).to_string(index=False))


def main() -> None:
    """Déroule le scénario de test complet."""
    graph = load_graph()
    villages = load_villages()
    nodes = snap_villages(graph, villages)
    destinations = snap_destinations(graph)

    print(f"Source du graphe : {'démonstration' if is_demo(graph) else 'OSM réel'}")
    print(
        f"Nœuds : {graph.number_of_nodes()} | arêtes : {graph.number_of_edges()} | "
        f"villages : {len(villages)} | destinations : {', '.join(DESTINATIONS)}"
    )
    print(f"Rattachement (3 exemples) : {list(nodes.items())[:3]}")

    titre(f"1. Trajet normal {VILLAGE_TEST} → {DESTINATION_TEST}")
    minutes, chemin = travel_time(graph, nodes[VILLAGE_TEST], destinations[DESTINATION_TEST])
    if minutes is None or chemin is None:
        print("Destination inaccessible : vérifier le graphe.")
        return
    troncons = path_edges(graph, chemin)
    print(
        f"{VILLAGE_TEST} → {DESTINATION_TEST} : {minutes:.1f} min "
        f"({len(chemin)} nœuds, {len(troncons)} tronçons)"
    )
    print("Itinéraire : " + " → ".join(edge_label(graph, edge) for edge in troncons[:6])
          + (" → …" if len(troncons) > 6 else ""))

    titre("2. Fermeture d'un tronçon")
    troncon = troncons[len(troncons) // 2]
    print(f"Tronçon fermé : {edge_label(graph, troncon)}")
    une_fermeture = simulate(graph, villages, DESTINATIONS, [troncon], nodes=nodes, dest_nodes=destinations)
    afficher_simulation(une_fermeture, "Après fermeture")

    detour = find_detour(graph, [troncon], nodes[VILLAGE_TEST], destinations[DESTINATION_TEST])
    if detour.found:
        print(f"Détour {VILLAGE_TEST} → {DESTINATION_TEST} : {detour.minutes:.1f} min")
    else:
        print(f"Aucun détour possible de {VILLAGE_TEST} vers {DESTINATION_TEST}.")

    titre("3. Fermeture de plusieurs tronçons (axes principaux)")
    axes = busiest_axes(graph, limit=2)
    fermetures = []
    for axe in axes:
        fermetures = merge_closed(fermetures, close_street_by_name(graph, axe))
    print(f"Axes fermés : {', '.join(axes) if axes else 'aucun axe identifié'}")
    print(f"Tronçons fermés : {len(fermetures)}")
    plusieurs = simulate(graph, villages, DESTINATIONS, fermetures, nodes=nodes, dest_nodes=destinations)
    afficher_simulation(plusieurs, "Après fermetures")

    titre("4. Classement critique (Critical Roads Ranking)")
    cache_existant = RANKING_CACHE_PATH.exists()
    debut = time.perf_counter()
    ranking = rank_critical_edges(graph, villages)
    duree = time.perf_counter() - debut
    etat_cache = "cache disque réutilisé" if cache_existant else "premier calcul, cache créé"
    print(f"Calcul en {duree:.2f} s ({etat_cache}) — {RANKING_CACHE_PATH}")
    colonnes = ["troncon", "allongement_total", "trajets_coupes", "villages_touches"]
    print(ranking.head(8)[colonnes].to_string(index=False))

    for mode in (MODE_RISK, MODE_CRITICAL):
        selection = extreme_scenario(ranking, n=3, mode=mode, graph=graph)
        titre(f"5. Scénario extrême — mode {selection.mode} ({len(selection)} tronçons)")
        print(selection.explanation)
        affichage = selection.table
        if "troncon" in affichage.columns:
            colonnes_selection = [
                colonne
                for colonne in ("troncon", "risque", "classe", "allongement_total", "trajets_coupes")
                if colonne in affichage.columns
            ]
            print(affichage[colonnes_selection].to_string(index=False))
        scenario = simulate(
            graph,
            villages,
            DESTINATIONS,
            selection.edges,
            nodes=nodes,
            dest_nodes=destinations,
        )
        afficher_simulation(scenario, "Scénario extrême")

        isoles = scenario.table.loc[
            scenario.table["statut"] == STATUS_ISOLATED, "village"
        ].unique()
        print(
            "Villages isolés d'au moins une destination : "
            f"{', '.join(sorted(isoles)) if len(isoles) else 'aucun'}"
        )


if __name__ == "__main__":
    main()
