"""Vérifie que les tests n'écrivent pas dans le vrai dossier ``data/``."""

from __future__ import annotations

from pathlib import Path


def test_chemins_de_cache_rediriges(tmp_path: Path) -> None:
    """Les caches du graphe, du classement et des scores sont temporaires."""
    import src.roads.graph as graph_mod
    import src.roads.ranking as ranking_mod
    import src.roads.risk as risk_mod

    assert not graph_mod.GRAPH_CACHE_PATH.is_relative_to(graph_mod.DATA_DIR)
    assert not ranking_mod.RANKING_CACHE_PATH.is_relative_to(graph_mod.DATA_DIR)
    assert not risk_mod.RISK_CACHE_PATH.is_relative_to(graph_mod.DATA_DIR)
    # Le cache du graphe est partagé par la session, sous la racine pytest.
    assert graph_mod.GRAPH_CACHE_PATH.is_relative_to(tmp_path.parent)
    assert ranking_mod.RANKING_CACHE_PATH.is_relative_to(tmp_path)
    assert risk_mod.RISK_CACHE_PATH.is_relative_to(tmp_path)


def test_base_et_photos_redirigees(tmp_path: Path) -> None:
    """La base SQLite et les photos restent sous le dossier temporaire du test."""
    from src.database import database as backend

    assert backend.PROJECT_DIR.is_relative_to(tmp_path)
    assert backend.DB_PATH.is_relative_to(tmp_path)
    assert backend.PHOTO_DIR.is_relative_to(tmp_path)


def test_classement_et_scores_ecrivent_hors_de_data(demo_graph) -> None:
    """Les caches du classement et des scores sont créés dans le temporaire."""
    import src.roads.ranking as ranking_mod
    import src.roads.risk as risk_mod
    from src.demo.flood import SIG_METHOD, get_susceptibility
    from src.roads.graph import load_villages
    from src.roads.ranking import rank_critical_edges

    ranking = rank_critical_edges(demo_graph, load_villages())
    assert not ranking.empty
    assert ranking_mod.RANKING_CACHE_PATH.is_file()
    assert not ranking_mod.RANKING_CACHE_PATH.is_relative_to(ranking_mod.DATA_DIR)

    risk_mod._SCORE_CACHE.clear()
    scores = risk_mod.road_risk_score(
        demo_graph, get_susceptibility(SIG_METHOD), use_cache=True
    )
    assert scores
    assert risk_mod.RISK_CACHE_PATH.is_file()
    assert not risk_mod.RISK_CACHE_PATH.is_relative_to(risk_mod.DATA_DIR)
