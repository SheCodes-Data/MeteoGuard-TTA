"""Tests sur un échantillon de 99 tronçons du vrai graphe OSM.

``tests/data/echantillon_troncons_reels.csv`` reprend les tags tels qu'OSMnx
les enregistre dans le graphe : références RN16 / A7 / RN2, noms bilingues
latin/arabe, listes séparées par « | », noms vides et types ``*_link``.
L'échantillon sert uniquement de jeu d'essai : il ne permet pas de
reconstituer le graphe complet.
"""

from __future__ import annotations

from pathlib import Path

import networkx as nx
import pandas as pd
import pytest

from src.roads.graph import canonical, edge_label, highway_label, short_labels
from src.roads.simulator import close_street_by_name, street_names
from src.roads.speeds import DEFAULT_SPEED_KMH, SPEEDS_KMH, add_travel_times, speed_for

ECHANTILLON = (
    Path(__file__).resolve().parent / "data" / "echantillon_troncons_reels.csv"
)
COLONNES = [
    "u",
    "v",
    "key",
    "highway",
    "ref",
    "name",
    "longueur_m",
    "maxspeed",
    "oneway",
    "bridge",
]


@pytest.fixture(scope="module")
def echantillon() -> pd.DataFrame:
    """Échantillon brut, sans conversion des cases vides en NaN."""
    table = pd.read_csv(ECHANTILLON, dtype=str, keep_default_na=False)
    for column in ("u", "v", "key"):
        table[column] = table[column].astype(int)
    table["longueur_m"] = table["longueur_m"].astype(float)
    return table


@pytest.fixture(scope="module")
def graph(echantillon: pd.DataFrame) -> nx.MultiDiGraph:
    """Graphe minimal construit à partir des lignes de l'échantillon."""
    graph = nx.MultiDiGraph(name="Échantillon OSM réel")
    for row in echantillon.itertuples(index=False):
        for node in (row.u, row.v):
            if node not in graph:
                graph.add_node(node)
        graph.add_edge(
            row.u,
            row.v,
            key=row.key,
            highway=row.highway,
            ref=row.ref,
            name=row.name,
            length=row.longueur_m,
            maxspeed=row.maxspeed,
            oneway=row.oneway,
            bridge=row.bridge,
        )
    return graph


def _edge(row) -> tuple[int, int, int]:
    return (int(row.u), int(row.v), int(row.key))


def test_echantillon_complet_et_sans_doublon(echantillon: pd.DataFrame) -> None:
    assert len(echantillon) == 99
    assert list(echantillon.columns) == COLONNES
    assert not echantillon.duplicated(["u", "v", "key"]).any()
    assert (echantillon["longueur_m"] > 0).all()
    assert echantillon["highway"].str.strip().ne("").all()


def test_references_des_axes_reels(echantillon: pd.DataFrame) -> None:
    """Les axes du terrain sont RN16, A7 et RN2 ; aucune référence N13."""
    references = set(echantillon["ref"].str.strip())
    assert {"RN16", "A7", "RN2"} <= references
    assert "N13" not in references
    texte = echantillon.apply(lambda row: " ".join(row.astype(str)), axis=1)
    assert not texte.str.contains("N13").any()


def test_edge_label_utilise_la_reference_quand_le_nom_est_vide(
    graph: nx.MultiDiGraph, echantillon: pd.DataFrame
) -> None:
    """Un nom vide ne doit pas faire perdre la référence de l'axe."""
    lignes = echantillon[
        echantillon["name"].str.strip().eq("") & echantillon["ref"].str.strip().ne("")
    ]
    assert len(lignes) == 19
    for row in lignes.itertuples(index=False):
        edge = _edge(row)
        assert edge_label(graph, edge) == f"{row.ref.strip()} ({edge[0]}–{edge[1]})"


def test_edge_label_type_et_identifiant_sans_nom_ni_reference(
    graph: nx.MultiDiGraph, echantillon: pd.DataFrame
) -> None:
    """Sans nom ni référence : type de route lisible + identifiant du tronçon."""
    lignes = echantillon[
        echantillon["name"].str.strip().eq("") & echantillon["ref"].str.strip().eq("")
    ]
    assert not lignes.empty
    for row in lignes.itertuples(index=False):
        edge = _edge(row)
        attendu = f"{highway_label(row.highway)} {edge[0]}–{edge[1]}"
        assert edge_label(graph, edge) == attendu


def test_edge_label_decompose_les_listes_de_noms(graph: nx.MultiDiGraph) -> None:
    """« Rue E|Rue D » devient « Rue E / Rue D », sans barre verticale."""
    label = edge_label(graph, (1534873513, 1591177879, 0))
    assert label == "Rue E / Rue D (1534873513–1591177879)"
    assert "|" not in label


def test_edge_label_dedoublonne_les_noms_repete(graph: nx.MultiDiGraph) -> None:
    """Bilingue puis répété en latin : un seul libellé court est conservé."""
    label = edge_label(graph, (492233648, 1014728232, 0))
    partie = label.rsplit(" (", 1)[0]
    morceaux = [morceau.strip() for morceau in partie.split(" / ")]
    assert morceaux == ["Autoroute Tétouan - Fnideq"]


