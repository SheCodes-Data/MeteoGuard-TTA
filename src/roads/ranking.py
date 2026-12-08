"""Critical Roads Ranking et scénarios extrêmes.

Le classement ne teste que les tronçons empruntés par les trajets de référence
(village -> destination), ce qui évite de fermer tout le réseau un à un.
Le résultat est mis en cache dans ``data/ranking_cache.csv``.

Deux modes de scénario extrême sont proposés :

* « Tronçons à risque élevé » ferme les tronçons dont le RoadRisk Score est
  élevé ou très élevé, hors autoroutes et nationales principales ;
* « Tronçons les plus critiques » reprend le classement, restreint aux routes
  secondaires, tertiaires, ponts et accès aux villages.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Iterable, Mapping

import networkx as nx
import pandas as pd

from ..chemins import chemin_env
from .graph import (
    DATA_DIR,
    DESTINATIONS,
    EdgeKey,
    canonical,
    edge_label,
    ensure_travel_times,
    highway_label,
    segment_count,
    short_labels,
    snap_destinations,
    snap_villages,
)
from .simulator import (
    DELTA_TOLERANCE_MIN,
    STATUS_ISOLATED,
    STATUS_LONGER,
    TABLE_COLUMNS,
    _status,
    simulate,
)
from .speeds import SPEEDS_KMH, haversine_km
from .stats import part_du_reseau
from .travel import path_edges, travel_time

#: Colonnes du classement, dans l'ordre d'affichage.
RANKING_COLUMNS: tuple[str, ...] = (
    "u",
    "v",
    "key",
    "nom",
    "troncon",
    "allongement_total",
    "trajets_coupes",
    "villages_touches",
    "isole_tous",
    "axe_id",
    "nb_troncons",
    "categorie",
)

#: Fichier de cache du classement (data/).
RANKING_CACHE_PATH: Path = chemin_env(
    "METEOGUARD_RANKING_CACHE_PATH", DATA_DIR / "ranking_cache.csv"
)

#: Version de l'algorithme : à incrémenter pour invalider les anciens caches.
RANKING_VERSION: str = "11"

#: Exclut du classement les ponts « triviaux » : ponts du réseau dont un côté
#: ne contient aucun village de référence mais au moins une destination de
#: référence. Fermer un tel pont n'affecte que la destination isolée (sans
#: village touché), ce qui est un cas trivial qui masquerait les vraies routes
#: critiques du réseau. Le nom de la constante est conservé pour la
#: compatibilité des appelants et des tests ; elle contrôle désormais l'exclusion
#: des ponts triviaux.
EXCLURE_DESSERTE_DESTINATION: Final[bool] = True

#: Catégories d'une ligne du classement.
CATEGORIE_ACCES_DESTINATION: Final[str] = "acces_destination"
CATEGORIE_RESEAU: Final[str] = "reseau"
CATEGORIE_LABELS: Final[dict[str, str]] = {
    CATEGORIE_ACCES_DESTINATION: "Accès à une destination",
    CATEGORIE_RESEAU: "Réseau",
}

#: Mode « Tronçons à risque élevé » (RoadRisk Score).
MODE_RISK: Final[str] = "risque"
#: Mode « Tronçons les plus critiques » (classement du réseau).
MODE_CRITICAL: Final[str] = "critique"
#: Mode « Routes sensibles » (Pack 3, toutes les arêtes point_sensible).
MODE_SENSITIVE: Final[str] = "sensible"

#: Libellés des modes, dans l'ordre d'affichage de l'interface.
SCENARIO_MODE_LABELS: Final[dict[str, str]] = {
    MODE_RISK: "Tronçons à risque élevé",
    MODE_CRITICAL: "Tronçons les plus critiques",
    MODE_SENSITIVE: "Routes sensibles",
}

#: Phrase affichée pour le scénario « Routes sensibles » (Pack 3).
SENSITIVE_SCENARIO_SENTENCE: Final[str] = (
    "Scénario : toutes les routes qui croisent un oued ou ont été touchées "
    "par une crue Sentinel-1 sont coupées"
)

#: Classes RoadRisk considérées comme élevées.
HIGH_RISK_CLASSES: Final[frozenset[str]] = frozenset({"Élevé", "Très élevé"})

#: Types de route jamais fermés par un scénario extrême : l'autoroute et les
#: nationales principales, dont la coupure relève d'une décision de gestion et
#: qui isoleraient presque tout le corridor.
SCENARIO_EXCLUDED_TAGS: Final[frozenset[str]] = frozenset(
    {"motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link"}
)

#: Ancien nom conservé pour les appels existants (mode « risque élevé »).
RISK_MODE_EXCLUDED_TAGS: Final[frozenset[str]] = SCENARIO_EXCLUDED_TAGS

#: Types de route retenus par le mode « tronçons les plus critiques ».
CRITICAL_MODE_KEPT_TAGS: Final[frozenset[str]] = frozenset(
    {
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "residential",
        "unclassified",
        "track",
        "service",
        "road",
    }
)

#: Part maximale du réseau qu'un mode peut fermer avant bascule de secours.
MAX_NETWORK_SHARE: Final[float] = 0.40

#: Nombre de tronçons de la sélection de secours du mode « risque élevé ».
DEFAULT_FALLBACK_N: Final[int] = 10

#: Nombre de tronçons non ponts évalués exactement dans le classement.
#: Les ponts du réseau (dont la fermeture isole forcément) sont tous évalués :
#: leur impact se déduit sans Dijkstra supplémentaire.
MAX_RANKING_CANDIDATES: Final[int] = 15

#: Nombre de petits tronçons (secondaires, tertiaires, dessertes) gardés dans
#: le classement, pour que le mode « tronçons les plus critiques » ait de quoi
#: choisir même si les grands axes dominent les paires affectées.
SMALL_ROAD_CANDIDATES: Final[int] = 5

#: Nombre maximal de non-ponts évalués par :func:`rank_detour_edges`.
#: Le plafond borne le coût des Dijkstra : les tronçons sont pris par nombre
#: décroissant de trajets de référence, donc les plus susceptibles d'allonger
#: un itinéraire.
MAX_DETOUR_CANDIDATES: Final[int] = 60

#: Colonnes du classement des détours.
DETOUR_COLUMNS: tuple[str, ...] = (
    "u",
    "v",
    "key",
    "nom",
    "troncon",
    "allongement_total",
    "trajets_allonges",
    "allongement_max",
)


def edge_name(graph: nx.MultiDiGraph, u: int, v: int, key: int) -> str:
    """Nom court d'un tronçon : partie latine, sinon référence (sinon vide)."""
    data = graph.get_edge_data(u, v, key) or {}
    labels = short_labels(data.get("name")) or short_labels(data.get("ref"))
    return " / ".join(labels)


def _edge_kind(graph: nx.MultiDiGraph, edge: EdgeKey) -> tuple[str, bool]:
    """Type de route normalisé et indicateur « pont » d'un tronçon."""
    data = graph.get_edge_data(*edge) or {}
    highway = data.get("highway", "")
    if isinstance(highway, (list, tuple)):
        highway = highway[0] if highway else ""
    tag = str(highway or "").split(";")[0].strip().lower()
    bridge = data.get("bridge", False)
    if isinstance(bridge, (list, tuple)):
        bridge = bool(bridge)
    return tag, str(bridge).strip().lower() not in {"", "no", "false", "0", "none"}


