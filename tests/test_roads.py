"""Tests du moteur routier de MeteoGuard TTA."""

from __future__ import annotations

import tempfile
from pathlib import Path

import networkx as nx
import pandas as pd
import pytest
pytestmark = pytest.mark.slow

from src.roads.graph import (
    DESTINATIONS,
    load_graph,
    load_villages,
    nearest_edge,
    remove_edges,
    snap_villages,
    snap_destinations,
)
from src.roads.ranking import (
    CRITICAL_MODE_KEPT_TAGS,
    DEFAULT_FALLBACK_N,
    HIGH_RISK_CLASSES,
    MAX_NETWORK_SHARE,
    MODE_CRITICAL,
    MODE_RISK,
    RISK_MODE_EXCLUDED_TAGS,
    SCENARIO_EXCLUDED_TAGS,
    _read_cache,
    _signature,
    extreme_scenario,
    rank_critical_edges,
)
from src.demo.flood import FloodZone
from src.roads.travel import travel_time
from src.roads.detour import DetourFinder, find_detour
from src.roads.simulator import (
    STATUSES,
    INACCESSIBLE_LABEL,
    STATUS_ISOLATED,
    _status,
    close_street_by_name,
    destination_isolation_labels,
    display_table,
    scenario_csv_bytes,
    simulate,
)
from src.routing import simulate_closure, travel_time as routing_travel_time
from src.demo.model import CONFUSION_MATRICES, get_model_metrics


def test_demo_graph_loads() -> None:
    graph = load_graph()
    assert graph.number_of_nodes() > 0
    assert all(graph.degree(node) > 0 for node in graph.nodes)


def test_close_n13_impacts_trips(demo_graph) -> None:
    graph = demo_graph
    villages = load_villages()
    nodes = snap_villages(graph, villages)
    destinations = snap_destinations(graph)
    closed = close_street_by_name(graph, "N13")
    assert closed
    simulation = simulate(graph, villages, closed_edges=closed, nodes=nodes, dest_nodes=destinations)
    assert simulation.indicators["villages_impactes"] > 0 or simulation.indicators["villages_isoles"] > 0


def test_close_fnideq_belyounech_isolates(demo_graph) -> None:
    graph = demo_graph
    villages = load_villages()
    nodes = snap_villages(graph, villages)
    destinations = snap_destinations(graph)
    closed = close_street_by_name(graph, "P4705")
    assert closed
    simulation = simulate(graph, villages, closed_edges=closed, nodes=nodes, dest_nodes=destinations)
    assert simulation.indicators["trajets_coupes"] > 0
    isolated = simulation.table.loc[
        simulation.table["statut"] == STATUS_ISOLATED, "village"
    ].unique()
    assert "Belyounech" in set(isolated)


def test_ranking_not_empty_and_sorted() -> None:
    graph = load_graph()
    villages = load_villages()
    ranking = rank_critical_edges(graph, villages)
    assert not ranking.empty
    assert ranking["trajets_coupes"].iloc[0] == ranking["trajets_coupes"].max()


def test_empty_cache_ignored() -> None:
    graph = load_graph()
    villages = load_villages()
    signature = _signature(graph, villages, {})
    # charge destinations par défaut via DESTINATIONS non passé -> utiliser signature avec DESTINATIONS
    from src.roads.graph import DESTINATIONS

    signature = _signature(graph, villages, DESTINATIONS)
    with tempfile.TemporaryDirectory() as tmpdir:
        cache_path = Path(tmpdir) / "ranking_cache.csv"
        cache_path.write_text("", encoding="utf-8")
        assert _read_cache(signature, cache_path) is None


def test_close_street_name_exact() -> None:
    graph = load_graph()
    troncons_n1 = close_street_by_name(graph, "N1")
    troncons_n13 = close_street_by_name(graph, "N13")
    # Aucun tronçon de N13 ne doit apparaître dans le résultat de "N1".
    noms_n13 = {edge for edge in troncons_n13}
    assert not (set(troncons_n1) & noms_n13)


def test_nearest_edge_none_beyond_max_distance() -> None:
    graph = load_graph()
    assert nearest_edge(graph, 0.0, 0.0, max_distance_km=0.1) is None


