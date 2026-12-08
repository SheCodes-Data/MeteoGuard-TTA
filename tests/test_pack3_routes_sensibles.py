"""Tests du Pack 3 « Routes sensibles » (données optionnelles)."""

from __future__ import annotations

import json
from pathlib import Path

import networkx as nx
import pandas as pd
import pytest

from src.gis.loader import (
    SensitiveRoad,
    load_road_risk_table,
    load_sensitive_roads,
)
from src.roads.graph import _build_demo_graph, load_villages, segment_count
from src.roads.ranking import (
    MAX_NETWORK_SHARE,
    MODE_SENSITIVE,
    SENSITIVE_SCENARIO_SENTENCE,
    extreme_scenario,
)
from src.roads.simulator import simulate
from src.roads.risk import (
    SENSITIVE_MOTIF_BOTH,
    SENSITIVE_MOTIF_OUED,
    SENSITIVE_MOTIF_S1,
    SENSITIVE_SCORE_HIGH,
    SENSITIVE_SCORE_INTERMEDIATE,
    SENSITIVE_SCORE_LOW,
    sensitive_motif,
    sensitive_motif_counts,
    sensitive_roads_near_village,
    sensitive_roads_scores,
    sensitive_road_score,
    sensitive_segment_count,
)

DATA = Path(__file__).resolve().parent / "data"
TABLE_FIXTURE = DATA / "echantillon_troncons_risque_jointure.csv"
GEOJSON_FIXTURE = DATA / "points_sensibles_routes_minimal.geojson"


def _table(rows: list[dict]) -> pd.DataFrame:
    """Table synthétique indexée par (u, v, key), sans fichier externe."""
    frame = pd.DataFrame(rows)
    return frame.set_index(["u", "v", "key"]).sort_index()


def _row(**extra: object) -> dict:
    """Ligne complète avec les valeurs par défaut d'une route sensible."""
    valeurs = {
        "name": "",
        "ref": "",
        "highway": "secondary",
        "longueur_m": 100.0,
        "susc_sig_niveau": "Très élevé",
        "dist_oued_m": 10.0,
        "croise_oued": False,
        "s1_freq_max": 0.0,
        "s1_inonde": False,
        "point_sensible": True,
        "motif_risque": "",
    }
    valeurs.update(extra)
    return valeurs


def test_lecture_de_l_echantillon_et_cles() -> None:
    """Le CSV d'essai est lu avec l'index (u, v, key) et des booléens réels."""
    table = load_road_risk_table(path=TABLE_FIXTURE)

    assert table is not None
    assert len(table) == 145
    assert list(table.index.names) == ["u", "v", "key"]
    assert bool(table.loc[(2065524965, 2513143311, 0), "point_sensible"]) is True
    assert bool(table.loc[(2065524965, 2513143311, 0), "croise_oued"]) is True
    assert bool(table.loc[(2065524965, 2513143311, 0), "s1_inonde"]) is False
    assert table["longueur_m"].dtype.kind == "f"
    assert table.index.get_level_values("key").dtype.kind in {"i", "u"}

    # Les compteurs physiques dédoublonnent les deux sens.
    assert sensitive_segment_count(table) == 60
    comptes = sensitive_motif_counts(table)
    assert comptes[SENSITIVE_MOTIF_S1] == 25
    assert comptes[SENSITIVE_MOTIF_OUED] == 25
    assert comptes[SENSITIVE_MOTIF_BOTH] == 10
    assert sum(comptes.values()) == 60


def test_valeurs_vides_et_booleens_tolerants(tmp_path: Path) -> None:
    """Vides, virgules et écritures oui/non ne cassent pas la lecture."""
    chemin = tmp_path / "troncons_risque_jointure.csv"
    chemin.write_text(
        "u,v,key,name,ref,highway,longueur_m,susc_sig_niveau,dist_oued_m,"
        "croise_oued,s1_freq_max,s1_inonde,point_sensible,motif_risque\n"
        "1,2,0,,,secondary,,Hors zone,,, , ,0,\n"
        "2,3,0,,,track,\"1 250,5\",Élevé,\"12,5\",oui,2,OUI,vrai,Croisement oued\n"
        "3,,0,,,primary,100,Élevé,10,false,0,false,false,\n",
        encoding="utf-8",
    )

    with pytest.warns(UserWarning, match="sans clé"):
        table = load_road_risk_table(path=chemin)

    assert table is not None
    assert len(table) == 2
    assert pd.isna(table.loc[(1, 2, 0), "dist_oued_m"])
    assert bool(table.loc[(1, 2, 0), "croise_oued"]) is False
    assert bool(table.loc[(1, 2, 0), "s1_inonde"]) is False
    assert bool(table.loc[(1, 2, 0), "point_sensible"]) is False
    assert float(table.loc[(2, 3, 0), "longueur_m"]) == pytest.approx(1250.5)
    assert float(table.loc[(2, 3, 0), "dist_oued_m"]) == pytest.approx(12.5)
    assert bool(table.loc[(2, 3, 0), "croise_oued"]) is True
    assert bool(table.loc[(2, 3, 0), "s1_inonde"]) is True
    assert bool(table.loc[(2, 3, 0), "point_sensible"]) is True