@dataclass(frozen=True)
class ScenarioSelection:
    """Tronçons retenus pour un scénario extrême et explication de la sélection.

    ``table`` contient au minimum ``u``, ``v``, ``key`` et ``troncon`` ;
    ``explanation`` est un court texte prêt à afficher, en français.
    """

    mode: str
    table: pd.DataFrame
    explanation: str
    fallback: bool = False
    details: dict[str, object] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.table)

    @property
    def edges(self) -> list[EdgeKey]:
        """Tronçons retenus, sous la forme ``(u, v, key)``."""
        return [(int(row.u), int(row.v), int(row.key)) for row in self.table.itertuples()]


def _segments_by_risk(
    graph: nx.MultiDiGraph, scores: Mapping[EdgeKey, float]
) -> list[tuple[float, EdgeKey]]:
    """Tronçons physiques triés par score décroissant (un seul sens gardé)."""
    best: dict[frozenset[int], tuple[float, EdgeKey]] = {}
    for edge, score in scores.items():
        pair = frozenset((edge[0], edge[1]))
        current = best.get(pair)
        if current is None or float(score) > current[0]:
            best[pair] = (float(score), (edge[0], edge[1], edge[2]))
    return sorted(best.values(), key=lambda item: item[0], reverse=True)


def _risk_table(graph: nx.MultiDiGraph, segments: list[tuple[float, EdgeKey]]) -> pd.DataFrame:
    """Table des tronçons du mode « risque élevé », avec score et classe."""
    from .risk import risk_class

    rows = []
    for score, edge in segments:
        u, v, key = edge
        name = edge_name(graph, u, v, key)
        rows.append(
            {
                "u": u,
                "v": v,
                "key": key,
                "nom": name,
                "troncon": edge_label(graph, edge),
                "risque": round(score, 1),
                "classe": risk_class(score),
            }
        )
    return pd.DataFrame(
        rows, columns=["u", "v", "key", "nom", "troncon", "risque", "classe"]
    )


_HASH_CACHE: dict[str, str] = {}


def _sha256_fichier(path: object) -> str:
    """SHA-256 du contenu d'un fichier, calculé par blocs de 1 Mo.

    Mis en mémoire pour ne pas être recalculé à chaque page.
    """
    from pathlib import Path

    chemin = Path(path)
    cle = str(chemin)
    if cle in _HASH_CACHE:
        return _HASH_CACHE[cle]
    digest = hashlib.sha256()
    with chemin.open("rb") as handle:
        for bloc in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(bloc)
    valeur = digest.hexdigest()
    _HASH_CACHE[cle] = valeur
    return valeur


def _signature(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    destinations: Mapping[str, tuple[float, float]],
    max_candidates: int | None = MAX_RANKING_CANDIDATES,
) -> str:
    """Empreinte du graphe et des données d'entrée, pour valider le cache.

    Le hash du contenu du GraphML (SHA-256, par blocs de 1 Mo) remplace le
    chemin, la taille et la date de modification, pour que le cache soit
    portable d'une machine à l'autre.
    """
    parts = [
        RANKING_VERSION,
        str(max_candidates),
        str(graph.graph.get("source", "")),
    ]
    source_path = graph.graph.get("source_path")
    if source_path:
        try:
            parts.append(_sha256_fichier(source_path))
        except (OSError, ValueError):
            pass
    parts += [
        str(graph.number_of_nodes()),
        str(graph.number_of_edges()),
        f"{graph.size(weight='length'):.0f}",
    ]
    parts += [f"{row.nom}:{row.lat:.5f}:{row.lon:.5f}" for row in villages.itertuples(index=False)]
    parts += [
        f"{nom}:{float(cible[0]):.5f}:{float(cible[1]):.5f}:"
        f"{getattr(cible, 'noeud_acces', None)}"
        for nom, cible in sorted(destinations.items())
    ]
    # Hash des vitesses : le classement dépend des temps de trajet estimés.
    parts.append(hashlib.sha1(str(sorted(SPEEDS_KMH.items())).encode("utf-8")).hexdigest())
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()


def _read_table_cache(
    signature: str, cache_path: Path, columns: tuple[str, ...]
) -> pd.DataFrame | None:
    """Relit un tableau si le fichier de cache correspond aux données."""
    if not cache_path.exists():
        return None
    try:
        with cache_path.open("r", encoding="utf-8") as handle:
            header = handle.readline().strip()
        if header != f"# signature: {signature}":
            return None
        table = pd.read_csv(cache_path, comment="#")
    except (OSError, pd.errors.ParserError, pd.errors.EmptyDataError):
        return None
    if table.empty:
        return None
    if list(table.columns) != list(columns):
        return None
    return table


def _read_cache(signature: str, cache_path: Path) -> pd.DataFrame | None:
    """Relit le classement si le fichier de cache correspond aux données."""
    return _read_table_cache(signature, cache_path, RANKING_COLUMNS)


def _write_table_cache(
    table: pd.DataFrame,
    signature: str,
    cache_path: Path,
    colonnes: tuple[str, ...],
) -> None:
    """Écrit un tableau et sa signature dans le cache disque."""
    if table.empty or list(table.columns) != list(colonnes):
        return
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        with cache_path.open("w", encoding="utf-8", newline="") as handle:
            handle.write(f"# signature: {signature}\n")
            handle.write("# MeteoGuard TTA — cache classement\n")
            table.to_csv(handle, index=False)
    except OSError:
        # Un cache non inscriptible ne doit jamais faire échouer le calcul.
        return


def _write_cache(ranking: pd.DataFrame, signature: str, cache_path: Path) -> None:
    """Écrit le classement et sa signature dans le cache disque."""
    _write_table_cache(ranking, signature, cache_path, RANKING_COLUMNS)


def _candidate_edges(
    graph: nx.MultiDiGraph, trips: Mapping[tuple[str, str], list[int]]
) -> list[EdgeKey]:
    """Tronçons empruntés par les trajets de référence, sans doublon de sens."""
    return _reference_index(graph, trips)[0]


def _reference_index(
    graph: nx.MultiDiGraph, trips: Mapping[tuple[str, str], list[int]]
) -> tuple[list[EdgeKey], dict[frozenset[int], set[tuple[str, str]]]]:
    """Tronçons candidats et trajets de référence qui les empruntent.

    Seuls les trajets dont le chemin emprunte un tronçon peuvent être allongés
    ou coupés par sa fermeture : cet index évite d'évaluer les autres paires.
    """
    vus: set[frozenset[int]] = set()
    candidates: list[EdgeKey] = []
    paires: dict[frozenset[int], set[tuple[str, str]]] = {}
    for paire, path in trips.items():
        for edge in path_edges(graph, path):
            reference = frozenset((edge[0], edge[1]))
            paires.setdefault(reference, set()).add(paire)
            if reference in vus:
                continue
            vus.add(reference)
            candidates.append(edge)
    return candidates, paires


def _retirer_en_place(graph: nx.MultiDiGraph, edge: EdgeKey) -> list[tuple[int, int, int, dict]]:
    """Retire un tronçon (les deux sens, toutes les voies) et garde ses données.

    La modification en place évite de construire une vue restreinte, cinq fois
    plus lente à parcourir que le graphe lui-même lors des Dijkstra.
    """
    u, v, _key = edge
    sauve: list[tuple[int, int, int, dict]] = []
    for start, end in ((u, v), (v, u)):
        if not graph.has_edge(start, end):
            continue
        for key, data in list(graph[start][end].items()):
            sauve.append((start, end, key, data))
            graph.remove_edge(start, end, key)
    return sauve


