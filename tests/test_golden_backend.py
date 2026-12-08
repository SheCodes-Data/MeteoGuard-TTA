"""Garde-fou des résultats backend sur le vrai graphe.

Les valeurs de ``tests/data/golden_backend.json`` ont été mesurées sur
``data/graph.graphml``. Ce test est lent et se saute explicitement si le vrai
graphe ou ses dépendances ne sont pas disponibles.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
GOLDEN_PATH = Path(__file__).parent / "data" / "golden_backend.json"


def _sha256_scores(scores: dict[tuple[int, int, int], float]) -> str:
    """SHA-256 canonique des scores arrondis, triés par clé."""
    canonique = [
        [int(u), int(v), int(key), round(float(score), 6)]
        for (u, v, key), score in sorted(
            scores.items(), key=lambda item: (item[0][0], item[0][1], item[0][2])
        )
    ]
    contenu = json.dumps(canonique, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(contenu.encode("utf-8")).hexdigest()


@pytest.mark.slow
@pytest.mark.real_data_readonly
def test_golden_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Recalcule le classement et les scores, puis les compare au golden."""
    pytest.importorskip("osmnx")
    pytest.importorskip("shapely")

    import src.roads.graph as graph_mod
    from src.demo.flood import SIG_METHOD, get_susceptibility
    from src.gis.loader import load_corridor
    from src.roads.graph import (
        GRAPH_PATH,
        is_demo,
        load_graph,
        load_villages,
        segment_count,
    )
    from src.roads.ranking import rank_critical_edges
    from src.roads.risk import road_risk_score

    if not GRAPH_PATH.is_file() or not GOLDEN_PATH.is_file():
        pytest.skip("vrai graphe ou valeurs de référence absents")

    # Le test reste en lecture seule sur data/ : le cache du graphe va dans tmp.
    monkeypatch.setattr(graph_mod, "GRAPH_CACHE_PATH", tmp_path / "graph.pkl")
    graph = load_graph(warn=False)
    if is_demo(graph):
        pytest.skip("graphe de démonstration : valeurs de référence inapplicables")

    attendu = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    villages = load_villages()
    zones = get_susceptibility(SIG_METHOD)
    corridor = load_corridor()

    scores = road_risk_score(graph, zones, corridor, use_cache=False)
    ranking = rank_critical_edges(graph, villages, use_cache=False)

    top = [
        {
            "u": int(row.u),
            "v": int(row.v),
            "key": int(row.key),
            "trajets_coupes": int(row.trajets_coupes),
            "villages_touches": int(row.villages_touches),
            "allongement_total": round(float(row.allongement_total), 6),
            "isole_tous": bool(row.isole_tous),
        }
        for row in ranking.head(20).itertuples(index=False)
    ]

    assert graph.number_of_nodes() == attendu["noeuds"]
    assert graph.number_of_edges() == attendu["aretes"]
    assert segment_count(graph) == attendu["troncons_physiques"]
    assert _sha256_scores(scores) == attendu["scores_sha256"]
    assert top == attendu["classement_20"]