def test_fichiers_absents_ou_invalides(tmp_path: Path) -> None:
    """L'absence est normale ; un fichier invalide est signalé puis ignoré."""
    assert load_road_risk_table(directory=tmp_path) is None
    assert load_sensitive_roads(directory=tmp_path) is None

    csv = tmp_path / "troncons_risque_jointure.csv"
    csv.write_text("name,ref\nroute,N13\n", encoding="utf-8")
    with pytest.warns(UserWarning, match="colonnes"):
        assert load_road_risk_table(path=csv) is None

    geojson = tmp_path / "points_sensibles_routes.geojson"
    geojson.write_text("{pas du json", encoding="utf-8")
    with pytest.warns(UserWarning, match="illisible"):
        assert load_sensitive_roads(path=geojson) is None


def test_geojson_minimal() -> None:
    """Le GeoJSON d'essai expose quatre arêtes linéaires normalisées."""
    routes = load_sensitive_roads(path=GEOJSON_FIXTURE)

    assert routes is not None
    assert len(routes) == 4
    assert all(isinstance(route, SensitiveRoad) for route in routes)
    assert routes[0].edge == (2065524965, 2513143311, 0)
    assert routes[0].geometry["type"] == "LineString"
    assert len(routes[0].geometry["coordinates"]) >= 2
    assert routes[0].properties["point_sensible"] is True
    assert routes[0].properties["croise_oued"] is True


def test_scores_et_motifs_sans_susc_sig() -> None:
    """Le score suit point_sensible puis les deux indicateurs, jamais le SIG."""
    sensible = _row(point_sensible=True, croise_oued=True).copy()
    intermediaire = _row(point_sensible=False, s1_inonde=True).copy()
    faible = _row(point_sensible=False, croise_oued=False, s1_inonde=False).copy()

    assert sensitive_road_score(sensible) == SENSITIVE_SCORE_HIGH
    assert sensitive_road_score(intermediaire) == SENSITIVE_SCORE_INTERMEDIATE
    assert sensitive_road_score(faible) == SENSITIVE_SCORE_LOW

    # Changer le niveau SIG ne change pas le score Pack 3.
    sensible["susc_sig_niveau"] = "Faible"
    faible["susc_sig_niveau"] = "Très élevé"
    assert sensitive_road_score(sensible) == SENSITIVE_SCORE_HIGH
    assert sensitive_road_score(faible) == SENSITIVE_SCORE_LOW

    assert sensitive_motif(_row(s1_inonde=True)) == SENSITIVE_MOTIF_S1
    assert sensitive_motif(_row(croise_oued=True)) == SENSITIVE_MOTIF_OUED
    assert sensitive_motif(_row(s1_inonde=True, croise_oued=True)) == SENSITIVE_MOTIF_BOTH


def test_scores_limites_au_graphe(demo_graph) -> None:
    """Une clé absente du graphe ne crée pas de score inventé."""
    edge = next(iter(demo_graph.edges(keys=True)))
    table = _table([{"u": edge[0], "v": edge[1], "key": edge[2], **_row()}])

    scores = sensitive_roads_scores(demo_graph, table)

    assert set(scores) == {edge}
    assert scores[edge] == SENSITIVE_SCORE_HIGH


