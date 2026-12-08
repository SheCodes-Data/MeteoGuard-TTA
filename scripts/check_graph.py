"""Diagnostic du graphe routier MeteoGuard TTA (sans serveur Streamlit).

À lancer après ``python scripts/build_graph.py`` :

    python scripts/check_graph.py

Le script s'exécute en ligne de commande, sans serveur ni navigateur, mais il
importe ``src.roads.graph``, qui importe lui-même le paquet ``streamlit``
(décorateurs de cache et bandeau de démonstration) : le paquet doit donc être
installé dans l'environnement (``pip install -r requirements.txt``).

Si ``data/graph.graphml`` est absent, le script le dit, indique la commande à
lancer, et diagnostique le graphe de démonstration à la place.
"""

from __future__ import annotations

import logging
import sys
import time
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

logging.getLogger("streamlit").setLevel(logging.ERROR)

import networkx as nx  # noqa: E402
import pandas as pd  # noqa: E402

from src.roads.graph import (  # noqa: E402
    DATA_DIR,
    GRAPH_PATH,
    VILLAGES_PATH,
    ZONE_BOUNDS,
    _build_demo_graph,
    load_villages,
    nearest_node,
)
from src.roads.ranking import rank_critical_edges  # noqa: E402
from src.roads.speeds import (  # noqa: E402
    DEFAULT_SPEED_KMH,
    SPEEDS_KMH,
    haversine_km,
    speed_for,
)

AVERTISSEMENTS: list[str] = []

#: Distance au-delà de laquelle un village est signalé (coordonnées à vérifier).
DISTANCE_VILLAGE_KM: float = 1.0


def avertir(message: str) -> None:
    AVERTISSEMENTS.append(message)
    print(f"  ⚠ {message}")


def titre(texte: str) -> None:
    print(f"\n{'=' * 78}\n{texte}\n{'=' * 78}")


def charger_graphe() -> tuple[nx.MultiDiGraph, bool]:
    """Charge le graphe réel s'il existe, sinon le graphe de démonstration."""
    if not GRAPH_PATH.exists():
        print("Fichier absent : data/graph.graphml")
        print("Lancez d'abord : python scripts/build_graph.py")
        print("Diagnostic du graphe de démonstration à la place.\n")
        graph = _build_demo_graph()
        return graph, False
    try:
        import osmnx as ox

        graph = ox.load_graphml(GRAPH_PATH)
        if not all("travel_time" in d for _, _, _, d in graph.edges(keys=True, data=True)):
            from src.roads.speeds import add_travel_times

            add_travel_times(graph)
        graph.graph.setdefault("source", "osm")
        return graph, True
    except Exception as erreur:  # noqa: BLE001
        print(f"Impossible de lire {GRAPH_PATH} : {type(erreur).__name__}: {erreur}")
        print("Diagnostic du graphe de démonstration à la place.\n")
        graph = _build_demo_graph()
        return graph, False


def troncons_physiques(graph: nx.MultiDiGraph) -> int:
    return len({frozenset((u, v)) for u, v, _key in graph.edges(keys=True)})


def normaliser_valeur(valeur) -> list[str]:
    if valeur is None:
        return []
    if isinstance(valeur, (list, tuple, set)):
        resultat: list[str] = []
        for item in valeur:
            resultat.extend(normaliser_valeur(item))
        return resultat
    texte = str(valeur).strip()
    if not texte:
        return []
    return [texte]