def test_model_metrics_consistent() -> None:
    metrics = get_model_metrics()
    for _, row in metrics.iterrows():
        method = row["Méthode"]
        matrix = CONFUSION_MATRICES[method]
        vp = matrix[0][0]
        fp = matrix[1][0]
        fn = matrix[0][1]
        precision = vp / (vp + fp)
        rappel = vp / (vp + fn)
        assert abs(row["Précision"] - round(precision, 2)) < 1e-9
        assert abs(row["Rappel"] - round(rappel, 2)) < 1e-9


def test_non_desservi_status() -> None:
    assert _status(None, 5.0) == "Non desservi"
    assert _status(5.0, None) == STATUS_ISOLATED


def test_simulate_optimized_matches_travel_time() -> None:
    graph = load_graph()
    villages = load_villages()
    nodes = snap_villages(graph, villages)
    destinations = snap_destinations(graph)
    closed = close_street_by_name(graph, "N13")
    simulation = simulate(graph, villages, closed_edges=closed, nodes=nodes, dest_nodes=destinations)
    working = remove_edges(graph, closed)
    for _, row in simulation.table.iterrows():
        origin = nodes[str(row["village"])]
        dest = destinations[str(row["destination"])]
        before, _ = travel_time(graph, origin, dest)
        after, _ = travel_time(working, origin, dest)
        expected_before = None if before is None else round(before, 1)
        expected_after = None if after is None else round(after, 1)
        expected_delta = None if before is None or after is None else round(after - before, 1)
        actual_before = row["temps_avant"]
        actual_after = row["temps_apres"]
        actual_delta = row["delta_t"]
        assert (pd.isna(actual_before) if expected_before is None else actual_before == expected_before)
        assert (pd.isna(actual_after) if expected_after is None else actual_after == expected_after)
        assert (pd.isna(actual_delta) if expected_delta is None else actual_delta == expected_delta)


def test_detour_found_after_n13(demo_graph) -> None:
    graph = demo_graph
    villages = load_villages()
    nodes = snap_villages(graph, villages)
    destinations = snap_destinations(graph)
    closed = close_street_by_name(graph, "N13")
    assert closed
    detour = DetourFinder(graph).find_detour(closed, nodes["Fnideq"], destinations["Tétouan"])
    assert detour.found
    assert detour.minutes is not None


def test_detour_absent_when_isolated(demo_graph) -> None:
    graph = demo_graph
    villages = load_villages()
    nodes = snap_villages(graph, villages)
    destinations = snap_destinations(graph)
    closed = close_street_by_name(graph, "P4705")
    detour = DetourFinder(graph).find_detour(closed, nodes["Belyounech"], destinations["Tétouan"])
    assert detour.found is False


def test_detour_does_not_modify_graph() -> None:
    graph = load_graph()
    before_edges = graph.number_of_edges()
    before_nodes = graph.number_of_nodes()
    closed = close_street_by_name(graph, "N13")
    _ = find_detour(graph, closed, 0, 1) if False else None
    from src.roads.graph import nearest_node

    origin = nearest_node(graph, 35.8490, -5.3570)
    dest = nearest_node(graph, 35.5730, -5.3720)
    DetourFinder(graph).find_detour(closed, origin, dest)
    assert graph.number_of_edges() == before_edges
    assert graph.number_of_nodes() == before_nodes


def test_routing_travel_time_closed_edges() -> None:
    graph = load_graph()
    villages = load_villages()
    nodes = snap_villages(graph, villages)
    destinations = snap_destinations(graph)
    closed = close_street_by_name(graph, "N13")
    minutes_closed, _ = routing_travel_time(
        graph, nodes["Fnideq"], destinations["Tétouan"], closed_edges=closed
    )
    minutes_open, _ = routing_travel_time(graph, nodes["Fnideq"], destinations["Tétouan"])
    assert minutes_closed is not None
    assert minutes_open is not None
    assert minutes_closed >= minutes_open


def test_close_street_by_name_ref() -> None:
    import networkx as nx

    graph = nx.MultiDiGraph()
    graph.add_node(1, x=0.0, y=0.0)
    graph.add_node(2, x=1.0, y=0.0)
    graph.add_edge(1, 2, key=0, name=None, ref="N99")
    graph.add_edge(2, 1, key=0, name=None, ref="N99")
    closed = close_street_by_name(graph, "N99")
    assert closed


