"""Configuration pytest pour MeteoGuard TTA.

Les décorateurs de cache de Streamlit sont remplacés par l'identité, ce qui
permet de tester le moteur hors runtime Streamlit.
"""

from __future__ import annotations

import sys
import types
from collections.abc import Iterator
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Faux module streamlit : les caches deviennent des décorateurs identité.
streamlit = types.ModuleType("streamlit")


class _CacheDecorator:
    def __init__(self, *args, **kwargs) -> None:
        pass

    def __call__(self, func=None, *args, **kwargs):
        if callable(func) and not args and not kwargs:
            return func

        def decorator(function):
            return function

        if callable(func):
            return func
        return decorator


streamlit.cache_resource = _CacheDecorator()
streamlit.cache_data = _CacheDecorator()


def _noop(*args, **kwargs) -> None:
    return None


for _name in (
    "warning",
    "error",
    "info",
    "success",
    "caption",
    "markdown",
    "title",
    "subheader",
    "set_page_config",
):
    setattr(streamlit, _name, _noop)

sys.modules["streamlit"] = streamlit


@pytest.fixture(scope="session")
def _cache_graphe_session(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Cache du graphe partagé par la session, hors du vrai ``data/``."""
    return tmp_path_factory.mktemp("meteoguard_caches") / "graph.pkl"


@pytest.fixture(autouse=True)
def isolation_chemins(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _cache_graphe_session: Path,
) -> Iterator[None]:
    """Redirige caches, SQLite et photos hors de ``data/`` pour chaque test.

    Les tests marqués ``real_data_readonly`` gardent les chemins réels : ils
    lisent le vrai graphe et ne doivent rien y écrire.
    """
    if request.node.get_closest_marker("real_data_readonly"):
        yield
        return

    racine = tmp_path / "_isolation"
    base = racine / "data" / "processed" / "signalements.db"
    photos = racine / "data" / "uploads" / "signalements"
    base.parent.mkdir(parents=True, exist_ok=True)
    photos.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("METEOGUARD_PROJECT_DIR", str(racine))
    monkeypatch.setenv("METEOGUARD_DB_PATH", str(base))
    monkeypatch.setenv("METEOGUARD_PHOTO_DIR", str(photos))
    monkeypatch.setenv("METEOGUARD_GRAPH_CACHE_PATH", str(_cache_graphe_session))
    monkeypatch.setenv(
        "METEOGUARD_RANKING_CACHE_PATH", str(tmp_path / "ranking_cache.csv")
    )
    monkeypatch.setenv(
        "METEOGUARD_RISK_CACHE_PATH", str(tmp_path / "road_risk_scores.json")
    )

    import src.database.database as backend
    import src.roads.graph as graph_mod
    import src.roads.ranking as ranking_mod
    import src.roads.risk as risk_mod

    monkeypatch.setattr(graph_mod, "GRAPH_CACHE_PATH", _cache_graphe_session)
    monkeypatch.setattr(
        ranking_mod, "RANKING_CACHE_PATH", tmp_path / "ranking_cache.csv"
    )
    monkeypatch.setattr(
        risk_mod, "RISK_CACHE_PATH", tmp_path / "road_risk_scores.json"
    )
    risk_mod._SCORE_CACHE.clear()

    monkeypatch.setattr(backend, "PROJECT_DIR", racine)
    monkeypatch.setattr(backend, "DB_PATH", base)
    monkeypatch.setattr(backend, "PHOTO_DIR", photos)
    yield


@pytest.fixture()
def demo_graph():
    """Graphe de démonstration, même si ``data/graph.graphml`` existe.

    Certains tests portent sur des routes et villages propres à la
    démonstration (N13, P4705) : ils ne doivent pas dépendre du graphe réel
    présent sur la machine de l'utilisateur.
    """
    from src.roads.graph import _build_demo_graph

    return _build_demo_graph()