def _remettre_en_place(graph: nx.MultiDiGraph, sauve: list[tuple[int, int, int, dict]]) -> None:
    """Remet en place un tronçon retiré par :func:`_retirer_en_place`."""
    for start, end, key, data in sauve:
        graph.add_edge(start, end, key=key, **data)


def _agreger(
    paires: set[tuple[str, str]],
    baseline: Mapping[tuple[str, str], float | None],
    apres: Mapping[tuple[str, str], float | None],
    nb_destinations: int,
) -> tuple[float, int, int, bool]:
    """Indicateurs d'un tronçon à partir des paires qu'il affecte.

    Renvoie ``(allongement_total, trajets_coupes, villages_touches,
    isole_tous)`` avec exactement les conventions de :func:`simulate`.
    """
    allongement = 0.0
    coupes = 0
    touches: set[str] = set()
    isoles_par_village: dict[str, int] = {}
    for paire in paires:
        avant = baseline.get(paire)
        if avant is None:
            continue
        nouveau = apres.get(paire)
        if nouveau is None:
            coupes += 1
            touches.add(paire[0])
            isoles_par_village[paire[0]] = isoles_par_village.get(paire[0], 0) + 1
            continue
        delta = round(float(nouveau) - float(avant), 1)
        if delta > DELTA_TOLERANCE_MIN:
            allongement += delta
            touches.add(paire[0])
    isole_tous = nb_destinations > 0 and any(
        nombre >= nb_destinations for nombre in isoles_par_village.values()
    )
    return round(allongement, 1), coupes, len(touches), isole_tous


def _ponts_triviaux(
    graph: nx.MultiDiGraph,
    village_map: Mapping[str, int],
    dest_map: Mapping[str, int],
    *,
    non_oriente: nx.Graph | None = None,
    ponts_reseau: set[tuple[int, int]] | None = None,
) -> set[frozenset[int]]:
    """Ponts du réseau dont la fermeture ne touche aucun village.

    Un pont est dit « trivial » lorsqu'un de ses deux côtés ne contient aucun
    village de référence mais au moins une destination de référence : le fermer
    n'affecte alors que la destination isolée, sans village touché. Ces ponts
    sont écartés du classement.

    Le comptage par côté est fait en temps linéaire via la décomposition en
    composantes 2-arêtes-connexes (``k_edge_components``) et l'arbre des ponts,
    plutôt qu'en retirant chaque pont un à un.
    """
    if non_oriente is None:
        try:
            non_oriente = graph.to_undirected()
        except nx.NetworkXError:
            return set()
    if non_oriente.number_of_nodes() == 0:
        return set()

    villages_noeuds = set(village_map.values())
    dests_noeuds = set(dest_map.values())

    # Composantes 2-arêtes-connexes (composantes de ponts) : on retire tous les
    # ponts et on prend les composantes connexes restantes. Deux nœuds sont dans
    # la même composante s'il existe deux chemins arête-disjoints entre eux.
    if ponts_reseau is None:
        try:
            ponts_reseau = set(nx.bridges(non_oriente))
        except nx.NetworkXError:
            return set()
    sans_ponts = non_oriente.copy()
    sans_ponts.remove_edges_from([tuple(p) for p in ponts_reseau])
    composantes = list(nx.connected_components(sans_ponts))
    if not composantes:
        return set()

    comp_index: dict[int, int] = {}
    for idx, comp in enumerate(composantes):
        for node in comp:
            comp_index[int(node)] = idx

    ncomp = len(composantes)
    # Comptages directs par composante.
    villages_par_comp = [0] * ncomp
    dests_par_comp = [0] * ncomp
    for node in villages_noeuds:
        idx = comp_index.get(int(node))
        if idx is not None:
            villages_par_comp[idx] += 1
    for node in dests_noeuds:
        idx = comp_index.get(int(node))
        if idx is not None:
            dests_par_comp[idx] += 1

    # Arbre des ponts : chaque pont relie deux composantes.
    adj: list[list[tuple[int, int]]] = [[] for _ in range(ncomp)]
    ponts_liste: list[tuple[int, int, int, int]] = []  # (u, v, ci, cj)
    for u, v in ponts_reseau:
        ci = comp_index.get(int(u))
        cj = comp_index.get(int(v))
        if ci is None or cj is None or ci == cj:
            continue
        ponts_liste.append((int(u), int(v), ci, cj))
        adj[ci].append((cj, len(ponts_liste) - 1))
        adj[cj].append((ci, len(ponts_liste) - 1))

    if not ponts_liste:
        return set()

    # Raciner l'arbre en 0 et calculer les cumuls descendants (villages et
    # destinations) pour chaque composante.
    parent_comp = [-1] * ncomp
    parent_edge = [-1] * ncomp
    order: list[int] = []
    visited = [False] * ncomp
    for root in range(ncomp):
        if visited[root]:
            continue
        stack = [root]
        visited[root] = True
        parent_comp[root] = -1
        while stack:
            node = stack.pop()
            order.append(node)
            for voisin, eidx in adj[node]:
                if not visited[voisin]:
                    visited[voisin] = True
                    parent_comp[voisin] = node
                    parent_edge[voisin] = eidx
                    stack.append(voisin)

    # Cumuls descendants (post-ordre).
    desc_villages = list(villages_par_comp)
    desc_dests = list(dests_par_comp)
    for node in reversed(order):
        p = parent_comp[node]
        if p != -1:
            desc_villages[p] += desc_villages[node]
            desc_dests[p] += desc_dests[node]

    total_villages = sum(villages_par_comp)
    total_dests = sum(dests_par_comp)

    triviaux: set[frozenset[int]] = set()
    for u, v, ci, cj in ponts_liste:
        # Déterminer quelle composante est l'enfant dans l'arbre enraciné.
        if parent_comp[ci] == cj:
            child = ci
        elif parent_comp[cj] == ci:
            child = cj
        else:
            # Pont non dans l'arbre enraciné (ne devrait pas arriver) : on
            # compte en retirant.
            child = ci
        side_villages = desc_villages[child]
        side_dests = desc_dests[child]
        # L'autre côté = total - side.
        for sv, sd in ((side_villages, side_dests),
                       (total_villages - side_villages, total_dests - side_dests)):
            if sv == 0 and sd >= 1:
                triviaux.add(frozenset((u, v)))
                break
    return triviaux


def _village_le_plus_proche(
    graph: nx.MultiDiGraph, edge: EdgeKey, villages: pd.DataFrame
) -> str | None:
    """Nom du village de référence le plus proche d'un tronçon (par haversine)."""
    if villages is None or villages.empty:
        return None
    u, v, _key = edge
    nu = graph.nodes.get(u, {})
    nv = graph.nodes.get(v, {})
    try:
        lat = (float(nu.get("y", 0.0)) + float(nv.get("y", 0.0))) / 2.0
        lon = (float(nu.get("x", 0.0)) + float(nv.get("x", 0.0))) / 2.0
    except (TypeError, ValueError):
        return None
    best_name: str | None = None
    best_dist = float("inf")
    for row in villages.itertuples(index=False):
        try:
            d = haversine_km(lat, lon, float(row.lat), float(row.lon))
        except (AttributeError, TypeError, ValueError):
            continue
        if d < best_dist:
            best_dist = d
            best_name = str(row.nom)
    return best_name