def test_scenario_routes_sensibles_sur_le_graphe_de_demonstration(demo_graph) -> None:
    """Le scénario ferme toutes les arêtes simulées point_sensible, une fois par sens."""
    edges = list(demo_graph.edges(keys=True))
    choisies = edges[:4]
    lignes = []
    for index, (u, v, key) in enumerate(choisies):
        lignes.append(
            {
                "u": u,
                "v": v,
                "key": key,
                **_row(
                    point_sensible=True,
                    croise_oued=index % 2 == 0,
                    s1_inonde=index % 2 == 1,
                    motif_risque="",
                ),
            }
        )
    table = _table(lignes)

    selection = extreme_scenario(
        pd.DataFrame(), mode=MODE_SENSITIVE, graph=demo_graph, risk_table=table
    )

    assert len(selection) == 4
    assert selection.details["aretes_or"] == 4
    assert selection.details["troncons_physiques"] == len(
        {frozenset((u, v)) for u, v, _key in choisies}
    )
    assert SENSITIVE_SCENARIO_SENTENCE in selection.explanation
    assert "tronçons physiques" in selection.explanation
    assert set(selection.edges) == set(choisies)
    assert int(selection.details["troncons_physiques"]) <= segment_count(demo_graph)


def test_nombre_annonce_egal_indicateurs_sur_le_graphe_de_demonstration(
    demo_graph,
) -> None:
    """Le nombre annoncé dans l'explication vaut ``troncons_fermes`` simulé."""
    graph = demo_graph.copy()
    u, v, key = next(iter(graph.edges(keys=True)))
    # Reproduit le cas réel où les deux sens d'une même route ont des clés
    # différentes : le comptage doit rester celui de ``canonical``.
    donnees = dict(graph.get_edge_data(u, v, key) or {})
    for reverse_key in list(graph[v][u]):
        graph.remove_edge(v, u, reverse_key)
    graph.add_edge(v, u, key=key + 1, **donnees)
    table = _table(
        [
            {"u": u, "v": v, "key": key, **_row()},
            {"u": v, "v": u, "key": key + 1, **_row()},
        ]
    )

    selection = extreme_scenario(
        pd.DataFrame(), mode=MODE_SENSITIVE, graph=graph, risk_table=table
    )
    simulation = simulate(graph, load_villages(), closed_edges=selection.edges)
    fermes = int(simulation.indicators["troncons_fermes"])

    assert fermes == 2
    assert int(selection.details["troncons_physiques"]) == fermes
    assert f"soit {fermes} tronçons physiques" in selection.explanation


def test_scenario_sensible_refuse_au_dela_du_plafond() -> None:
    """Un scénario qui fermerait tout le réseau est refusé explicitement."""
    graph = nx.MultiDiGraph()
    graph.add_node(0, y=35.60, x=-5.30)
    graph.add_node(1, y=35.61, x=-5.31)
    graph.add_edge(0, 1, key=0, highway="secondary")
    graph.add_edge(1, 0, key=0, highway="secondary")
    table = _table(
        [
            {"u": 0, "v": 1, "key": 0, **_row()},
            {"u": 1, "v": 0, "key": 0, **_row()},
        ]
    )

    selection = extreme_scenario(
        pd.DataFrame(), mode=MODE_SENSITIVE, graph=graph, risk_table=table
    )

    assert selection.table.empty
    assert selection.details["troncons_physiques"] == 1
    assert selection.details["part_reseau"] == pytest.approx(1.0)
    assert selection.details["part_reseau"] > MAX_NETWORK_SHARE
    assert "non appliqué" in selection.explanation
    assert "40 %" in selection.explanation


def test_comptage_pres_d_un_village(demo_graph) -> None:
    """Le compteur de proximité ne compte qu'une fois chaque route physique."""
    edge = next(iter(demo_graph.edges(keys=True)))
    u, v, key = edge
    lat = float(demo_graph.nodes[u]["y"])
    lon = float(demo_graph.nodes[u]["x"])
    table = _table(
        [
            {"u": u, "v": v, "key": key, **_row()},
            {"u": v, "v": u, "key": key, **_row()},
        ]
    )

    assert sensitive_roads_near_village(demo_graph, table, lat, lon, radius_km=100.0) == 1


def test_package_inclut_les_fichiers_pack3_si_presents(tmp_path: Path) -> None:
    """Les deux fichiers Pack 3 sont bien ajoutés au ZIP quand ils existent."""
    from scripts.package import creer_zip

    for nom in ("troncons_risque_jointure.csv", "points_sensibles_routes.geojson"):
        chemin = tmp_path / "data" / "gis" / nom
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text("{}", encoding="utf-8")

    inclus = creer_zip(tmp_path, tmp_path / "dist" / "meteoguard.zip")

    assert "data/gis/troncons_risque_jointure.csv" in inclus
    assert "data/gis/points_sensibles_routes.geojson" in inclus
