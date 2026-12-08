"""RoadWatch Simulator : impact d'une fermeture sur l'accès des villages.

Chaque village est rattaché à son nœud routier le plus proche, puis comparé à
trois destinations de référence : Tétouan, le port de Tanger Med et l'hôpital
de Tétouan. Le tableau de résultat garde une ligne par village et par
destination : un village peut ainsi être isolé de l'hôpital tout en gardant
l'accès à Tétouan, ce qu'un statut unique par village ne montrerait pas.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Iterable, Mapping

import networkx as nx
import pandas as pd

from .graph import (
    EdgeKey,
    canonical,
    ensure_travel_times,
    remove_edges,
    short_labels,
    snap_destinations,
    snap_villages,
    tag_values,
)
from .travel import travel_time

#: Statuts possibles d'une ligne de simulation (un village, une destination).
STATUS_UNCHANGED: str = "Inchangé"
STATUS_LONGER: str = "Allongé"
STATUS_ISOLATED: str = "Isolé de cette destination"
STATUS_UNSERVED: str = "Non desservi"

STATUSES: tuple[str, ...] = (
    STATUS_UNCHANGED,
    STATUS_LONGER,
    STATUS_ISOLATED,
    STATUS_UNSERVED,
)

#: Libellés d'un statut ramené au village entier (plusieurs destinations).
STATUS_LABELS: dict[str, str] = {
    STATUS_UNCHANGED: "Inchangé",
    STATUS_LONGER: "Allongé",
    STATUS_ISOLATED: "Isolé d'au moins une destination",
    STATUS_UNSERVED: "Non desservi",
}

#: Texte affiché à la place d'un temps de trajet impossible.
INACCESSIBLE_LABEL: str = "Inaccessible"
#: Texte affiché à la place d'un écart non calculable (trajet coupé).
NO_GAP_LABEL: str = "—"

#: En dessous de ce seuil (minutes), un écart est considéré comme nul.
DELTA_TOLERANCE_MIN: float = 0.05

#: Colonnes du tableau de simulation, dans l'ordre du calcul.
TABLE_COLUMNS: tuple[str, ...] = (
    "village",
    "destination",
    "temps_avant",
    "temps_apres",
    "delta_t",
    "statut",
)

#: Voyelles qui provoquent l'élision « d'… » dans les libellés français.
_ELIDED_ONSETS: tuple[str, ...] = (
    "a",
    "e",
    "i",
    "o",
    "u",
    "é",
    "è",
    "ê",
    "â",
    "î",
    "ô",
    "û",
)


@dataclass(frozen=True)
class Simulation:
    """Résultat complet d'une simulation de fermeture."""

    table: pd.DataFrame
    indicators: dict[str, object]
    closed_edges: list[EdgeKey]


def destination_phrase(destination: str) -> str:
    """Groupe prépositionnel français d'une destination.

    « de Tétouan », « du port de Tanger Med », « de l'hôpital de Tétouan » :
    les libellés restent grammaticaux quelles que soient les destinations
    configurées dans ``src/roads/graph.py``.
    """
    nom = str(destination).strip()
    if not nom:
        return ""
    debut = nom.casefold()
    # Nom commun : il passe en minuscule après la préposition ; un nom propre
    # (« Tétouan », « Aïn Lahsan ») garde sa majuscule.
    minuscule = nom[0].lower() + nom[1:]
    if debut.startswith("port "):
        return f"du {minuscule}"
    if debut.startswith(("hôpital", "hopital")):
        return f"de l'{minuscule}"
    if debut.startswith(_ELIDED_ONSETS):
        return f"d'{nom}"
    return f"de {nom}"


def _status(before: float | None, after: float | None) -> str:
    """Statut d'un trajet : destination inaccessible, allongée ou inchangée."""
    if before is None:
        return STATUS_UNSERVED
    if after is None:
        return STATUS_ISOLATED
    if after - before > DELTA_TOLERANCE_MIN:
        return STATUS_LONGER
    return STATUS_UNCHANGED


def _closed_segments(closed_edges: Iterable[EdgeKey]) -> int:
    """Nombre de tronçons distincts fermés (les deux sens comptent une fois)."""
    return len({canonical(edge) for edge in closed_edges})