def test_nearest_edge_curved_geometry() -> None:
    from shapely.geometry import LineString

    graph = nx.MultiDiGraph() if False else __import__("networkx").MultiDiGraph()
    graph.add_node(1, x=0.0, y=0.0)
    graph.add_node(2, x=10.0, y=0.0)
    geometry = LineString([(0.0, 0.0), (5.0, 5.0), (10.0, 0.0)])
    graph.add_edge(1, 2, key=0, geometry=geometry)
    # Point proche de la courbe (5,5), loin de la droite u-v (5,0).
    edge = nearest_edge(graph, 5.0, 5.0, max_distance_km=10.0)
    assert edge == (1, 2, 0)


def test_simulate_closure_matches_simulate() -> None:
    graph = load_graph()
    villages = load_villages()
    closed = close_street_by_name(graph, "N13")
    via_facade = simulate_closure(graph, villages, closed)
    via_moteur = simulate(graph, villages, None, closed)
    pd.testing.assert_frame_equal(via_facade.table, via_moteur.table)
    assert via_facade.indicators == via_moteur.indicators


def test_simulate_une_ligne_par_village_et_destination() -> None:
    graph = load_graph()
    villages = load_villages()
    closed = close_street_by_name(graph, "N13")
    simulation = simulate(graph, villages, closed_edges=closed)
    table = simulation.table

    assert not table.duplicated(subset=["village", "destination"]).any()
    assert len(table) == len(villages) * len(DESTINATIONS)
    assert set(table["statut"]) <= set(STATUSES)


def test_indicateurs_distinguent_les_destinations() -> None:
    graph = load_graph()
    villages = load_villages()
    ranking = rank_critical_edges(graph, villages)
    fermetures = extreme_scenario(ranking, n=3, mode=MODE_CRITICAL, graph=graph).edges
    simulation = simulate(graph, villages, closed_edges=fermetures)
    indicateurs = simulation.indicators
    detail = indicateurs["isoles_par_destination"]
    assert isinstance(detail, dict)
    assert set(detail) == set(DESTINATIONS)

    table = simulation.table
    for destination, nombre in detail.items():
        attendu = table.loc[
            (table["destination"] == destination)
            & (table["statut"] == STATUS_ISOLATED),
            "village",
        ].nunique()
        assert nombre == attendu

    au_moins_une = int(indicateurs["villages_isoles_au_moins_une"])
    toutes = int(indicateurs["villages_isoles_toutes"])
    assert toutes <= au_moins_une <= len(villages)
    assert max(detail.values()) <= au_moins_une <= sum(detail.values())
    assert int(indicateurs["trajets_coupes"]) == int(
        table["statut"].eq(STATUS_ISOLATED).sum()
    )


def test_affichage_et_export_remplacent_les_nan(demo_graph) -> None:
    graph = demo_graph
    villages = load_villages()
    closed = close_street_by_name(graph, "P4705")
    simulation = simulate(graph, villages, closed_edges=closed)

    # Le calcul garde des nombres : NaN signifie « trajet impossible ».
    assert simulation.table["temps_apres"].isna().any()
    assert pd.api.types.is_numeric_dtype(simulation.table["temps_apres"])

    affichage = display_table(simulation.table)
    assert not affichage.isna().any().any()
    assert INACCESSIBLE_LABEL in set(affichage["temps_apres"])

    texte = scenario_csv_bytes(simulation.table).decode("utf-8-sig")
    assert INACCESSIBLE_LABEL in texte
    assert "nan" not in texte.lower()


def test_scenario_risque_eleve_retient_les_troncons_exposes() -> None:
    graph = load_graph()
    villages = load_villages()
    ranking = rank_critical_edges(graph, villages)
    selection = extreme_scenario(ranking, mode=MODE_RISK, graph=graph)

    assert not selection.table.empty
    # Selon la couche de susceptibilité chargée, les tronçons à risque élevé
    # peuvent couvrir plus de 40 % du réseau : le mode bascule alors sur la
    # sélection de secours, qui garde les mêmes exclusions.
    if selection.fallback:
        assert float(selection.details["part_reseau"]) > MAX_NETWORK_SHARE
        assert "secours" in selection.explanation
        assert len(selection) == DEFAULT_FALLBACK_N
    else:
        assert set(selection.table["classe"]) <= HIGH_RISK_CLASSES
        assert float(selection.details["part_reseau"]) <= MAX_NETWORK_SHARE
    for row in selection.table.itertuples():
        data = graph.get_edge_data(row.u, row.v, row.key) or {}
        assert str(data.get("highway", "")).lower() not in RISK_MODE_EXCLUDED_TAGS
    assert str(len(selection)) in selection.explanation
    assert "risque" in selection.explanation.lower()