def _libelle_lisible(
    graph: nx.MultiDiGraph, edge: EdgeKey, villages: pd.DataFrame
) -> str:
    """Libellé lisible d'un tronçon : type de route + village le plus proche.

    Les identifiants OSM (``u``, ``v``, ``key``) restent dans leurs colonnes
    dédiées ; seul le libellé affiché est rendu humainement lisible.
    """
    u, v, key = edge
    data = graph.get_edge_data(u, v, key) or {}
    hl = highway_label(data.get("highway"))
    village = _village_le_plus_proche(graph, edge, villages)
    if village:
        return f"{hl} (près de {village})"
    return hl


def _categorie(
    destinations_coupees: set[str],
    villages_isoles_toutes: bool,
    est_pont_trivial: bool,
    nb_destinations: int,
) -> str:
    """Catégorie d'une ligne : accès à une seule destination ou réseau.

    Avec une seule destination de référence, le comportement historique est
    conservé : seuls les ponts triviaux sont des dessertes de destination.
    Avec plusieurs destinations, la coupure doit ne concerner qu'une
    destination sans isoler un village de toutes.
    """
    if nb_destinations == 1:
        return (
            CATEGORIE_ACCES_DESTINATION
            if est_pont_trivial
            else CATEGORIE_RESEAU
        )
    if len(destinations_coupees) == 1 and not villages_isoles_toutes:
        return CATEGORIE_ACCES_DESTINATION
    return CATEGORIE_RESEAU


def _attacher_rattachements(
    table: pd.DataFrame, graph: nx.MultiDiGraph, villages: pd.DataFrame
) -> pd.DataFrame:
    """Ajoute les villages mal rattachés aux détails du classement."""
    from .graph import villages_rattachement_douteux

    douteux = villages_rattachement_douteux(graph, villages)
    table.attrs["villages_rattachement_douteux"] = douteux
    table.attrs["details"] = {"villages_rattachement_douteux": douteux}
    return table


def _rank_all_rows(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    destinations: Mapping[str, tuple[float, float]] | None = None,
    *,
    use_cache: bool = True,
    cache_path: Path | None = None,
) -> pd.DataFrame:
    """Calcule toutes les lignes, catégories comprises, avant filtrage.

    Les lignes ``acces_destination`` sont conservées dans le cache et dans
    les attributs, puis filtrées par :func:`rank_critical_edges` selon
    ``EXCLURE_DESSERTE_DESTINATION``.
    """
    graph = ensure_travel_times(graph)
    cibles = destinations or DESTINATIONS
    village_map = snap_villages(graph, villages)
    dest_map = snap_destinations(graph, cibles)
    chemin_cache = cache_path or RANKING_CACHE_PATH
    signature = _signature(graph, villages, cibles)

    if use_cache:
        cached = _read_cache(signature, chemin_cache)
        if cached is not None:
            return _attacher_rattachements(cached, graph, villages)

    trips: dict[tuple[str, str], list[int]] = {}
    baseline: dict[tuple[str, str], float | None] = {}
    # Trois Dijkstra inversés suffisent pour obtenir à la fois les temps de
    # référence et les chemins (au lieu d'un Dijkstra par paire village-
    # destination) : gain d'un facteur ~20 sur le vrai graphe.
    reversed_graph = graph.reverse(copy=False)
    for dest_name, dest in dest_map.items():
        if dest in reversed_graph:
            dists, paths = nx.single_source_dijkstra(
                reversed_graph, dest, weight="travel_time"
            )
        else:
            dists, paths = {}, {}
        for village_name, origin in village_map.items():
            if origin in dists:
                baseline[(village_name, dest_name)] = float(dists[origin])
                node_path = paths.get(origin)
                if node_path is not None:
                    trips[(village_name, dest_name)] = list(reversed(node_path))
            else:
                baseline[(village_name, dest_name)] = None

    candidates, paires = _reference_index(graph, trips)

    # Ponts du réseau (Tarjan sur le graphe non orienté sous-jacent) : leur
    # fermeture coupe forcément, l'impact se déduit de l'index des paires sans
    # Dijkstra supplémentaire.
    try:
        non_oriente = graph.to_undirected(as_view=True)
        ponts_aretes = {tuple(sorted((int(u), int(v)))) for u, v in nx.bridges(non_oriente)}
        ponts = {frozenset((u, v)) for u, v in ponts_aretes}
    except nx.NetworkXError:
        non_oriente = None
        ponts_aretes = set()
        ponts = set()
    ponts_triviaux = _ponts_triviaux(
        graph,
        village_map,
        dest_map,
        non_oriente=non_oriente,
        ponts_reseau=ponts_aretes,
    )

    def _est_pont(edge: EdgeKey) -> bool:
        return frozenset((edge[0], edge[1])) in ponts

    # Sélection bornée des tronçons non ponts : on garde ceux qui affectent le
    # plus de trajets de référence, plus quelques dessertes secondaires.
    ponts_candidats = [e for e in candidates if _est_pont(e)]
    non_ponts = [e for e in candidates if not _est_pont(e)]
    non_ponts.sort(key=lambda e: len(paires.get(frozenset((e[0], e[1])), ())), reverse=True)
    retenus_non_ponts = non_ponts[:MAX_RANKING_CANDIDATES]
    # Quelques dessertes secondaires/tertiaires non déjà retenues.
    dessertes = [
        e for e in non_ponts[MAX_RANKING_CANDIDATES:]
        if _edge_kind(graph, e)[0] in CRITICAL_MODE_KEPT_TAGS
    ]
    retenus_non_ponts = retenus_non_ponts + dessertes[:SMALL_ROAD_CANDIDATES]

    evalues = ponts_candidats + retenus_non_ponts

    rows: list[dict[str, object]] = []
    for edge in evalues:
        u, v, key = edge
        affected = paires.get(frozenset((u, v)), set())

        if _est_pont(edge):
            # Pas de Dijkstra : le tronçon est un pont, tous les trajets qui
            # l'empruntent sont coupés.
            villages_touches_set = {paire[0] for paire in affected}
            destinations_par_village: dict[str, set[str]] = {}
            for village_name, dest_name in affected:
                destinations_par_village.setdefault(village_name, set()).add(dest_name)
            villages_isoles_toutes = any(
                len(destinations) == len(dest_map)
                for destinations in destinations_par_village.values()
            )
            destinations_coupees = {paire[1] for paire in affected}
            villages_isoles = len(villages_touches_set)
            name = edge_name(graph, u, v, key)
            rows.append(
                {
                    "u": u,
                    "v": v,
                    "key": key,
                    "nom": name,
                    "troncon": _libelle_lisible(graph, (u, v, key), villages),
                    "allongement_total": 0.0,
                    "trajets_coupes": len(affected),
                    "villages_touches": len(villages_touches_set),
                    "isole_tous": bool(
                        len(villages) > 0
                        and villages_touches_set == set(villages["nom"].astype(str))
                    ),
                    "categorie": _categorie(
                        destinations_coupees,
                        villages_isoles_toutes,
                        frozenset((u, v)) in ponts_triviaux,
                        len(dest_map),
                    ),
                }
            )
            continue

        # Tronçon non pont : fermeture en place + Dijkstra sur les destinations.
        sauve = _retirer_en_place(graph, edge)
        try:
            affected_dests = {paire[1] for paire in affected}
            reversed_working = graph.reverse(copy=False)
            after_by_dest: dict[str, dict[int, float]] = {}
            for dest_name in affected_dests:
                dest = dest_map[dest_name]
                if dest in reversed_working:
                    after_by_dest[dest_name] = nx.single_source_dijkstra_path_length(
                        reversed_working, dest, weight="travel_time"
                    )
                else:
                    after_by_dest[dest_name] = {}

            table_rows: list[dict[str, object]] = []
            for village_name, origin in village_map.items():
                for dest_name, dest in dest_map.items():
                    before = baseline[(village_name, dest_name)]
                    if dest_name in affected_dests:
                        dist_after = after_by_dest[dest_name].get(origin)
                        after = None if dist_after is None else float(dist_after)
                    else:
                        after = before
                    delta = (
                        None
                        if before is None or after is None
                        else round(after - before, 1)
                    )
                    table_rows.append(
                        {
                            "village": village_name,
                            "destination": dest_name,
                            "temps_avant": None if before is None else round(before, 1),
                            "temps_apres": None if after is None else round(after, 1),
                            "delta_t": delta,
                            "statut": _status(before, after),
                        }
                    )
            table = pd.DataFrame(table_rows, columns=list(TABLE_COLUMNS))
        finally:
            _remettre_en_place(graph, sauve)

        deltas = pd.to_numeric(table["delta_t"], errors="coerce").fillna(0.0)
        name = edge_name(graph, u, v, key)
        villages_isoles = int(table.loc[table["statut"] == STATUS_ISOLATED, "village"].nunique())
        destinations_coupees = set(
            table.loc[table["statut"] == STATUS_ISOLATED, "destination"].astype(str)
        )
        statuts = table.pivot_table(
            index="village",
            columns="destination",
            values="statut",
            aggfunc="first",
        )
        villages_isoles_toutes = bool(
            not statuts.empty
            and statuts.reindex(columns=list(dest_map))
            .eq(STATUS_ISOLATED)
            .all(axis=1)
            .any()
        )
        rows.append(
            {
                "u": u,
                "v": v,
                "key": key,
                "nom": name,
                "troncon": _libelle_lisible(graph, (u, v, key), villages),
                "allongement_total": round(float(deltas.clip(lower=0.0).sum()), 1),
                "trajets_coupes": int(table["statut"].eq(STATUS_ISOLATED).sum()),
                "villages_touches": int(
                    table.loc[
                        table["statut"].isin([STATUS_LONGER, STATUS_ISOLATED]), "village"
                    ].nunique()
                ),
                "isole_tous": bool(len(villages) > 0 and villages_isoles == len(villages)),
                "categorie": _categorie(
                    destinations_coupees,
                    villages_isoles_toutes,
                    frozenset((u, v)) in ponts_triviaux,
                    len(dest_map),
                ),
            }
        )

    # Fusion en axes : tronçons consécutifs d'une même route.
    axe_ids, nb_troncons = _axes(rows)
    for i, row in enumerate(rows):
        row["axe_id"] = axe_ids[i] if i < len(axe_ids) else i
        row["nb_troncons"] = nb_troncons[i] if i < len(nb_troncons) else 1

    ranking = pd.DataFrame(rows, columns=list(RANKING_COLUMNS)).sort_values(
        ["trajets_coupes", "allongement_total", "villages_touches"],
        ascending=False,
        ignore_index=True,
    )
    # Libellés uniques dans le classement.
    vus: dict[str, int] = {}
    troncons_uniques: list[str] = []
    for val in ranking["troncon"].astype(str):
        if val in vus:
            vus[val] += 1
            troncons_uniques.append(f"{val} — {vus[val]}")
        else:
            vus[val] = 1
            troncons_uniques.append(val)
    ranking["troncon"] = troncons_uniques
    _attacher_rattachements(ranking, graph, villages)
    if use_cache:
        _write_cache(ranking, signature, chemin_cache)
    return ranking