def _indicators(table: pd.DataFrame, closed_edges: list[EdgeKey]) -> dict[str, object]:
    """Indicateurs affichés sous le tableau de simulation.

    Un village isolé de l'hôpital n'est pas dans la même situation qu'un
    village isolé de toutes les destinations : les deux comptes sont donc
    séparés, avec le détail des villages isolés pour chaque destination.
    """
    statuts = table["statut"]
    isole = statuts.eq(STATUS_ISOLATED)
    allonge = statuts.eq(STATUS_LONGER)

    villages_isoles = set(table.loc[isole, "village"])
    villages_allonges = set(table.loc[allonge, "village"])
    villages_isoles_partout = [
        str(village)
        for village, statuts_village in table.groupby("village", sort=False)["statut"]
        if len(statuts_village) > 0 and statuts_village.eq(STATUS_ISOLATED).all()
    ]

    isoles_par_destination = {
        str(destination): int(
            groupe.loc[groupe["statut"].eq(STATUS_ISOLATED), "village"].nunique()
        )
        for destination, groupe in table.groupby("destination", sort=False)
    }

    deltas = pd.to_numeric(table["delta_t"], errors="coerce")
    return {
        "troncons_fermes": float(_closed_segments(closed_edges)),
        "villages_impactes": float(len(villages_isoles | villages_allonges)),
        "villages_allonges": float(len(villages_allonges)),
        # Isolé d'au moins une destination.
        "villages_isoles": float(len(villages_isoles)),
        "villages_isoles_au_moins_une": float(len(villages_isoles)),
        # Isolé de toutes les destinations suivies.
        "villages_isoles_toutes": float(len(villages_isoles_partout)),
        "trajets_coupes": float(isole.sum()),
        "allongement_max": float(deltas.max()) if deltas.notna().any() else 0.0,
        "isoles_par_destination": isoles_par_destination,
    }


def destination_isolation_labels(indicators: Mapping[str, object]) -> list[str]:
    """Libellés « Isolés de Tétouan : 3 », un par destination.

    Les destinations sans village isolé sont conservées avec le compte zéro :
    le lecteur voit d'un coup d'œil de quoi les villages sont — ou ne sont
    pas — coupés.
    """
    detail = indicators.get("isoles_par_destination")
    if not isinstance(detail, Mapping):
        return []
    return [
        f"Isolés {destination_phrase(destination)} : {int(nombre)}"
        for destination, nombre in detail.items()
    ]


def merge_closed(existing: Iterable[EdgeKey], extra: Iterable[EdgeKey]) -> list[EdgeKey]:
    """Fusionne deux ensembles de tronçons fermés, sans doublon de sens."""
    merged: dict[EdgeKey, None] = {}
    for edge in list(existing) + list(extra):
        merged.setdefault(canonical(edge), None)
    return list(merged)


def simulate(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    destinations: Mapping[str, tuple[float, float]] | None = None,
    closed_edges: Iterable[EdgeKey] = (),
    *,
    nodes: Mapping[str, int] | None = None,
    dest_nodes: Mapping[str, int] | None = None,
    baseline: Mapping[tuple[str, str], float | None] | None = None,
) -> Simulation:
    """Compare les temps de trajet avant et après fermeture de tronçons.

    ``nodes`` et ``dest_nodes`` permettent de réutiliser un rattachement déjà
    calculé (utile au classement des tronçons critiques).

    Renvoie un tableau ``village, destination, temps_avant, temps_apres,
    delta_t, statut`` — une ligne par village et par destination — et les
    indicateurs associés. Les temps restent numériques (``NaN`` quand le
    trajet est impossible) ; ``display_table`` en donne la version lisible.
    """
    graph = ensure_travel_times(graph)
    closed = [
        edge
        for edge in closed_edges
        if graph.has_edge(*edge) or graph.has_edge(edge[1], edge[0], edge[2])
    ]
    working = remove_edges(graph, closed)
    village_map = nodes or snap_villages(graph, villages)
    dest_map = dest_nodes or snap_destinations(graph, destinations)

    # Temps avant : soit fournis par ``baseline``, soit calculés en un seul
    # Dijkstra par destination sur le graphe inversé.
    before_by_dest: dict[str, dict[int, float]] | None = None
    if baseline is None:
        before_by_dest = {}
        reversed_graph = graph.reverse(copy=False)
        for dest_name, dest in dest_map.items():
            if dest in reversed_graph:
                before_by_dest[dest_name] = nx.single_source_dijkstra_path_length(
                    reversed_graph, dest, weight="travel_time"
                )
            else:
                before_by_dest[dest_name] = {}

    # Temps après : un seul Dijkstra par destination sur le graphe inversé.
    reversed_working = working.reverse(copy=False)
    after_by_dest: dict[str, dict[int, float]] = {}
    for dest_name, dest in dest_map.items():
        if dest in reversed_working:
            after_by_dest[dest_name] = nx.single_source_dijkstra_path_length(
                reversed_working, dest, weight="travel_time"
            )
        else:
            after_by_dest[dest_name] = {}

    rows: list[dict[str, object]] = []
    for village_name, origin in village_map.items():
        for dest_name, dest in dest_map.items():
            if baseline is not None and (village_name, dest_name) in baseline:
                before = baseline[(village_name, dest_name)]
            elif baseline is not None:
                before, _ = travel_time(graph, origin, dest)
            else:
                assert before_by_dest is not None
                distance = before_by_dest[dest_name].get(origin)
                before = None if distance is None else float(distance)

            distance_after = after_by_dest[dest_name].get(origin)
            after = None if distance_after is None else float(distance_after)
            delta = None if before is None or after is None else round(after - before, 1)
            rows.append(
                {
                    "village": village_name,
                    "destination": dest_name,
                    "temps_avant": None if before is None else round(before, 1),
                    "temps_apres": None if after is None else round(after, 1),
                    "delta_t": delta,
                    "statut": _status(before, after),
                }
            )

    table = pd.DataFrame(rows, columns=list(TABLE_COLUMNS))
    return Simulation(table=table, indicators=_indicators(table, closed), closed_edges=closed)