def test_scenario_risque_eleve_bascule_si_aucun_troncon() -> None:
    graph = load_graph()
    villages = load_villages()
    ranking = rank_critical_edges(graph, villages)
    # Zones hors du corridor : aucun tronçon n'atteint la classe « Élevé ».
    zones = [FloodZone("Zone lointaine", "Très élevé", 0.0, 0.0, 0.0)]

    selection = extreme_scenario(
        ranking, mode=MODE_RISK, graph=graph, susceptibility=zones
    )

    assert selection.fallback
    assert len(selection.table) == DEFAULT_FALLBACK_N
    assert "secours" in selection.explanation


def test_scenario_risque_eleve_bascule_au_dela_de_40_pourcent() -> None:
    graph = nx.MultiDiGraph()
    for node, (lat, lon) in enumerate([(35.60, -5.30), (35.61, -5.31), (35.62, -5.32)]):
        graph.add_node(node, y=lat, x=lon)
    for u, v, nom in ((0, 1, "S1"), (1, 0, "S1"), (1, 2, "S2"), (2, 1, "S2")):
        graph.add_edge(u, v, key=0, highway="secondary", name=nom, length=1000.0)
    zones = [FloodZone("Plaine", "Très élevé", 35.61, -5.31, 5.0)]

    selection = extreme_scenario(
        pd.DataFrame(),
        mode=MODE_RISK,
        graph=graph,
        susceptibility=zones,
        fallback_n=1,
    )

    assert selection.fallback
    assert len(selection.table) == 1
    assert "plus de 40 %" in selection.explanation


def test_scenario_critique_filtre_type_et_isolement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Vérifie le mécanisme d'exclusion par ``isole_tous`` en mode critique sur
    # un petit graphe : un pont isolant (clé 0-1) est écarté de la sélection.
    import src.roads.ranking as ranking_mod

    monkeypatch.setattr(ranking_mod, "EXCLURE_DESSERTE_DESTINATION", False)
    graph = _ligne(nombre=3)
    for node in range(2):
        graph.add_edge(node + 1, node, key=0, highway="secondary")
    villages = pd.DataFrame([{"nom": "Test", "lat": 35.540, "lon": -5.400}])
    ranking = rank_critical_edges(graph, villages, use_cache=False)
    assert bool(ranking.loc[ranking["u"].eq(0), "isole_tous"].any())

    selection = extreme_scenario(ranking, n=5, mode=MODE_CRITICAL, graph=graph)

    assert not selection.table["isole_tous"].any() if not selection.table.empty else True
    assert selection.details["ecartes_isolement"] >= 1
    assert "secondaires" in selection.explanation


def test_scenario_modes_invalides() -> None:
    graph = load_graph()
    with pytest.raises(ValueError):
        extreme_scenario(pd.DataFrame(), mode="inconnu", graph=graph)
    with pytest.raises(ValueError):
        extreme_scenario(pd.DataFrame(), mode=MODE_CRITICAL, graph=None)


def _aretes_du_port(graph: nx.MultiDiGraph) -> list[tuple[int, int, int]]:
    """Tronçons reliés au port de Tanger Med (ses deux accès)."""
    port = [
        node
        for node, data in graph.nodes(data=True)
        if str(data.get("nom", "")) == "Port de Tanger Med"
    ]
    assert port
    return [
        (u, v, key)
        for u, v, key in graph.edges(keys=True)
        if u in port or v in port
    ]


def test_isolement_du_port_sans_isolement_de_tetouan(demo_graph) -> None:
    """Fermer les deux accès du port coupe le port, pas Tétouan."""
    graph = demo_graph
    villages = load_villages()
    simulation = simulate(graph, villages, closed_edges=_aretes_du_port(graph))
    indicateurs = simulation.indicators
    detail = indicateurs["isoles_par_destination"]

    assert detail["Port de Tanger Med"] == len(villages)
    assert detail["Tétouan"] == 0
    assert detail["Hôpital de Tétouan"] == 0

    # Isolé d'une destination n'est pas isolé de toutes.
    assert int(indicateurs["villages_isoles_au_moins_une"]) == len(villages)
    assert int(indicateurs["villages_isoles_toutes"]) == 0

    lignes_port = simulation.table[
        simulation.table["destination"] == "Port de Tanger Med"
    ]
    assert len(lignes_port) == len(villages)
    assert lignes_port["statut"].eq(STATUS_ISOLATED).all()
    assert lignes_port["temps_apres"].isna().all()


