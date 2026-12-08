"""Tests du cache pickle du graphe et de son JSON d'empreintes.

Le cache n'est relu que si ``data/graph.pkl.json`` confirme les versions et les
SHA-256 du GraphML et du pkl. Ces tests vérifient qu'aucun ``pickle.load`` n'est
appelé sur un fichier dont l'empreinte n'a pas été vérifiée.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import networkx as nx
import pytest

import src.roads.graph as graph_mod


def _petit_graphe() -> nx.MultiDiGraph:
    """Graphe minimal, sans temps de trajet (il doit être ajouté au chargement)."""
    graph = nx.MultiDiGraph(name="test")
    graph.add_node(1, x=-5.3720, y=35.5730)
    graph.add_node(2, x=-5.3600, y=35.5850)
    graph.add_edge(1, 2, key=0, highway="primary", length=1000.0)
    graph.add_edge(2, 1, key=0, highway="primary", length=1000.0)
    return graph


@pytest.fixture()
def grapheml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """GraphML factice, chemins du cache et compteur d'appels au lecteur OSMnx."""
    chemin = tmp_path / "graph.graphml"
    chemin.write_text("<graphml/>", encoding="utf-8")
    cache = tmp_path / "graph.pkl"
    manifeste = tmp_path / "graph.pkl.json"
    appels = {"n": 0}

    def faux_load(path, *args, **kwargs):
        appels["n"] += 1
        return _petit_graphe()

    monkeypatch.setattr("osmnx.load_graphml", faux_load)
    return chemin, cache, manifeste, appels


def _lire_manifeste(manifeste: Path) -> dict:
    return json.loads(manifeste.read_text(encoding="utf-8"))


def _ecrire_manifeste(manifeste: Path, contenu: dict) -> None:
    manifeste.write_text(json.dumps(contenu), encoding="utf-8")