def _format_minutes(value: object, *, signed: bool = False) -> str:
    """Formate un nombre de minutes en français (virgule décimale)."""
    try:
        nombre = float(value)
    except (TypeError, ValueError):
        return str(value)
    texte = f"{nombre:+.1f}" if signed else f"{nombre:.1f}"
    return texte.replace(".", ",")


def display_table(table: pd.DataFrame) -> pd.DataFrame:
    """Copie du tableau prête à l'affichage : plus aucun ``NaN`` visible.

    Les colonnes numériques du calcul ne sont pas touchées : cette copie sert
    uniquement aux tableaux Streamlit et aux exports, où un trajet impossible
    est écrit « Inaccessible » et un écart non calculable « — ».
    """
    affichage = table.copy()
    for colonne in ("temps_avant", "temps_apres"):
        affichage[colonne] = [
            INACCESSIBLE_LABEL if pd.isna(valeur) else _format_minutes(valeur)
            for valeur in affichage[colonne]
        ]
    affichage["delta_t"] = [
        NO_GAP_LABEL if pd.isna(valeur) else _format_minutes(valeur, signed=True)
        for valeur in affichage["delta_t"]
    ]
    return affichage


def scenario_csv_bytes(table: pd.DataFrame) -> bytes:
    """Export CSV d'un scénario : textes lisibles, aucune valeur ``NaN``."""
    return display_table(table).to_csv(index=False).encode("utf-8-sig")


#: Gravité des statuts, pour colorer un village sur la carte.
STATUS_PRIORITY: dict[str, int] = {
    STATUS_UNCHANGED: 0,
    STATUS_UNSERVED: 0,
    STATUS_LONGER: 1,
    STATUS_ISOLATED: 2,
}


def village_statuses(simulation: Simulation) -> dict[str, str]:
    """Statut le plus grave de chaque village, sur l'ensemble des destinations."""
    statuts: dict[str, str] = {}
    for village, groupe in simulation.table.groupby("village", sort=False):
        statuts[str(village)] = max(
            groupe["statut"], key=lambda statut: STATUS_PRIORITY.get(statut, 0)
        )
    return statuts


def village_destination_statuses(simulation: Simulation) -> dict[str, dict[str, str]]:
    """Statut lisible de chaque village pour chaque destination.

    Renvoie ``{village: {destination: libellé}}``, les libellés étant ceux
    affichés dans les infobulles de la carte RoadWatch.
    """
    detail: dict[str, dict[str, str]] = {}
    for row in simulation.table.itertuples(index=False):
        statut = str(row.statut)
        detail.setdefault(str(row.village), {})[str(row.destination)] = STATUS_LABELS.get(
            statut, statut
        )
    return detail


def _edge_names(data: Mapping[str, object]) -> list[str]:
    """Extrait les noms et références bruts d'une arête (name puis ref OSM)."""
    names: list[str] = []
    for field in ("name", "ref"):
        raw = data.get(field)
        if raw is None:
            continue
        values = raw if isinstance(raw, (list, tuple, set)) else [raw]
        for value in values:
            # OSMnx sépare les valeurs multiples par « | », OSM par « ; ».
            names.extend(part.strip() for part in str(value).replace("|", ";").split(";"))
    return [name for name in names if name]