def rank_critical_edges(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    destinations: Mapping[str, tuple[float, float]] | None = None,
    *,
    use_cache: bool = True,
    cache_path: Path | None = None,
) -> pd.DataFrame:
    """Classe les tronçons critiques du réseau.

    Les lignes ``acces_destination`` sont exclues lorsque
    ``EXCLURE_DESSERTE_DESTINATION`` est vrai ; elles restent disponibles via
    :func:`rank_destination_access`. Les colonnes existantes sont conservées
    et ``categorie`` est ajoutée à la fin.
    """
    complet = _rank_all_rows(
        graph,
        villages,
        destinations,
        use_cache=use_cache,
        cache_path=cache_path,
    )
    if EXCLURE_DESSERTE_DESTINATION:
        resultat = complet[
            complet["categorie"] != CATEGORIE_ACCES_DESTINATION
        ].reset_index(drop=True)
    else:
        resultat = complet.reset_index(drop=True)
    resultat.attrs.update(complet.attrs)
    return resultat


def rank_destination_access(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    destinations: Mapping[str, tuple[float, float]] | None = None,
    *,
    use_cache: bool = True,
    cache_path: Path | None = None,
) -> pd.DataFrame:
    """Lignes dont la fermeture ne coupe que l'accès à une destination.

    Ces lignes ne sont pas perdues : elles sont retirées du classement
    principal lorsque ``EXCLURE_DESSERTE_DESTINATION`` est vrai, mais restent
    consultables ici avec les mêmes colonnes.
    """
    complet = _rank_all_rows(
        graph,
        villages,
        destinations,
        use_cache=use_cache,
        cache_path=cache_path,
    )
    resultat = complet[
        complet["categorie"] == CATEGORIE_ACCES_DESTINATION
    ].reset_index(drop=True)
    resultat.attrs.update(complet.attrs)
    return resultat