def _espion_pickle_load(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Espionne ``pickle.load`` et renvoie la liste des fichiers ouverts."""
    charges: list[str] = []
    vrai_load = graph_mod.pickle.load

    def espion(fichier, *args, **kwargs):
        charges.append(str(getattr(fichier, "name", "")))
        return vrai_load(fichier, *args, **kwargs)

    monkeypatch.setattr(graph_mod.pickle, "load", espion)
    return charges


def test_cache_absent_lit_le_graphml_et_ecrit_pkl_et_json(grapheml) -> None:
    chemin, cache, manifeste, appels = grapheml

    graph = graph_mod._load_graph_cached(str(chemin))

    assert appels["n"] == 1
    assert cache.exists() and manifeste.exists()
    manifeste_lu = _lire_manifeste(manifeste)
    assert len(manifeste_lu["graphml_sha256"]) == 64
    assert len(manifeste_lu["pkl_sha256"]) == 64
    assert manifeste_lu["pkl_sha256"] == hashlib.sha256(cache.read_bytes()).hexdigest()
    assert graph.graph["source"] == "osm"
    assert all("travel_time" in data for _, _, _, data in graph.edges(keys=True, data=True))


def test_cache_valide_evite_de_relire_le_graphml(grapheml) -> None:
    chemin, cache, manifeste, appels = grapheml
    premier = graph_mod._load_graph_cached(str(chemin))

    second = graph_mod._load_graph_cached(str(chemin))

    assert appels["n"] == 1
    assert second.number_of_edges() == premier.number_of_edges()
    assert second.graph["source"] == "osm"
    assert second[1][2][0]["highway"] == "primary"


def test_un_octet_du_pkl_modifie_ignore_le_cache_sans_pickle_load(
    grapheml, monkeypatch: pytest.MonkeyPatch
) -> None:
    chemin, cache, manifeste, appels = grapheml
    graph_mod._load_graph_cached(str(chemin))
    contenu = bytearray(cache.read_bytes())
    contenu[len(contenu) // 2] ^= 0xFF
    cache.write_bytes(bytes(contenu))

    charges = _espion_pickle_load(monkeypatch)
    graph = graph_mod._load_graph_cached(str(chemin))

    assert appels["n"] == 2
    assert graph.number_of_edges() == 2
    assert charges == []  # aucun pickle.load sur le pkl altéré
    assert _lire_manifeste(manifeste)["pkl_sha256"] == hashlib.sha256(
        cache.read_bytes()
    ).hexdigest()


def test_pkl_tronque_est_ignore(grapheml, monkeypatch: pytest.MonkeyPatch) -> None:
    chemin, cache, manifeste, appels = grapheml
    graph_mod._load_graph_cached(str(chemin))
    cache.write_bytes(cache.read_bytes()[:20])

    charges = _espion_pickle_load(monkeypatch)
    graph_mod._load_graph_cached(str(chemin))

    assert appels["n"] == 2
    assert charges == []


def test_json_absent_ignore_le_cache(grapheml, monkeypatch: pytest.MonkeyPatch) -> None:
    chemin, cache, manifeste, appels = grapheml
    graph_mod._load_graph_cached(str(chemin))
    manifeste.unlink()

    charges = _espion_pickle_load(monkeypatch)
    graph_mod._load_graph_cached(str(chemin))

    assert appels["n"] == 2
    assert charges == []
    assert manifeste.exists()  # réécrit après reconstruction


def test_json_illisible_ignore_le_cache(grapheml, monkeypatch: pytest.MonkeyPatch) -> None:
    chemin, cache, manifeste, appels = grapheml
    graph_mod._load_graph_cached(str(chemin))
    manifeste.write_text("ceci n'est pas du JSON", encoding="utf-8")

    charges = _espion_pickle_load(monkeypatch)
    graph_mod._load_graph_cached(str(chemin))

    assert appels["n"] == 2
    assert charges == []


def test_graphml_modifie_invalide_le_cache(grapheml) -> None:
    chemin, cache, manifeste, appels = grapheml
    graph_mod._load_graph_cached(str(chemin))
    ancienne_empreinte = _lire_manifeste(manifeste)["graphml_sha256"]
    chemin.write_text("<graphml><!-- modifié --></graphml>", encoding="utf-8")

    graph_mod._load_graph_cached(str(chemin))

    assert appels["n"] == 2
    assert _lire_manifeste(manifeste)["graphml_sha256"] != ancienne_empreinte


def test_version_de_python_differente_ignore_le_cache(grapheml) -> None:
    chemin, cache, manifeste, appels = grapheml
    graph_mod._load_graph_cached(str(chemin))
    contenu = _lire_manifeste(manifeste)
    contenu["python"] = [2, 7]
    _ecrire_manifeste(manifeste, contenu)

    graph_mod._load_graph_cached(str(chemin))

    assert appels["n"] == 2


def test_rechargement_cache_recalcule_travel_times(grapheml, monkeypatch: pytest.MonkeyPatch) -> None:
    """Le graphe relu du cache recalcule toujours les temps de trajet."""
    chemin, cache, manifeste, appels = grapheml
    graph_mod._load_graph_cached(str(chemin))  # premier chargement

    appels_travel = {"n": 0}
    original = graph_mod.add_travel_times

    def espion(graph):
        appels_travel["n"] += 1
        return original(graph)

    monkeypatch.setattr(graph_mod, "add_travel_times", espion)
    graph_mod._load_graph_cached(str(chemin))  # relu depuis le cache

    assert appels_travel["n"] == 1


def test_version_de_networkx_differente_ignore_le_cache(grapheml) -> None:
    chemin, cache, manifeste, appels = grapheml
    graph_mod._load_graph_cached(str(chemin))
    contenu = _lire_manifeste(manifeste)
    contenu["networkx"] = "0.0.0-inconnu"
    _ecrire_manifeste(manifeste, contenu)

    graph_mod._load_graph_cached(str(chemin))

    assert appels["n"] == 2