def test_edge_label_reduit_un_nom_bilingue_a_sa_partie_latine(
    graph: nx.MultiDiGraph,
) -> None:
    label = edge_label(graph, (6838441996, 1669476750, 0))
    assert label == "Avenue 9 Avril (6838441996–1669476750)"
    assert "شارع" not in label


def test_edge_label_arabe_seul_replie_sur_reference_puis_sur_type() -> None:
    graph = nx.MultiDiGraph()
    graph.add_node(1)
    graph.add_node(2)
    graph.add_node(3)
    graph.add_edge(1, 2, key=0, highway="primary", name="شارع النيجر", ref="RN2")
    graph.add_edge(2, 3, key=0, highway="tertiary", name="شارع النيجر")

    assert edge_label(graph, (1, 2, 0)) == "RN2 (1–2)"
    assert edge_label(graph, (2, 3, 0)) == "Route locale 2–3"


def test_edge_label_de_tout_l_echantillon(
    graph: nx.MultiDiGraph, echantillon: pd.DataFrame
) -> None:
    for row in echantillon.itertuples(index=False):
        label = edge_label(graph, _edge(row))
        assert "|" not in label
        assert "  " not in label
        assert not any("\u0600" <= caractere <= "\u06ff" for caractere in label)
        if short_labels(row.name) or short_labels(row.ref):
            assert label.endswith(f"({row.u}–{row.v})")
        else:
            # Nom arabe seul ou absent : type de route + identifiant.
            assert label == f"{highway_label(row.highway)} {row.u}–{row.v}"


def test_vitesses_estimees_par_type_sur_les_tags_reels(
    graph: nx.MultiDiGraph, echantillon: pd.DataFrame
) -> None:
    add_travel_times(graph)
    for row in echantillon.itertuples(index=False):
        data = graph.get_edge_data(row.u, row.v, row.key)
        assert data["speed_kmh"] == speed_for(row.highway)
        assert data["speed_kmh"] > 0
        attendu = (row.longueur_m / 1000.0) / data["speed_kmh"] * 60.0
        assert data["travel_time"] == pytest.approx(attendu)


def test_maxspeed_ne_change_pas_la_vitesse_estimee(graph: nx.MultiDiGraph) -> None:
    """Les listes ``maxspeed`` réelles ne perturbent pas l'estimation par type."""
    add_travel_times(graph)
    data = graph.get_edge_data(492233648, 1014728232, 0)
    assert data["maxspeed"] == "60|80|120|40"
    assert data["speed_kmh"] == SPEEDS_KMH["motorway"]


def test_speed_for_types_reels_et_valeurs_multiples() -> None:
    for highway in (
        "motorway",
        "motorway_link",
        "trunk",
        "primary",
        "secondary_link",
        "tertiary",
        "residential",
        "living_street",
        "busway",
        "unclassified",
        "tertiary_link|tertiary",
    ):
        assert speed_for(highway) > 0
    assert speed_for("motorway") == SPEEDS_KMH["motorway"]
    assert speed_for("trunk") == SPEEDS_KMH["trunk"]
    # Tag en liste : la valeur la plus rapide l'emporte, bretelle comprise.
    assert speed_for("tertiary_link|tertiary") == SPEEDS_KMH["tertiary"]
    assert speed_for("tertiary") == SPEEDS_KMH["tertiary"]
    assert speed_for("type_inconnu") == DEFAULT_SPEED_KMH


def test_axes_detectes_par_reference(
    graph: nx.MultiDiGraph, echantillon: pd.DataFrame
) -> None:
    for reference in ("RN16", "A7", "RN2"):
        attendus = {
            canonical(_edge(row))
            for row in echantillon.itertuples(index=False)
            if row.ref.strip() == reference
        }
        assert attendus
        assert set(close_street_by_name(graph, reference)) == attendus
        assert set(close_street_by_name(graph, reference.lower())) == attendus

    # Le vrai réseau ne porte pas de N13 : la fermeture ne trouve rien.
    assert close_street_by_name(graph, "N13") == []


def test_axes_detectes_dans_une_liste_de_noms(graph: nx.MultiDiGraph) -> None:
    """Un nom placé après « | » reste un axe fermable."""
    trouves = close_street_by_name(graph, "Avenue Abdellah Al Fakhar")
    assert set(trouves) == {canonical((2612605748, 6386925536, 0))}


def test_axes_fermables_par_libelle_court(
    graph: nx.MultiDiGraph, echantillon: pd.DataFrame
) -> None:
    """La liste des axes affiche le libellé court et le ferme correctement."""
    trouves = close_street_by_name(graph, "Avenue 9 Avril")
    attendus = {
        canonical(_edge(row))
        for row in echantillon.itertuples(index=False)
        if "Avenue 9 Avril" in short_labels(row.name)
    }
    assert attendus
    assert set(trouves) == attendus


def test_street_names_decompose_les_listes(graph: nx.MultiDiGraph) -> None:
    noms = street_names(graph)
    assert "Rue E" in noms and "Rue D" in noms
    assert "Avenue Abdellah Al Fakhar" in noms
    assert "Avenue 9 Avril" in noms
    assert "RN16" in noms
    assert not any("|" in nom for nom in noms)
    assert not any(
        "\u0600" <= caractere <= "\u06ff" for nom in noms for caractere in nom
    )
    assert noms == sorted(noms)
