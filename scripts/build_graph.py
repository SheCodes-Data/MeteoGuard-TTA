"""Construction du graphe routier réel du corridor Tanger Med → Tétouan.

Télécharge le réseau routier OpenStreetMap (``network_type="drive"``) contenu
dans la boîte englobante de la zone, ajoute les vitesses et les temps de trajet
via ``src/roads/speeds.py``, puis sauvegarde ``data/graph.graphml``.

À exécuter une seule fois, hors Streamlit :

    python scripts/build_graph.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Permet d'exécuter le script depuis n'importe quel dossier.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.roads.graph import DATA_DIR, GRAPH_PATH, ZONE_BOUNDS  # noqa: E402
from src.roads.speeds import add_travel_times  # noqa: E402


def zone_bbox() -> tuple[float, float, float, float]:
    """Boîte englobante au format OSMnx 2.x : (gauche, bas, droite, haut)."""
    lat_min, lon_min, lat_max, lon_max = ZONE_BOUNDS
    return (lon_min, lat_min, lon_max, lat_max)


def build_graph() -> None:
    """Télécharge le réseau, calcule les temps de trajet et sauvegarde le GraphML."""
    import osmnx as ox

    # Cache Overpass dans data/ plutôt qu'un dossier « cache » à la racine.
    ox.settings.cache_folder = str(DATA_DIR / "osmnx_cache")

    bbox = zone_bbox()
    print(
        "Téléchargement OSM (drive) — zone "
        f"lat {ZONE_BOUNDS[0]} à {ZONE_BOUNDS[2]}, lon {ZONE_BOUNDS[1]} à {ZONE_BOUNDS[3]}…"
    )
    graph = ox.graph_from_bbox(
        bbox,
        network_type="drive",
        simplify=True,
        retain_all=False,
        truncate_by_edge=False,
    )
    print(f"  {graph.number_of_nodes()} nœuds, {graph.number_of_edges()} arêtes")

    add_travel_times(graph)
    graph.graph["source"] = "osm"
    graph.graph["zone_bounds"] = str(ZONE_BOUNDS)

    GRAPH_PATH.parent.mkdir(parents=True, exist_ok=True)
    ox.save_graphml(graph, GRAPH_PATH)
    print(f"Graphe sauvegardé : {GRAPH_PATH}")


if __name__ == "__main__":
    build_graph()