def test_indicateurs_coherents_sur_le_graphe_de_demonstration(demo_graph) -> None:
    """Isolés de toutes ≤ isolés d'au moins une ≤ impactés ≤ villages."""
    graph = demo_graph
    villages = load_villages()
    ranking = rank_critical_edges(graph, villages)
    fermetures = extreme_scenario(ranking, n=3, mode=MODE_CRITICAL, graph=graph).edges
    indicateurs = simulate(graph, villages, closed_edges=fermetures).indicators

    toutes = int(indicateurs["villages_isoles_toutes"])
    au_moins_une = int(indicateurs["villages_isoles_au_moins_une"])
    impactes = int(indicateurs["villages_impactes"])
    allonges = int(indicateurs["villages_allonges"])
    detail = indicateurs["isoles_par_destination"]

    assert toutes <= au_moins_une <= impactes <= len(villages)
    assert allonges <= impactes
    assert set(detail) == set(DESTINATIONS)
    assert max(detail.values()) <= au_moins_une <= sum(detail.values())


def test_mode_risque_eleve_sur_le_graphe_de_demonstration(demo_graph) -> None:
    """Mode A : sélection plausible et impact partiel sur la démonstration."""
    graph = demo_graph
    villages = load_villages()
    ranking = rank_critical_edges(graph, villages)

    selection = extreme_scenario(ranking, mode=MODE_RISK, graph=graph)

    assert not selection.table.empty
    # Même règle que sur le graphe réel : bascule de secours si la couche de
    # susceptibilité classe plus de 40 % des tronçons en risque élevé.
    if selection.fallback:
        assert float(selection.details["part_reseau"]) > MAX_NETWORK_SHARE
        assert "secours" in selection.explanation
        assert len(selection) == DEFAULT_FALLBACK_N
    else:
        assert set(selection.table["classe"]) <= HIGH_RISK_CLASSES
    for row in selection.table.itertuples():
        data = graph.get_edge_data(row.u, row.v, row.key) or {}
        assert str(data.get("highway", "")).lower() not in RISK_MODE_EXCLUDED_TAGS

    scenario = simulate(graph, villages, closed_edges=selection.edges)
    assert int(scenario.indicators["villages_impactes"]) > 0
    # Le scénario ne doit pas isoler tous les villages de toutes les destinations.
    assert int(scenario.indicators["villages_isoles_toutes"]) < len(villages)


def test_mode_critique_sur_le_graphe_de_demonstration(demo_graph) -> None:
    """Mode B : sélection filtrée et impact partiel sur la démonstration."""
    graph = demo_graph
    villages = load_villages()
    ranking = rank_critical_edges(graph, villages)

    selection = extreme_scenario(ranking, n=3, mode=MODE_CRITICAL, graph=graph)

    assert not selection.table.empty
    assert len(selection.table) <= 3
    assert not selection.table["isole_tous"].any()
    for row in selection.table.itertuples():
        data = graph.get_edge_data(row.u, row.v, row.key) or {}
        tag = str(data.get("highway", "")).split(";")[0].strip().lower()
        pont = str(data.get("bridge", "")).strip().lower() not in {"", "no", "false", "0"}
        assert tag not in SCENARIO_EXCLUDED_TAGS
        assert tag in CRITICAL_MODE_KEPT_TAGS or pont

    scenario = simulate(graph, villages, closed_edges=selection.edges)
    assert int(scenario.indicators["villages_impactes"]) > 0
    assert int(scenario.indicators["villages_isoles_toutes"]) < len(villages)
    assert "secondaires" in selection.explanation


def _ligne(highway: str = "secondary", nombre: int = 10) -> nx.MultiDiGraph:
    """Petit graphe en ligne : un nœud tous les ~200 m."""
    graph = nx.MultiDiGraph()
    for node in range(nombre):
        graph.add_node(
            node, y=35.540 + node * 0.002, x=-5.400 + node * 0.002
        )
    for node in range(nombre - 1):
        graph.add_edge(node, node + 1, key=0, highway=highway)
    return graph