def close_street_by_name(
    graph: nx.MultiDiGraph, name: str | list[str] | None
) -> list[EdgeKey]:
    """Renvoie tous les tronçons portant ce nom (fermeture d'un axe entier).

    ``name`` accepte un texte ou une liste de textes. Le graphe n'est pas
    modifié : la liste renvoyée alimente ``simulate``, ``find_detour`` ou
    ``remove_edges``. La recherche est insensible à la casse.
    """
    needles = [name] if isinstance(name, str) else list(name or [])
    needles = [needle.strip().casefold() for needle in needles if needle and needle.strip()]
    if not needles:
        return []

    matches: dict[EdgeKey, None] = {}
    for u, v, key, data in graph.edges(keys=True, data=True):
        edge_names = [candidate.casefold() for candidate in _edge_names(data)]
        # Les listes de RoadWatch affichent le libellé court : la fermeture doit
        # aussi accepter cette forme (« Avenue 9 Avril » pour un nom bilingue).
        for field in ("name", "ref"):
            edge_names.extend(
                label.casefold() for label in short_labels(data.get(field))
            )
        if any(needle == candidate for needle in needles for candidate in edge_names):
            matches.setdefault(canonical((u, v, key)), None)
    return list(matches)


#: Catégories d'axes proposées à la fermeture, du plus structurant au moins.
AXIS_CATEGORIES: Final[tuple[str, ...]] = (
    "Autoroute",
    "Nationale",
    "Régionale",
    "Secondaire",
    "Tertiaire",
)

#: Catégories affichées par défaut : les axes principaux seulement.
MAIN_AXIS_CATEGORIES: Final[tuple[str, ...]] = (
    "Autoroute",
    "Nationale",
    "Régionale",
    "Secondaire",
)

#: Références OSM et catégorie correspondante (A7, RN16, N-352, RP4613, RR401).
_REF_CATEGORIES: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (re.compile(r"^A-?\d", re.IGNORECASE), "Autoroute"),
    (re.compile(r"^(?:RN|N)-?\d", re.IGNORECASE), "Nationale"),
    (re.compile(r"^(?:RP|RR|R)-?\d", re.IGNORECASE), "Régionale"),
)

#: Classement indicatif par type de route, quand aucune référence n'existe.
_HIGHWAY_CATEGORIES: Final[dict[str, str]] = {
    "motorway": "Autoroute",
    "motorway_link": "Autoroute",
    "trunk": "Nationale",
    "trunk_link": "Nationale",
    "primary": "Régionale",
    "primary_link": "Régionale",
    "secondary": "Secondaire",
    "secondary_link": "Secondaire",
    "tertiary": "Tertiaire",
    "tertiary_link": "Tertiaire",
}

#: Une valeur de tag qui ressemble à une référence d'axe (N13, A2, RN16…).
_AXIS_REFERENCE: Final[re.Pattern[str]] = re.compile(
    r"^[A-Za-z]{1,2}-?\d+[A-Za-z]?$"
)


def _axis_category(data: Mapping[str, object]) -> str | None:
    """Catégorie indicative d'un axe : référence OSM d'abord, type ensuite."""
    for field in ("ref", "name"):
        for value in tag_values(data.get(field)):
            label = value.strip()
            if not _AXIS_REFERENCE.match(label):
                continue
            for motif, categorie in _REF_CATEGORIES:
                if motif.match(label):
                    return categorie
    for value in tag_values(data.get("highway")):
        categorie = _HIGHWAY_CATEGORIES.get(value.lower())
        if categorie is not None:
            return categorie
    return None


def _axis_label(data: Mapping[str, object]) -> str:
    """Libellé court d'un axe : partie latine du nom, sinon sa référence."""
    labels = short_labels(data.get("name")) or short_labels(data.get("ref"))
    return " / ".join(labels)


def street_axes(
    graph: nx.MultiDiGraph, categories: Iterable[str] | None = None
) -> list[str]:
    """Libellés courts des axes à fermer, filtrés par catégorie.

    ``categories=None`` garde toutes les catégories ; RoadWatch passe par
    défaut les axes principaux (``MAIN_AXIS_CATEGORIES``) pour ne pas proposer
    des centaines de rues résidentielles. Un axe garde sa catégorie la plus
    structurante quand plusieurs tronçons le portent.
    """
    autorisees = set(categories) if categories is not None else set(AXIS_CATEGORIES)
    priorite = {categorie: rang for rang, categorie in enumerate(AXIS_CATEGORIES)}
    trouves: dict[str, str] = {}
    for _, _, _, data in graph.edges(keys=True, data=True):
        categorie = _axis_category(data)
        if categorie is None or categorie not in autorisees:
            continue
        label = _axis_label(data)
        if not label:
            continue
        actuelle = trouves.get(label)
        if actuelle is None or priorite[categorie] < priorite[actuelle]:
            trouves[label] = categorie
    return sorted(trouves)


def street_names(graph: nx.MultiDiGraph) -> list[str]:
    """Libellés courts des axes présents, triés (listes déroulantes)."""
    names: set[str] = set()
    for _, _, _, data in graph.edges(keys=True, data=True):
        for field in ("name", "ref"):
            names.update(short_labels(data.get(field)))
    return sorted(names)
