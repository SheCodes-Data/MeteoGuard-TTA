"""Mesure des temps du moteur routier sur le graphe disponible.

Chronomètre cinq étapes clés — ``load_graph()`` au premier chargement,
``simulate()``, ``rank_critical_edges()``, ``road_risk_score()`` et
``nearest_edge()`` — sur le graphe réel (``data/graph.graphml``) s'il existe,
sinon sur le graphe de démonstration. Chaque mesure affiche OK ou LENT au-delà
de 5 secondes, et les résultats sont aussi écrits dans
``data/bench_results.txt``.

    python scripts/bench_engine.py [--n-troncons 3]

Le premier appel de ``load_graph()`` mesure ce que voit l'application : lecture
du cache pickle s'il est valide, sinon du GraphML. Les mesures portent sur le
graphe chargé (démonstration ici, réseau complet chez l'utilisateur) : elles ne
décrivent pas un autre graphe.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

# Hors Streamlit, les caches émettent un avertissement « No runtime » inutile.
logging.getLogger("streamlit").setLevel(logging.ERROR)

from src.roads.graph import (  # noqa: E402
    DATA_DIR,
    GRAPH_PATH,
    demo_warning_message,
    edge_label,
    is_demo,
    load_graph,
    load_villages,
    nearest_edge,
    segment_count,
    snap_destinations,
    snap_villages,
)
from src.roads.ranking import (  # noqa: E402
    MODE_CRITICAL,
    MODE_SENSITIVE,
    extreme_scenario,
    rank_critical_edges,
)
from src.roads.risk import risk_class, road_risk_score  # noqa: E402
from src.roads.simulator import simulate  # noqa: E402
from src.demo.flood import get_susceptibility  # noqa: E402
from src.gis import load_road_risk_table  # noqa: E402

#: Seuil au-delà duquel une fonction est considérée comme trop lente (s).
SEUIL_SECONDES: float = 5.0

#: Fichier de sortie des mesures (créé au lancement).
BENCH_RESULTS_PATH: Path = DATA_DIR / "bench_results.txt"

#: Mesures enregistrées : (nom, durée, statut).
MESURES: list[tuple[str, float, str]] = []


def _statut(duree: float) -> str:
    """Statut lisible d'une durée par rapport au seuil."""
    return "OK" if duree <= SEUIL_SECONDES else f"LENT (> {SEUIL_SECONDES:.0f} s)"


def _enregistrer(nom: str, duree: float) -> None:
    """Mémorise et affiche une mesure avec son statut."""
    etat = _statut(duree)
    MESURES.append((nom, duree, etat))
    print(f"  {nom:<38} {duree:7.2f} s   {etat}")


def _chrono(nom: str, fonction, *args, **kwargs) -> tuple[float, object]:
    """Exécute ``fonction`` et renvoie sa durée (s) et son résultat."""
    debut = time.perf_counter()
    resultat = fonction(*args, **kwargs)
    duree = time.perf_counter() - debut
    _enregistrer(nom, duree)
    return duree, resultat


def _ecrire_resultats(
    source: str,
    graph,
    villages,
    ranking,
    simulation,
    fermetures: list,
    note: str,
    scenario_sensible=None,
) -> Path:
    """Écrit le rapport de mesures dans ``data/bench_results.txt``."""
    lents = [nom for nom, duree, _ in MESURES if duree > SEUIL_SECONDES]
    lignes = [
        "MeteoGuard TTA — mesures du moteur routier",
        f"Date : {datetime.now().isoformat(timespec='seconds')}",
        f"Graphe : {source} — {graph.number_of_nodes()} nœuds, "
        f"{graph.number_of_edges()} arêtes, {segment_count(graph)} tronçons physiques",
        f"Fichier : {GRAPH_PATH} ({'présent' if GRAPH_PATH.exists() else 'absent'})",
        f"Villages suivis : {len(villages)}",
        f"Seuil LENT : {SEUIL_SECONDES:.0f} s",
        "",
        f"{'Fonction':<38} {'Temps (s)':>9}   Statut",
        "-" * 62,
    ]
    for nom, duree, etat in MESURES:
        lignes.append(f"{nom:<38} {duree:9.2f}   {etat}")
    lignes.extend(
        [
            "-" * 62,
            f"Verdict : {'LENT : ' + ', '.join(lents) if lents else 'toutes les fonctions sont OK'}",
            "",
            f"Villages impactés : {int(simulation.indicators['villages_impactes'])}",
            "Isolés d'au moins une destination : "
            f"{int(simulation.indicators['villages_isoles_au_moins_une'])}",
            "Isolés de toutes les destinations : "
            f"{int(simulation.indicators['villages_isoles_toutes'])}",
            f"Tronçons évalués par le classement : {len(ranking)}",
        ]
    )
    if fermetures:
        lignes.append(
            "Tronçons fermés pour simulate() : "
            + ", ".join(edge_label(graph, edge) for edge in fermetures)
        )
    if scenario_sensible is not None:
        selection, simulation_sensible = scenario_sensible
        lignes.extend(
            [
                "",
                "Scénario Routes sensibles (Pack 3) :",
                f"Arêtes orientées fermées : {len(selection)}",
                "Tronçons physiques : "
                f"{int(selection.details.get('troncons_physiques', 0))}",
                "Part du réseau : "
                f"{float(selection.details.get('part_reseau', 0.0)) * 100:.1f} %",
                "Villages impactés : "
                f"{int(simulation_sensible.indicators['villages_impactes'])}",
                "Isolés d'au moins une destination : "
                f"{int(simulation_sensible.indicators['villages_isoles_au_moins_une'])}",
                "Isolés de toutes les destinations : "
                f"{int(simulation_sensible.indicators['villages_isoles_toutes'])}",
                f"Sélection : {selection.explanation}",
            ]
        )
    if note:
        lignes.append(note)
    BENCH_RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    BENCH_RESULTS_PATH.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return BENCH_RESULTS_PATH


