"""Test de parcours complet sur le vrai graphe OSMnx (marque slow)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

osmnx = pytest.importorskip("osmnx")
pytest.importorskip("shapely")

from src.gis import get_critical_roads_ranking
from src.roads.graph import GRAPH_PATH, is_demo, load_graph, load_villages
from src.routing import find_detour, simulate_closure
from src.ui.pdf import scenario_pdf_bytes


pytestmark = pytest.mark.slow

GRAPH_FILE = Path("data/graph.graphml")


@pytest.fixture(scope="module")
def graphe_reel(tmp_path_factory: pytest.TempPathFactory):
    if not GRAPH_FILE.exists():
        pytest.skip("data/graph.graphml absent")
    import src.roads.graph as graph_mod

    # Le fixture de module s'exécute avant l'isolation par test : le cache
    # doit rester dans tmp pour ne jamais écrire dans data/.
    cache = tmp_path_factory.mktemp("parcours_reel") / "graph.pkl"
    ancien_cache = graph_mod.GRAPH_CACHE_PATH
    graph_mod.GRAPH_CACHE_PATH = cache
    try:
        t0 = time.perf_counter()
        graph = load_graph(warn=False)
    finally:
        graph_mod.GRAPH_CACHE_PATH = ancien_cache
    elapsed = time.perf_counter() - t0
    print(f"\nTemps de chargement a froid du graphe : {elapsed:.3f} s")
    if is_demo(graph):
        pytest.skip("graphe de démonstration : le vrai graphe n'a pas été chargé")
    return graph


def test_parcours_reel(graphe_reel) -> None:
    graph = graphe_reel
    villages = load_villages()

    # 1. Classement critique.
    ranking = get_critical_roads_ranking(graph, villages)
    assert not ranking.empty
    assert {"u", "v", "key"}.issubset(set(ranking.columns))

    # 2. Simulation de fermeture d'un troncon du classement.
    ligne = ranking.iloc[0]
    fermeture = [(int(ligne["u"]), int(ligne["v"]), int(ligne["key"]))]
    simulation = simulate_closure(graph, villages, fermeture)
    assert simulation.table is not None
    assert set(simulation.table.columns) >= {
        "village",
        "destination",
        "temps_avant",
        "temps_apres",
        "delta_t",
        "statut",
    }
    for colonne in ("village", "destination", "statut"):
        assert simulation.table[colonne].notna().all()

    # 3. Detour (aucune exception).
    nodes = list(graph.nodes)
    detour = find_detour(graph, fermeture, nodes[0], nodes[-1])
    assert detour is None or hasattr(detour, "found")

    # 4. PDF.
    pdf = scenario_pdf_bytes(
        "titre",
        "resume",
        simulation.indicators,
        [str(fermeture[0])],
        simulation.table,
    )
    assert pdf.startswith(b"%PDF")