def rank_detour_edges(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    destinations: Mapping[str, tuple[float, float]] | None = None,
    *,
    use_cache: bool = True,
    cache_path: Path | None = None,
) -> pd.DataFrame:
    """Classe les non-ponts dont la fermeture allonge le plus les trajets.

    Le classement des coupures garde sa sélection de candidats : cette
    fonction est indépendante et évalue les non-ponts les plus empruntés,
    dans la limite de ``MAX_DETOUR_CANDIDATES``. Seuls les tronçons qui
    produisent un allongement total strictement positif sont retournés.
    """
    graph = ensure_travel_times(graph)
    cibles = destinations or DESTINATIONS
    village_map = snap_villages(graph, villages)
    dest_map = snap_destinations(graph, cibles)
    base_cache = cache_path or RANKING_CACHE_PATH
    chemin_cache = base_cache.with_name(f"detour_{base_cache.name}")
    signature = _signature(
        graph,
        villages,
        cibles,
        max_candidates=MAX_DETOUR_CANDIDATES,
    )

    if use_cache:
        cached = _read_table_cache(signature, chemin_cache, DETOUR_COLUMNS)
        if cached is not None:
            return cached

    trips: dict[tuple[str, str], list[int]] = {}
    baseline: dict[tuple[str, str], float | None] = {}
    reversed_graph = graph.reverse(copy=False)
    for dest_name, dest in dest_map.items():
        if dest in reversed_graph:
            dists, paths = nx.single_source_dijkstra(
                reversed_graph, dest, weight="travel_time"
            )
        else:
            dists, paths = {}, {}
        for village_name, origin in village_map.items():
            if origin in dists:
                baseline[(village_name, dest_name)] = float(dists[origin])
                node_path = paths.get(origin)
                if node_path is not None:
                    trips[(village_name, dest_name)] = list(reversed(node_path))
            else:
                baseline[(village_name, dest_name)] = None

    candidates, paires = _reference_index(graph, trips)
    try:
        ponts = {
            frozenset((u, v)) for u, v in nx.bridges(graph.to_undirected())
        }
    except nx.NetworkXError:
        ponts = set()
    non_ponts = [
        edge
        for edge in candidates
        if frozenset((edge[0], edge[1])) not in ponts
    ]
    non_ponts.sort(
        key=lambda edge: len(paires.get(frozenset((edge[0], edge[1])), ())),
        reverse=True,
    )

    rows: list[dict[str, object]] = []
    for edge in non_ponts[:MAX_DETOUR_CANDIDATES]:
        u, v, key = edge
        affected = paires.get(frozenset((u, v)), set())
        affected_dests = {paire[1] for paire in affected}
        if not affected_dests:
            continue
        sauve = _retirer_en_place(graph, edge)
        try:
            reversed_working = graph.reverse(copy=False)
            after_by_dest: dict[str, dict[int, float]] = {}
            for dest_name in affected_dests:
                dest = dest_map[dest_name]
                if dest in reversed_working:
                    after_by_dest[dest_name] = nx.single_source_dijkstra_path_length(
                        reversed_working, dest, weight="travel_time"
                    )
                else:
                    after_by_dest[dest_name] = {}

            deltas: list[float] = []
            for village_name, dest_name in affected:
                origin = village_map.get(village_name)
                before = baseline.get((village_name, dest_name))
                if origin is None or before is None:
                    continue
                after_dist = after_by_dest.get(dest_name, {}).get(origin)
                if after_dist is None:
                    continue
                delta = round(float(after_dist) - float(before), 1)
                if delta > DELTA_TOLERANCE_MIN:
                    deltas.append(delta)
        finally:
            _remettre_en_place(graph, sauve)

        if not deltas:
            continue
        rows.append(
            {
                "u": u,
                "v": v,
                "key": key,
                "nom": edge_name(graph, u, v, key),
                "troncon": _libelle_lisible(graph, (u, v, key), villages),
                "allongement_total": round(sum(deltas), 1),
                "trajets_allonges": len(deltas),
                "allongement_max": round(max(deltas), 1),
            }
        )

    resultat = pd.DataFrame(rows, columns=list(DETOUR_COLUMNS)).sort_values(
        ["allongement_total", "trajets_allonges", "allongement_max"],
        ascending=False,
        ignore_index=True,
    )
    vus: dict[str, int] = {}
    libelles: list[str] = []
    for valeur in resultat["troncon"].astype(str):
        vus[valeur] = vus.get(valeur, 0) + 1
        libelles.append(
            valeur if vus[valeur] == 1 else f"{valeur} — {vus[valeur]}"
        )
    resultat["troncon"] = libelles
    _attacher_rattachements(resultat, graph, villages)
    if use_cache:
        _write_table_cache(resultat, signature, chemin_cache, DETOUR_COLUMNS)
    return resultat


def _axes(rows: list[dict[str, object]]) -> tuple[list[int], list[int]]:
    """Regroupe les tronçons consécutifs d'une même route en « axes ».

    Deux tronçons sont dans le même axe s'ils portent le même nom, sont
    adjacents dans le graphe (nœud commun) et touchent le même nombre de
    villages. Renvoie ``(axe_id, nb_troncons)`` par ligne.
    """
    n = len(rows)
    if n == 0:
        return [], []
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for i in range(n):
        for j in range(i + 1, n):
            if str(rows[i].get("nom", "")) != str(rows[j].get("nom", "")):
                continue
            if int(rows[i].get("villages_touches", -1)) != int(
                rows[j].get("villages_touches", -2)
            ):
                continue
            ni = {int(rows[i]["u"]), int(rows[i]["v"])}
            nj = {int(rows[j]["u"]), int(rows[j]["v"])}
            if not (ni & nj):
                continue
            union(i, j)

    comp: dict[int, int] = {}
    for i in range(n):
        r = find(i)
        if r not in comp:
            comp[r] = len(comp)
    from collections import Counter

    sizes = Counter(find(i) for i in range(n))
    axe_ids = [comp[find(i)] for i in range(n)]
    nb_troncons = [sizes[find(i)] for i in range(n)]
    return axe_ids, nb_troncons


def rank_critical_axes(
    ranking: pd.DataFrame,
    graph: nx.MultiDiGraph,
) -> pd.DataFrame:
    """Agrège le classement en une ligne par axe.

    ``longueur_km`` est la somme des longueurs des membres. Les impacts
    (trajets, villages, allongement) prennent le maximum d'un membre pour
    éviter de compter plusieurs fois la même coupure le long d'un axe.
    """
    columns = [
        "axe_id",
        "libelle",
        "nb_troncons",
        "longueur_km",
        "trajets_coupes",
        "villages_touches",
        "allongement_total",
        "categorie",
    ]
    if ranking.empty:
        return pd.DataFrame(columns=columns)

    rows: list[dict[str, object]] = []
    for axe_id, groupe in ranking.groupby("axe_id", sort=False):
        longueur_m = 0.0
        for row in groupe.itertuples(index=False):
            data = graph.get_edge_data(int(row.u), int(row.v), int(row.key)) or {}
            try:
                longueur_m += float(data.get("length", 0.0) or 0.0)
            except (TypeError, ValueError):
                continue
        categories = set(groupe["categorie"].astype(str))
        rows.append(
            {
                "axe_id": int(axe_id),
                "libelle": re.sub(
                    r" — \d+$", "", str(groupe["troncon"].iloc[0])
                ),
                "nb_troncons": len(groupe),
                "longueur_km": round(longueur_m / 1000.0, 3),
                "trajets_coupes": int(groupe["trajets_coupes"].max()),
                "villages_touches": int(groupe["villages_touches"].max()),
                "allongement_total": round(
                    float(groupe["allongement_total"].max()), 1
                ),
                "categorie": (
                    CATEGORIE_ACCES_DESTINATION
                    if categories == {CATEGORIE_ACCES_DESTINATION}
                    else CATEGORIE_RESEAU
                ),
            }
        )
    resultat = pd.DataFrame(rows, columns=columns).sort_values(
        ["trajets_coupes", "allongement_total", "villages_touches"],
        ascending=False,
        ignore_index=True,
    )
    resultat.attrs.update(ranking.attrs)
    return resultat


def rank_axis_members(ranking: pd.DataFrame, axe_id: int) -> pd.DataFrame:
    """Détail des tronçons d'un axe, dans l'ordre du classement."""
    if ranking.empty:
        return ranking.head(0).copy()
    membres = ranking.loc[ranking["axe_id"].astype(int) == int(axe_id)].copy()
    return membres.reset_index(drop=True)


def ponts_exclus(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    destinations: Mapping[str, tuple[float, float]] | None = None,
) -> pd.DataFrame:
    """Ponts exclus du classement (ponts « triviaux ») avec leur raison.

    Un pont trivial est un pont dont un côté ne contient aucun village de
    référence mais au moins une destination de référence. Ces ponts sont
    exclus du classement mais restent simulables.
    """
    from .graph import ensure_travel_times, snap_destinations, snap_villages

    graph = ensure_travel_times(graph)
    cibles = destinations or DESTINATIONS
    village_map = snap_villages(graph, villages)
    dest_map = snap_destinations(graph, cibles)
    triviaux = _ponts_triviaux(graph, village_map, dest_map)

    rows: list[dict[str, object]] = []
    vus_ponts: set[frozenset[int]] = set()
    for u, v, key, data in graph.edges(keys=True, data=True):
        reference = frozenset((u, v))
        if reference not in triviaux:
            continue
        if reference in vus_ponts:
            continue
        vus_ponts.add(reference)
        rows.append(
            {
                "u": int(u),
                "v": int(v),
                "key": int(key),
                "nom": edge_name(graph, int(u), int(v), int(key)),
                "troncon": _libelle_lisible(graph, (int(u), int(v), int(key)), villages),
                "raison": (
                    "Pont desservant uniquement une destination de référence "
                    "(ex. port de Tanger Med)."
                ),
            }
        )
    if not rows:
        return pd.DataFrame(
            columns=["u", "v", "key", "nom", "troncon", "raison"]
        )
    return pd.DataFrame(rows, columns=["u", "v", "key", "nom", "troncon", "raison"])