def main() -> int:
    """Chronomètre le moteur et affiche un verdict par fonction."""
    parser = argparse.ArgumentParser(description="Mesure des temps du moteur routier.")
    parser.add_argument(
        "--n-troncons",
        type=int,
        default=3,
        help="nombre de tronçons fermés pour la mesure de simulate() (3 par défaut)",
    )
    options = parser.parse_args()

    print("Mesures (seuil : 5 s) :")
    _dur_load, graph = _chrono("load_graph() [1er chargement]", load_graph, warn=False)
    villages = load_villages()
    source = "démonstration" if is_demo(graph) else "OSM réel"
    print(
        f"\nGraphe : {source} — {graph.number_of_nodes()} nœuds, "
        f"{graph.number_of_edges()} arêtes, {segment_count(graph)} tronçons physiques"
    )
    print(f"Fichier : {GRAPH_PATH} ({'présent' if GRAPH_PATH.exists() else 'absent'})")
    note = ""
    if is_demo(graph):
        message = demo_warning_message(graph)
        note = f"Attention : {message}"
        print(f"Avertissement : {message}")
    print(f"Villages suivis : {len(villages)}")

    nodes = snap_villages(graph, villages)
    destinations = snap_destinations(graph)

    _dur_risk, scores = _chrono(
        "road_risk_score()",
        road_risk_score,
        graph,
        get_susceptibility("SIG multicritère"),
    )
    _dur_ranking, ranking = _chrono(
        "rank_critical_edges()", rank_critical_edges, graph, villages, use_cache=False
    )

    selection = extreme_scenario(
        ranking, n=options.n_troncons, mode=MODE_CRITICAL, graph=graph
    )
    fermetures = selection.edges
    if fermetures:
        print(
            "  Tronçons fermés : "
            + ", ".join(edge_label(graph, edge) for edge in fermetures)
        )
    _dur_simulate, simulation = _chrono(
        "simulate()",
        simulate,
        graph,
        villages,
        None,
        fermetures,
        nodes=nodes,
        dest_nodes=destinations,
    )

    # Scénario Pack 3 : uniquement si la table réelle des routes sensibles est
    # présente. Aucun scénario n'est inventé à partir d'un fichier absent.
    scenario_sensible = None
    table_sensible = load_road_risk_table()
    if table_sensible is not None and not table_sensible.empty:
        selection_sensible = extreme_scenario(
            ranking, mode=MODE_SENSITIVE, graph=graph, risk_table=table_sensible
        )
        fermetures_sensibles = selection_sensible.edges
        if fermetures_sensibles:
            print(
                "  Routes sensibles fermées : "
                + ", ".join(edge_label(graph, edge) for edge in fermetures_sensibles)
            )
        _dur_sensible, simulation_sensible = _chrono(
            "simulate() [routes sensibles]",
            simulate,
            graph,
            villages,
            None,
            fermetures_sensibles,
            nodes=nodes,
            dest_nodes=destinations,
        )
        scenario_sensible = (selection_sensible, simulation_sensible)
    else:
        print(
            "  Routes sensibles : table data/gis/troncons_risque_jointure.csv "
            "absente, scénario ignoré."
        )

    # nearest_edge : premier appel (construction de l'index de proximité) puis
    # moyenne sur cinq clics, une fois l'index chaud.
    if not villages.empty:
        lat0 = float(villages.iloc[0]["lat"])
        lon0 = float(villages.iloc[0]["lon"])
        _chrono("nearest_edge() [1er appel]", nearest_edge, graph, lat0, lon0)
        points = list(
            zip(
                villages["lat"].head(5).astype(float),
                villages["lon"].head(5).astype(float),
            )
        )
        debut = time.perf_counter()
        for lat, lon in points:
            nearest_edge(graph, lat, lon)
        _enregistrer(
            f"nearest_edge() [moyenne {len(points)} appels]",
            (time.perf_counter() - debut) / len(points),
        )

    print(
        f"\nRésultat : {int(simulation.indicators['villages_impactes'])} village(s) impacté(s), "
        f"{int(simulation.indicators['villages_isoles_au_moins_une'])} isolé(s) d'au moins une "
        f"destination, {int(simulation.indicators['villages_isoles_toutes'])} de toutes."
    )
    if scores:
        classes = {risk_class(float(score)) for score in scores.values()}
        print(
            f"RoadRisk : {len(scores)} arêtes notées, classes présentes : "
            + ", ".join(sorted(classes))
        )
    print(f"Classement : {len(ranking)} tronçon(s) évalué(s).")

    chemin = _ecrire_resultats(
        source,
        graph,
        villages,
        ranking,
        simulation,
        fermetures,
        note,
        scenario_sensible,
    )
    print(f"Résultats écrits dans : {chemin}")

    lents = [nom for nom, duree, _ in MESURES if duree > SEUIL_SECONDES]
    print()
    if lents:
        print(f"Fonctions au-delà de {SEUIL_SECONDES:.0f} s : {', '.join(lents)}.")
        return 1
    print(f"Toutes les fonctions restent sous {SEUIL_SECONDES:.0f} s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