def test_scenario_risque_ecarte_un_troncon_qui_isole_tous_les_villages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Ce test vérifie le mécanisme d'exclusion par ``isole_tous`` dans le mode
    # risque : on désactive l'exclusion des ponts triviaux pour que le pont
    # isolant reste dans le classement.
    import src.roads.ranking as ranking_mod

    monkeypatch.setattr(ranking_mod, "EXCLURE_DESSERTE_DESTINATION", False)
    graph = _ligne(nombre=3)
    for node in range(2):
        graph.add_edge(node + 1, node, key=0, highway="secondary")
    villages = pd.DataFrame([{"nom": "Test", "lat": 35.540, "lon": -5.400}])
    ranking = rank_critical_edges(graph, villages, use_cache=False)
    assert bool(ranking.loc[ranking["u"].eq(0), "isole_tous"].any())

    selection = extreme_scenario(
        ranking,
        mode=MODE_RISK,
        graph=graph,
        risk_scores={(0, 1, 0): 100.0, (1, 0, 0): 100.0, (1, 2, 0): 100.0},
    )

    edges = {(int(row.u), int(row.v)) for row in selection.table.itertuples()}
    assert not edges & {(0, 1), (1, 0)}
    assert selection.details["ecartes_isolement"] >= 1


def test_scenario_critique_exclut_un_pont_autoroute() -> None:
    graph = _ligne(highway="motorway", nombre=2)
    ranking = pd.DataFrame(
        [{"u": 0, "v": 1, "key": 0, "isole_tous": False}]
    )

    selection = extreme_scenario(ranking, n=1, mode=MODE_CRITICAL, graph=graph)

    assert selection.table.empty
    assert selection.details["ecartes_type"] == 1


def test_scenario_critique_plafonne_la_part_du_reseau() -> None:
    graph = _ligne(nombre=10)
    ranking = pd.DataFrame(
        [{"u": node, "v": node + 1, "key": 0, "isole_tous": False} for node in range(9)]
    )

    selection = extreme_scenario(ranking, n=9, mode=MODE_CRITICAL, graph=graph)

    assert len(selection.table) == 3
    assert "plafond" in selection.explanation.lower()


def test_scenario_sans_troncon_eligible() -> None:
    """Aucun tronçon du classement ne répond aux critères du mode B."""
    graph = nx.MultiDiGraph()
    graph.add_node(0, y=35.60, x=-5.30)
    graph.add_node(1, y=35.61, x=-5.31)
    graph.add_edge(0, 1, key=0, highway="motorway", name="A1", length=1000.0)
    ranking = pd.DataFrame(
        [
            {
                "u": 0,
                "v": 1,
                "key": 0,
                "nom": "A1",
                "troncon": "A1 (0–1)",
                "allongement_total": 4.0,
                "trajets_coupes": 0,
                "villages_touches": 2,
                "isole_tous": False,
            }
        ]
    )

    selection = extreme_scenario(ranking, mode=MODE_CRITICAL, graph=graph)
    assert selection.table.empty
    assert selection.edges == []
    assert "aucun tronçon" in selection.explanation.lower()

    vide = extreme_scenario(pd.DataFrame(), mode=MODE_CRITICAL, graph=graph)
    assert vide.table.empty
    assert vide.edges == []


def test_tableaux_affiches_sans_nan(demo_graph) -> None:
    """Les tableaux affichés et l'export ne montrent jamais de NaN."""
    graph = demo_graph
    villages = load_villages()
    simulation = simulate(graph, villages, closed_edges=_aretes_du_port(graph))

    affichage = display_table(simulation.table)
    assert not affichage.isna().any().any()
    assert INACCESSIBLE_LABEL in set(affichage["temps_apres"])
    assert "nan" not in affichage.to_csv(index=False).lower()

    texte = scenario_csv_bytes(simulation.table).decode("utf-8-sig")
    assert INACCESSIBLE_LABEL in texte
    assert "nan" not in texte.lower()


def test_libelles_par_destination() -> None:
    labels = destination_isolation_labels(
        {
            "isoles_par_destination": {
                "Tétouan": 2,
                "Port de Tanger Med": 0,
                "Hôpital de Tétouan": 7,
            }
        }
    )
    assert labels == [
        "Isolés de Tétouan : 2",
        "Isolés du port de Tanger Med : 0",
        "Isolés de l'hôpital de Tétouan : 7",
    ]