def _isolating_edges(ranking: pd.DataFrame | None) -> set[frozenset[int]]:
    """Tronçons dont la fermeture isole à elle seule tous les villages.

    Le classement évalue tous les ponts et les tronçons les plus impactants :
    son indicateur ``isole_tous`` sert de référence commune aux deux modes.
    """
    if ranking is None or ranking.empty:
        return set()
    isoles: set[frozenset[int]] = set()
    for row in ranking.itertuples():
        if bool(getattr(row, "isole_tous", False)):
            isoles.add(frozenset((int(row.u), int(row.v))))
    return isoles


def _risk_selection(
    graph: nx.MultiDiGraph,
    susceptibility: Iterable[object] | None,
    fallback_n: int,
    risk_scores: Mapping[EdgeKey, float] | None = None,
    ranking: pd.DataFrame | None = None,
) -> ScenarioSelection:
    """Mode A : tronçons dont le RoadRisk Score est élevé ou très élevé.

    Les autoroutes et nationales principales sont écartées, ainsi que les
    tronçons dont la fermeture isole à elle seule tous les villages (repérés
    par ``isole_tous`` dans le classement). Sans tronçon éligible, ou si la
    sélection dépasserait ``MAX_NETWORK_SHARE`` du réseau, une sélection de
    secours reprend les scores les plus élevés en gardant les mêmes exclusions.
    """
    from ..demo.flood import get_susceptibility
    from .risk import risk_class, road_risk_score

    if risk_scores is not None:
        scores = dict(risk_scores)
    else:
        zones = (
            list(susceptibility)
            if susceptibility is not None
            else get_susceptibility("SIG multicritère")
        )
        scores = road_risk_score(graph, zones)
    classed = _segments_by_risk(graph, scores)
    total = max(1, segment_count(graph))
    isoles = _isolating_edges(ranking)

    def sans_exclusion(
        paires: Iterable[tuple[float, EdgeKey]],
    ) -> list[tuple[float, EdgeKey]]:
        """Tronçons hors grands axes et hors isolements totaux."""
        return [
            (score, edge)
            for score, edge in paires
            if _edge_kind(graph, edge)[0] not in SCENARIO_EXCLUDED_TAGS
            and frozenset((edge[0], edge[1])) not in isoles
        ]

    retenus = [
        (score, edge)
        for score, edge in sans_exclusion(classed)
        if risk_class(score) in HIGH_RISK_CLASSES
    ]
    ecartes_isolement = sum(
        1
        for score, edge in classed
        if risk_class(score) in HIGH_RISK_CLASSES
        and _edge_kind(graph, edge)[0] not in SCENARIO_EXCLUDED_TAGS
        and frozenset((edge[0], edge[1])) in isoles
    )
    part = part_du_reseau(len(retenus), total)
    raison = ""
    if not retenus:
        raison = (
            "aucun tronçon hors autoroutes et nationales principales n'atteint "
            "la classe « Élevé » ou « Très élevé »"
            + (
                f" ({ecartes_isolement} tronçon(s) écarté(s) car leur fermeture "
                "isole à elle seule tous les villages)"
                if ecartes_isolement
                else ""
            )
        )
    elif part > MAX_NETWORK_SHARE:
        raison = (
            f"les tronçons à risque élevé couvriraient {part * 100:.0f} % du réseau, "
            f"soit plus de {MAX_NETWORK_SHARE * 100:.0f} %"
        )

    if raison:
        nombre = max(1, int(fallback_n))
        retenus = sans_exclusion(classed)[:nombre]
        explication = (
            f"Mode « {SCENARIO_MODE_LABELS[MODE_RISK]} » : sélection de secours — "
            f"{raison}. Les {len(retenus)} tronçons au RoadRisk Score le plus élevé "
            "sont retenus à la place, en gardant les mêmes exclusions."
        )
    else:
        explication = (
            f"Mode « {SCENARIO_MODE_LABELS[MODE_RISK]} » : {len(retenus)} tronçon(s) "
            "de classe RoadRisk « Élevé » ou « Très élevé », autoroutes et nationales "
            f"principales exclues ({part * 100:.0f} % du réseau)."
        )

    table = _risk_table(graph, retenus)
    return ScenarioSelection(
        mode=MODE_RISK,
        table=table,
        explanation=explication,
        fallback=bool(raison),
        details={
            "part_reseau": round(part, 3),
            "troncons": len(table),
            "ecartes_isolement": ecartes_isolement,
        },
    )


def _critical_selection(
    graph: nx.MultiDiGraph, ranking: pd.DataFrame, n: int
) -> ScenarioSelection:
    """Mode B : tronçons les plus critiques du classement, filtrés.

    Sont éligibles les routes secondaires, tertiaires et dessertes, ainsi que
    les ponts, mais jamais l'autoroute ni les nationales principales. Les
    tronçons dont la fermeture isole à elle seule tous les villages sont
    écartés, et le nombre de tronçons fermés est plafonné à
    ``MAX_NETWORK_SHARE`` du réseau pour éviter un scénario dégénéré.
    """
    if ranking.empty or n <= 0:
        return ScenarioSelection(
            mode=MODE_CRITICAL,
            table=ranking.head(0).copy(),
            explanation=(
                f"Mode « {SCENARIO_MODE_LABELS[MODE_CRITICAL]} » : aucun tronçon classé, "
                "sélection vide."
            ),
        )

    total = max(1, segment_count(graph))
    limite = max(1, min(int(n), int(total * MAX_NETWORK_SHARE)))
    lignes: list[int] = []
    ecartes_type = 0
    ecartes_isolement = 0
    for position, row in enumerate(ranking.itertuples()):
        tag, pont = _edge_kind(graph, (int(row.u), int(row.v), int(row.key)))
        # Secondaires, tertiaires, dessertes et ponts : jamais l'autoroute
        # ni la nationale principale, même sur un pont.
        if tag in SCENARIO_EXCLUDED_TAGS or (
            tag not in CRITICAL_MODE_KEPT_TAGS and not pont
        ):
            ecartes_type += 1
            continue
        if bool(getattr(row, "isole_tous", False)):
            ecartes_isolement += 1
            continue
        lignes.append(position)
        if len(lignes) == limite:
            break

    table = ranking.loc[lignes].reset_index(drop=True) if lignes else ranking.head(0).copy()
    if lignes:
        plafond = (
            f" Plafond de {MAX_NETWORK_SHARE * 100:.0f} % du réseau appliqué "
            f"({limite} tronçon(s) au lieu de {n})."
            if limite < int(n)
            else ""
        )
        explication = (
            f"Mode « {SCENARIO_MODE_LABELS[MODE_CRITICAL]} » : {len(table)} tronçon(s) "
            "parmi les routes secondaires, tertiaires, ponts et accès aux villages"
            f" ({ecartes_type} écarté(s) par le type de route, {ecartes_isolement} "
            "écarté(s) car leur fermeture isole à elle seule tous les villages)."
            f"{plafond}"
        )
    else:
        explication = (
            f"Mode « {SCENARIO_MODE_LABELS[MODE_CRITICAL]} » : aucun tronçon du classement "
            "ne répond aux critères (routes secondaires, tertiaires, ponts et accès aux "
            "villages, hors tronçons isolant tous les villages)."
        )
    return ScenarioSelection(
        mode=MODE_CRITICAL,
        table=table,
        explanation=explication,
        details={"ecartes_type": ecartes_type, "ecartes_isolement": ecartes_isolement},
    )