def main() -> None:
    t0 = time.perf_counter()
    graph, est_reel = charger_graphe()
    temps_chargement = time.perf_counter() - t0
    source = graph.graph.get("source", "demo" if not est_reel else "osm")

    titre("1. Source et taille du graphe")
    print(f"Source : {source} ({'réel OSM' if source == 'osm' else 'démonstration'})")
    print(f"Temps de chargement a froid : {temps_chargement:.3f} s")
    print(f"Nœuds : {graph.number_of_nodes()}")
    print(f"Arêtes orientées : {graph.number_of_edges()}")
    print(f"Tronçons physiques : {troncons_physiques(graph)}")

    titre("2. Composante fortement connexe principale")
    if graph.number_of_nodes() == 0:
        avertir("Graphe vide.")
    else:
        composantes = list(nx.strongly_connected_components(graph))
        principale = max(composantes, key=len)
        part = len(principale) / graph.number_of_nodes() * 100.0
        print(f"Composante principale : {len(principale)} nœuds ({part:.1f} %)")
        if part < 95.0:
            avertir(f"Composante fortement connexe principale < 95 % ({part:.1f} %).")

    titre("3. Rattachement des villages et des destinations")
    villages = load_villages()
    destinations = {
        "Tétouan": (35.5730, -5.3720),
        "Port de Tanger Med": (35.8850, -5.5050),
    }
    # Récupérer DESTINATIONS si disponible
    try:
        from src.roads.graph import DESTINATIONS as DEST_REELLES

        destinations = DEST_REELLES
    except Exception:  # noqa: BLE001
        pass

    villages_a_verifier: list[tuple[str, float]] = []
    for _, row in villages.iterrows():
        lat, lon = float(row["lat"]), float(row["lon"])
        node = nearest_node(graph, lat, lon)
        nd = graph.nodes[node]
        distance = haversine_km(lat, lon, float(nd["y"]), float(nd["x"]))
        statut = ""
        if distance > DISTANCE_VILLAGE_KM:
            statut = "  ⚠ coordonnées à vérifier"
            villages_a_verifier.append((str(row["nom"]), distance))
            avertir(
                f"Village {row['nom']} : nœud le plus proche à {distance:.2f} km "
                "— coordonnées à vérifier."
            )
        print(f"  {row['nom']}: nœud {node} à {distance:.3f} km{statut}")
        for dest_name, (dlat, dlon) in destinations.items():
            dest_node = nearest_node(graph, dlat, dlon)
            d_nd = graph.nodes[dest_node]
            d_dist = haversine_km(dlat, dlon, float(d_nd["y"]), float(d_nd["x"]))
            print(f"      → {dest_name}: nœud {dest_node} à {d_dist:.3f} km")

    if villages_a_verifier:
        print(
            f"\nVillages à plus de {DISTANCE_VILLAGE_KM:.0f} km d'un nœud routier "
            "(coordonnées à vérifier) :"
        )
        for nom, distance in sorted(villages_a_verifier, key=lambda item: -item[1]):
            print(f"  - {nom} : nœud le plus proche à {distance:.2f} km — coordonnées à vérifier")
    else:
        print(
            f"\nAucun village à plus de {DISTANCE_VILLAGE_KM:.0f} km d'un nœud routier."
        )

    titre("4. Tags ref et name les plus fréquents")
    refs: Counter[str] = Counter()
    names: Counter[str] = Counter()
    for _, _, _, data in graph.edges(keys=True, data=True):
        for valeur in normaliser_valeur(data.get("ref")):
            refs[valeur] += 1
        for valeur in normaliser_valeur(data.get("name")):
            names[valeur] += 1

    print("Top 15 ref :")
    for valeur, compte in refs.most_common(15):
        print(f"  {valeur!r}: {compte}")
    print("Top 15 name :")
    for valeur, compte in names.most_common(15):
        print(f"  {valeur!r}: {compte}")

    refs_min = {v.casefold() for v in refs}
    names_min = {v.casefold() for v in names}
    # Le vrai réseau porte RN16, RN2 et A7 ; la N13 n'existe que dans la démo.
    axes_attendus = ("RN16", "RN2", "A7") if source == "osm" else ("N13",)
    for cible in axes_attendus:
        present = cible.casefold() in refs_min or cible.casefold() in names_min
        print(f"  {cible} présent : {'oui' if present else 'NON'}")
        if not present:
            avertir(f"Route {cible} absente du graphe.")

    titre("5. Types highway et vitesse retenue")
    highway_counts: Counter[str] = Counter()
    for _, _, _, data in graph.edges(keys=True, data=True):
        valeurs = normaliser_valeur(data.get("highway"))
        if not valeurs:
            valeurs = [""]
        for valeur in valeurs:
            highway_counts[valeur] += 1
    for highway, compte in sorted(highway_counts.items(), key=lambda item: -item[1]):
        vitesse = speed_for(highway)
        tag = highway.strip().lower()
        # Les bretelles ``*_link`` ont une vitesse dérivée (30 à 60 km/h) :
        # seule une vitesse par défaut sur un type inconnu est un avertissement.
        par_defaut = (
            tag not in SPEEDS_KMH
            and not tag.endswith("_link")
            and vitesse == DEFAULT_SPEED_KMH
        )
        marqueur = "  ⚠ vitesse par défaut" if par_defaut else ""
        if par_defaut and highway.strip():
            avertir(f"Type highway {highway!r} utilise la vitesse par défaut.")
        print(f"  {highway!r}: {compte} arêtes, {vitesse:.0f} km/h{marqueur}")

    titre("6. Classement critique (rank_critical_edges, sans cache)")
    debut = time.perf_counter()
    ranking = rank_critical_edges(graph, villages, use_cache=False)
    duree = time.perf_counter() - debut
    print(f"Temps de calcul : {duree:.2f} s")
    print(f"Tronçons évalués : {len(ranking)}")
    if duree > 60.0:
        avertir(f"Calcul du classement > 60 s ({duree:.1f} s).")

    titre("7. Résumé")
    if AVERTISSEMENTS:
        print("Avertissements :")
        for message in AVERTISSEMENTS:
            print(f"  - {message}")
    else:
        print("Aucun problème détecté.")


if __name__ == "__main__":
    main()