def _sensitive_selection(
    graph: nx.MultiDiGraph, risk_table: pd.DataFrame | None
) -> ScenarioSelection:
    """Mode C : ferme toutes les arêtes marquées ``point_sensible``.

    Le plafond commun de 40 % du réseau est appliqué avant toute fermeture.
    S'il est dépassé, la sélection reste vide et l'explication dit pourquoi :
    aucun scénario dégénéré n'est appliqué en silence. Le comptage affiché
    distingue les arêtes orientées (le fichier) des tronçons physiques (une
    route à double sens comptée une fois).
    """
    from .risk import sensitive_motif, sensitive_roads_rows, sensitive_road_score

    total = max(1, segment_count(graph))
    if risk_table is None or risk_table.empty:
        return ScenarioSelection(
            mode=MODE_SENSITIVE,
            table=pd.DataFrame(
                columns=["u", "v", "key", "nom", "troncon", "motif", "risque"]
            ),
            explanation=(
                f"{SENSITIVE_SCENARIO_SENTENCE}. Table des routes sensibles "
                "indisponible : aucun tronçon n'est fermé."
            ),
            details={"aretes_or": 0, "troncons_physiques": 0, "part_reseau": 0.0},
        )

    lignes: list[dict[str, object]] = []
    for index, row in sensitive_roads_rows(risk_table).iterrows():
        try:
            u, v, key = int(index[0]), int(index[1]), int(index[2])
        except (TypeError, ValueError, IndexError):
            continue
        if not graph.has_edge(u, v, key) and not graph.has_edge(v, u, key):
            continue
        lignes.append(
            {
                "u": u,
                "v": v,
                "key": key,
                "nom": edge_name(graph, u, v, key),
                "troncon": _libelle_lisible(graph, (u, v, key), pd.DataFrame()),
                "motif": sensitive_motif(row),
                "risque": round(float(sensitive_road_score(row)), 1),
            }
        )

    table = pd.DataFrame(
        lignes, columns=["u", "v", "key", "nom", "troncon", "motif", "risque"]
    )
    physiques = {
        canonical((int(row.u), int(row.v), int(row.key)))
        for row in table.itertuples(index=False)
    }
    part = part_du_reseau(len(physiques), total)
    details = {
        "aretes_or": len(table),
        "troncons_physiques": len(physiques),
        "part_reseau": round(part, 4),
    }

    if not lignes:
        return ScenarioSelection(
            mode=MODE_SENSITIVE,
            table=table,
            explanation=(
                f"{SENSITIVE_SCENARIO_SENTENCE}. Aucune arête sensible du "
                "fichier ne correspond au graphe chargé : aucun tronçon n'est fermé."
            ),
            details=details,
        )

    if part > MAX_NETWORK_SHARE:
        return ScenarioSelection(
            mode=MODE_SENSITIVE,
            table=table.head(0).copy(),
            explanation=(
                f"{SENSITIVE_SCENARIO_SENTENCE}. Scénario non appliqué : "
                f"{len(physiques)} tronçons physiques seraient fermés, soit "
                f"{part * 100:.0f} % du réseau, au-delà du plafond de "
                f"{MAX_NETWORK_SHARE * 100:.0f} %. Aucun tronçon n'est fermé."
            ),
            fallback=True,
            details=details,
        )

    return ScenarioSelection(
        mode=MODE_SENSITIVE,
        table=table,
        explanation=(
            f"{SENSITIVE_SCENARIO_SENTENCE}. {len(table)} arêtes orientées "
            f"fermées, soit {len(physiques)} tronçons physiques "
            f"({part * 100:.1f} % du réseau)."
        ),
        details=details,
    )


def extreme_scenario(
    ranking: pd.DataFrame,
    n: int = 3,
    mode: str = MODE_RISK,
    *,
    graph: nx.MultiDiGraph | None = None,
    susceptibility: Iterable[object] | None = None,
    fallback_n: int = DEFAULT_FALLBACK_N,
    risk_scores: Mapping[EdgeKey, float] | None = None,
    risk_table: pd.DataFrame | None = None,
) -> ScenarioSelection:
    """Sélectionne les tronçons d'un scénario extrême et explique le choix.

    Règles communes aux deux modes, pour éviter les scénarios dégénérés où
    tous les villages seraient isolés de toutes les destinations :

    * **types éligibles** : routes secondaires, tertiaires et dessertes, ponts
      et accès aux villages ; l'autoroute et les nationales principales sont
      toujours exclues, même sur un pont ;
    * **plafond** : la sélection ne peut pas fermer plus de
      ``MAX_NETWORK_SHARE`` (40 %) des tronçons physiques du réseau chargé ;
    * **isolement total** : un tronçon dont la fermeture isole à elle seule tous
      les villages est écarté (indicateur ``isole_tous`` du classement, qui
      évalue tous les ponts et les tronçons les plus impactants).

    Les résultats portent sur le graphe chargé (démonstration ici, réseau réel
    chez l'utilisateur) : ils ne décrivent pas le graphe complet.

    :param ranking: classement produit par :func:`rank_critical_edges`.
    :param n: nombre de tronçons du mode « Tronçons les plus critiques ».
    :param mode: ``MODE_RISK`` (risque élevé), ``MODE_CRITICAL`` (classement)
        ou ``MODE_SENSITIVE`` (routes sensibles du Pack 3).
    :param graph: graphe routier, nécessaire dans les deux modes.
    :param susceptibility: zones de susceptibilité ; la couche SIG de
        démonstration est utilisée si elle n'est pas fournie.
    :param fallback_n: nombre de tronçons de la sélection de secours du mode
        « Tronçons à risque élevé ».
    :param risk_scores: scores RoadRisk déjà calculés (évite de les recalculer
        à chaque réexécution de la page) ; sinon ils sont calculés ici.
    :param risk_table: table ``troncons_risque_jointure.csv`` déjà chargée,
        utilisée par le mode ``MODE_SENSITIVE``.
    :raises ValueError: mode inconnu, ou graphe absent.
    """
    if mode not in SCENARIO_MODE_LABELS:
        raise ValueError(
            f"Mode de scénario inconnu : {mode!r} "
            f"(attendu : {', '.join(SCENARIO_MODE_LABELS)})."
        )
    if graph is None:
        raise ValueError(
            "Le graphe routier est nécessaire pour construire un scénario extrême."
        )
    if mode == MODE_RISK:
        selection = _risk_selection(
            graph, susceptibility, fallback_n, risk_scores, ranking
        )
    elif mode == MODE_SENSITIVE:
        selection = _sensitive_selection(graph, risk_table)
    else:
        selection = _critical_selection(graph, ranking, n)
    if "villages_rattachement_douteux" in ranking.attrs:
        selection.details["villages_rattachement_douteux"] = ranking.attrs[
            "villages_rattachement_douteux"
        ]
    return selection
