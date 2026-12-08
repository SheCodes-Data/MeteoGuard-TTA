"""RoadRisk Score : exposition de chaque tronçon routier, de 0 à 100.

Deux modes coexistent, choisis automatiquement selon la couche reçue :

* **polygones** (couches de la Géoinformation) : le milieu et les extrémités de
  chaque tronçon sont testés dans les polygones de susceptibilité (shapely 2 +
  ``STRtree``), et le tronçon prend le score du **niveau le plus élevé touché**.
  Les tronçons hors corridor ne reçoivent aucun score : ils sont « non
  évalués » et n'apparaissent pas dans le dictionnaire retourné ;
* **démonstration** (zones circulaires, sans géométrie) : exposition interpolée
  par distance inverse entre les zones voisines du point milieu du tronçon.

Un score est toujours cohérent avec :func:`risk_class` : le niveau touché fixe
la classe, le type de route ne fait varier le score qu'à l'intérieur de cette
classe.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Final, Iterable, Mapping

import networkx as nx
import numpy as np
import pandas as pd
from shapely import STRtree, intersects_xy, points as shapely_points

from ..chemins import chemin_env
from ..demo.flood import FloodZone
from .graph import DATA_DIR, EdgeKey
from .speeds import haversine_km

#: Poids d'exposition de chaque niveau de susceptibilité (0 à 1), mode démo.
LEVEL_WEIGHTS: dict[str, float] = {
    "Faible": 0.15,
    "Moyen": 0.45,
    "Élevé": 0.8,
    "Très élevé": 1.0,
}

#: Rayon d'influence (km) au-delà duquel une zone n'influence plus un tronçon.
INFLUENCE_KM: float = 15.0

#: Vulnérabilité relative du type de route : une piste est plus exposée
#: qu'une autoroute (accotements, ouvrages, absence de drainage).
HIGHWAY_FACTORS: dict[str, float] = {
    "motorway": 0.75,
    "trunk": 0.85,
    "primary": 0.9,
    "secondary": 1.0,
    "tertiary": 1.05,
    "residential": 1.1,
    "unclassified": 1.1,
    "track": 1.2,
}

#: Classes de risque affichées sur la carte : (nom, borne basse, borne haute).
RISK_CLASSES: tuple[tuple[str, int, int], ...] = (
    ("Faible", 0, 24),
    ("Moyen", 25, 49),
    ("Élevé", 50, 74),
    ("Très élevé", 75, 100),
)

#: Libellé d'un tronçon sans score (hors corridor, donc non évalué).
UNASSESSED_LABEL: Final[str] = "Non évalué"

#: Nom de la méthode d'analyse des routes sensibles du Pack 3.
SENSITIVE_METHOD: Final[str] = "Routes sensibles (Pack 3)"

#: Motifs affichés pour les routes sensibles.
SENSITIVE_MOTIF_S1: Final[str] = "Crue Sentinel-1 historique"
SENSITIVE_MOTIF_OUED: Final[str] = "Croisement d'oued"
SENSITIVE_MOTIF_BOTH: Final[str] = "Les deux"
SENSITIVE_MOTIF_OTHER: Final[str] = "Point sensible"

#: Score élevé : arête explicitement marquée ``point_sensible``.
SENSITIVE_SCORE_HIGH: Final[float] = 90.0
#: Score intermédiaire : crue Sentinel-1 ou croisement d'oued, seul.
SENSITIVE_SCORE_INTERMEDIATE: Final[float] = 55.0
#: Score faible : arête sans marqueur de sensibilité.
SENSITIVE_SCORE_LOW: Final[float] = 20.0

#: Score de référence d'un niveau, placé au milieu de sa classe de risque.
LEVEL_SCORES: dict[str, float] = {
    "Faible": 18.0,
    "Moyen": 42.0,
    "Élevé": 66.0,
    "Très élevé": 90.0,
}

#: Niveaux dans l'ordre des classes de risque.
_LEVEL_ORDER: Final[tuple[str, ...]] = tuple(name for name, _low, _high in RISK_CLASSES)

#: Nombre de points testés par tronçon : début, milieu, fin.
_SAMPLES_PER_EDGE: Final[int] = 3

#: Nombre de résultats de scores conservés en mémoire.
_CACHE_SIZE: Final[int] = 4

#: Cache des scores polygonaux : clé -> scores par tronçon.
_SCORE_CACHE: dict[tuple, dict[EdgeKey, float]] = {}

#: Fichier de cache disque des scores RoadRisk (data/).
RISK_CACHE_PATH: Path = chemin_env(
    "METEOGUARD_RISK_CACHE_PATH", DATA_DIR / "road_risk_scores.json"
)


def _edge_midpoint(
    graph: nx.MultiDiGraph, u: int, v: int, data: Mapping[str, object]
) -> tuple[float, float]:
    """Point milieu d'un tronçon : centre de la géométrie OSM ou des extrémités."""
    geometry = data.get("geometry")
    if geometry is not None and hasattr(geometry, "centroid"):
        centre = geometry.centroid
        return float(centre.y), float(centre.x)
    start, end = graph.nodes[u], graph.nodes[v]
    return (float(start["y"]) + float(end["y"])) / 2.0, (
        (float(start["x"]) + float(end["x"])) / 2.0
    )


def _highway_factor(highway: object) -> float:
    """Facteur de vulnérabilité du type de route (1.0 par défaut)."""
    if isinstance(highway, (list, tuple)):
        highway = highway[0] if highway else ""
    tag = str(highway or "").split(";")[0].strip().lower()
    return HIGHWAY_FACTORS.get(tag, 1.0)


def _edge_samples(
    graph: nx.MultiDiGraph,
) -> tuple[list[EdgeKey], np.ndarray, np.ndarray]:
    """Points (lon, lat) du début, du milieu et de la fin de chaque tronçon.

    Renvoie aussi les clés des tronçons et leur facteur de vulnérabilité. Le
    milieu est le sommet médian de la géométrie OSM (ou le milieu du segment
    droit) : aucun calcul shapely par tronçon, donc pas de boucle lente.
    """
    keys: list[EdgeKey] = []
    samples: list[tuple[tuple[float, float], ...]] = []
    factors: list[float] = []
    for u, v, key, data in graph.edges(keys=True, data=True):
        geometry = data.get("geometry")
        coords = None
        if geometry is not None and hasattr(geometry, "coords"):
            try:
                coords = list(geometry.coords)
            except (TypeError, ValueError):
                coords = None
        if coords:
            first, last = coords[0], coords[-1]
            middle = coords[len(coords) // 2]
            triplet = (
                (float(first[0]), float(first[1])),
                (float(middle[0]), float(middle[1])),
                (float(last[0]), float(last[1])),
            )
        else:
            start, end = graph.nodes[u], graph.nodes[v]
            x0, y0 = float(start["x"]), float(start["y"])
            x1, y1 = float(end["x"]), float(end["y"])
            triplet = (
                (x0, y0),
                ((x0 + x1) / 2.0, (y0 + y1) / 2.0),
                (x1, y1),
            )
        keys.append((u, v, key))
        samples.append(triplet)
        factors.append(_highway_factor(data.get("highway")))
    return keys, np.asarray(samples, dtype=float), np.asarray(factors, dtype=float)


def _polygon_mode(zones: list[FloodZone]) -> bool:
    """Vrai si toutes les zones portent un polygone exploitable."""
    return bool(zones) and all(getattr(zone, "geometrie", None) is not None for zone in zones)


def _levels_touched_strtree(
    samples: np.ndarray, zones: list[FloodZone]
) -> np.ndarray:
    """Ancienne référence STRtree, conservée pour le test d'équivalence.

    Le test point-dans-polygone est vectorisé avec un seul appel à
    ``STRtree.query(predicate="intersects")``. Cette requête est exacte mais
    lente sur les grands polygones ; la production utilise
    :func:`_levels_touched`.
    """
    geometries = [zone.geometrie for zone in zones]
    niveaux = np.asarray(
        [
            _LEVEL_ORDER.index(zone.niveau)
            if zone.niveau in _LEVEL_ORDER
            else -1
            for zone in zones
        ],
        dtype=np.int8,
    )
    arbre = STRtree(geometries)
    points = samples.reshape(-1, 2)
    index_points, index_zones = arbre.query(
        shapely_points(points), predicate="intersects"
    )
    niveau_par_point = np.full(len(points), -1, dtype=np.int8)
    np.maximum.at(niveau_par_point, index_points, niveaux[index_zones])
    return niveau_par_point.reshape(-1, _SAMPLES_PER_EDGE).max(axis=1)


def _levels_touched(samples: np.ndarray, zones: list[FloodZone]) -> np.ndarray:
    """Niveau le plus élevé touché par tronçon (-1 si aucun polygone touché).

    Prédicat vectorisé ``intersects_xy`` : même résultat exact que l'ancien
    ``STRtree.query(predicate="intersects")``, sans le coût de la requête
    spatiale sur chaque point.
    """
    geometries = [zone.geometrie for zone in zones]
    niveaux = np.asarray(
        [
            _LEVEL_ORDER.index(zone.niveau)
            if zone.niveau in _LEVEL_ORDER
            else -1
            for zone in zones
        ],
        dtype=np.int8,
    )
    points = samples.reshape(-1, 2)
    niveau_par_point = np.full(len(points), -1, dtype=np.int8)
    for geometrie, niveau in zip(geometries, niveaux):
        if niveau < 0:
            continue
        masque = intersects_xy(geometrie, points[:, 0], points[:, 1])
        niveau_par_point = np.maximum(
            niveau_par_point, np.where(masque, niveau, -1)
        )
    return niveau_par_point.reshape(-1, _SAMPLES_PER_EDGE).max(axis=1)


def _inside_corridor(samples: np.ndarray, corridor: object) -> np.ndarray:
    """Masque des tronçons dont le point milieu est dans le corridor."""
    arbre = STRtree([corridor])
    milieux = samples[:, 1, :]
    index, _ = arbre.query(shapely_points(milieux), predicate="intersects")
    masque = np.zeros(len(samples), dtype=bool)
    masque[np.asarray(index, dtype=int)] = True
    return masque


def _polygon_scores(
    graph: nx.MultiDiGraph,
    zones: list[FloodZone],
    corridor: object | None,
) -> dict[EdgeKey, float]:
    """Scores des tronçons par test point-dans-polygone (vectorisé)."""
    keys, samples, factors = _edge_samples(graph)
    if not keys:
        return {}
    niveaux = _levels_touched(samples, zones)
    evalues = niveaux >= 0
    if corridor is not None:
        evalues &= _inside_corridor(samples, corridor)

    base = np.asarray([LEVEL_SCORES[nom] for nom in _LEVEL_ORDER], dtype=float)
    bornes_basses = np.asarray([bas for _nom, bas, _haut in RISK_CLASSES], dtype=float)
    bornes_hautes = np.asarray([haut for _nom, _bas, haut in RISK_CLASSES], dtype=float)
    niveau_sur = np.where(evalues, niveaux, 0)
    scores = np.clip(
        base[niveau_sur] * factors,
        bornes_basses[niveau_sur],
        bornes_hautes[niveau_sur],
    )
    return {
        cle: round(float(score), 1)
        for cle, score, garde in zip(keys, scores, evalues)
        if garde
    }


def _demo_scores(
    graph: nx.MultiDiGraph, zones: list[FloodZone]
) -> dict[EdgeKey, float]:
    """Scores de démonstration (zones circulaires, interpolation IDW)."""
    scores: dict[EdgeKey, float] = {}
    for u, v, key, data in graph.edges(keys=True, data=True):
        lat, lon = _edge_midpoint(graph, u, v, data)
        numerateur = 0.0
        denominateur = 0.0
        distances_zones: list[float] = []
        for zone in zones:
            distance = haversine_km(lat, lon, zone.lat, zone.lon)
            distances_zones.append(max(0.0, distance - float(getattr(zone, "rayon_km", 0.0))))
            if distance > INFLUENCE_KM:
                continue
            poids = 1.0 / (distance + 0.5) ** 2
            numerateur += LEVEL_WEIGHTS.get(zone.niveau, 0.0) * poids
            denominateur += poids
        exposure = numerateur / denominateur if denominateur else 0.0
        d_min = min(distances_zones) if distances_zones else INFLUENCE_KM
        decay = max(0.0, 1.0 - d_min / INFLUENCE_KM)
        score = 100.0 * exposure * _highway_factor(data.get("highway")) * decay
        scores[(u, v, key)] = round(min(100.0, score), 1)
    return scores


def _signature(zones: list[FloodZone], corridor: object | None) -> str:
    """Empreinte des zones et du corridor, pour le cache des scores."""
    empreinte = hashlib.sha1()
    for zone in zones:
        empreinte.update(str(zone.niveau).encode("utf-8"))
        geometry = getattr(zone, "geometrie", None)
        if geometry is not None:
            empreinte.update(geometry.wkb)
        else:
            empreinte.update(
                f"{zone.lat:.6f},{zone.lon:.6f},{getattr(zone, 'rayon_km', 0.0):.3f}".encode("utf-8")
            )
    empreinte.update(corridor.wkb if corridor is not None else b"-")
    return empreinte.hexdigest()


def _remember(key: tuple, scores: dict[EdgeKey, float]) -> dict[EdgeKey, float]:
    """Mémorise un résultat et renvoie une copie pour l'appelant."""
    if len(_SCORE_CACHE) >= _CACHE_SIZE:
        _SCORE_CACHE.pop(next(iter(_SCORE_CACHE)))
    _SCORE_CACHE[key] = scores
    return dict(scores)


def clear_score_cache() -> None:
    """Vide le cache des scores (après remplacement des couches)."""
    _SCORE_CACHE.clear()


def _flag(value: object) -> bool:
    """Booléen tolérant pour les tables lues depuis un CSV ou un GeoJSON."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    try:
        if bool(pd.isna(value)):
            return False
    except (TypeError, ValueError):
        pass
    return str(value).strip().casefold() in {"1", "true", "vrai", "oui", "yes", "y", "v"}


def _row_value(row: object, colonne: str) -> object:
    """Valeur d'une ligne ``Series`` ou d'un mapping, sans exception."""
    if isinstance(row, Mapping):
        return row.get(colonne)
    try:
        return row[colonne]  # type: ignore[index]
    except (KeyError, TypeError, IndexError):
        return None


def sensitive_motif(row: object) -> str:
    """Motif d'une route sensible, déduit des deux indicateurs de terrain.

    Les suffixes de ``motif_risque`` (par exemple « + Susceptibilité Très
    élevée ») ne changent pas la catégorie : seule la combinaison crue
    Sentinel-1 / croisement d'oued est retenue. Une arête marquée sensible
    sans aucun des deux indicateurs reste « Point sensible ».
    """
    s1 = _flag(_row_value(row, "s1_inonde"))
    oued = _flag(_row_value(row, "croise_oued"))
    if s1 and oued:
        return SENSITIVE_MOTIF_BOTH
    if s1:
        return SENSITIVE_MOTIF_S1
    if oued:
        return SENSITIVE_MOTIF_OUED
    return SENSITIVE_MOTIF_OTHER


def sensitive_road_score(row: object) -> float:
    """Score 0-100 d'une route sensible, sans utiliser ``susc_sig_niveau``.

    ``point_sensible`` donne le score élevé ; ``s1_inonde`` ou ``croise_oued``
    seuls donnent le score intermédiaire ; les autres arêtes restent faibles.
    Le niveau de susceptibilité SIG n'entre jamais dans ce calcul : il classe
    69 % du réseau en « Très élevé » et ne discrimine donc pas les routes.
    """
    if _flag(_row_value(row, "point_sensible")):
        return SENSITIVE_SCORE_HIGH
    if _flag(_row_value(row, "s1_inonde")) or _flag(_row_value(row, "croise_oued")):
        return SENSITIVE_SCORE_INTERMEDIATE
    return SENSITIVE_SCORE_LOW


def sensitive_roads_scores(
    graph: nx.MultiDiGraph, table: pd.DataFrame | None
) -> dict[EdgeKey, float]:
    """Scores de la méthode « Routes sensibles (Pack 3) » par arête du graphe.

    Seules les arêtes présentes dans le graphe reçoivent un score ; une clé
    absente du réseau est ignorée, sans invention de tronçon.
    """
    if table is None or table.empty:
        return {}
    scores: dict[EdgeKey, float] = {}
    for index, row in table.iterrows():
        try:
            u, v, key = (int(index[0]), int(index[1]), int(index[2]))
        except (TypeError, ValueError, IndexError):
            continue
        if not graph.has_edge(u, v, key):
            continue
        scores[(u, v, key)] = sensitive_road_score(row)
    return scores


def sensitive_roads_rows(table: pd.DataFrame | None) -> pd.DataFrame:
    """Lignes réellement marquées ``point_sensible`` (jamais inventées)."""
    if table is None or table.empty or "point_sensible" not in table.columns:
        return pd.DataFrame(columns=table.columns if table is not None else ())
    return table.loc[table["point_sensible"].map(_flag)].copy()


def sensitive_segment_count(table: pd.DataFrame | None) -> int:
    """Nombre de tronçons sensibles **physiques** (double sens compté une fois)."""
    rows = sensitive_roads_rows(table)
    return len({frozenset((int(index[0]), int(index[1]))) for index in rows.index})


def sensitive_motif_counts(table: pd.DataFrame | None) -> dict[str, int]:
    """Nombre de tronçons physiques par motif, pour la légende FloodMap."""
    comptes = {
        SENSITIVE_MOTIF_S1: set(),
        SENSITIVE_MOTIF_OUED: set(),
        SENSITIVE_MOTIF_BOTH: set(),
        SENSITIVE_MOTIF_OTHER: set(),
    }
    for index, row in sensitive_roads_rows(table).iterrows():
        comptes.setdefault(sensitive_motif(row), set()).add(
            frozenset((int(index[0]), int(index[1])))
        )
    return {motif: len(segments) for motif, segments in comptes.items()}


def sensitive_roads_near_village(
    graph: nx.MultiDiGraph,
    table: pd.DataFrame | None,
    lat: float,
    lon: float,
    radius_km: float = 4.0,
) -> int:
    """Nombre de tronçons sensibles physiques à moins de ``radius_km``.

    Le milieu de chaque arête (géométrie OSM ou extrémités) est comparé au
    village. Chaque route à double sens n'est comptée qu'une fois.
    """
    vus: set[frozenset[int]] = set()
    for index in sensitive_roads_rows(table).index:
        u, v, key = int(index[0]), int(index[1]), int(index[2])
        reference = frozenset((u, v))
        if reference in vus:
            continue
        data = graph.get_edge_data(u, v, key)
        if data is None:
            data = graph.get_edge_data(v, u, key)
        if data is None or u not in graph.nodes or v not in graph.nodes:
            continue
        milieu_lat, milieu_lon = _edge_midpoint(graph, u, v, data)
        if haversine_km(lat, lon, milieu_lat, milieu_lon) <= radius_km:
            vus.add(reference)
    return len(vus)


_HASH_CACHE: dict[str, str] = {}


def _sha256_fichier(path: object) -> str:
    """SHA-256 du contenu d'un fichier, calculé par blocs de 1 Mo (mis en cache)."""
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


def _gis_files_fingerprint(gis_dir: object = None) -> str:
    """Empreinte (SHA-256 du contenu) des geojson de la Géoinformation.

    ``gis_dir`` peut être un chemin (str/Path) ; à défaut, ``data/gis`` est
    utilisé. Renvoie un hexdigest stable même si le dossier est absent. Les
    hash sont mis en mémoire pour ne pas être recalculés à chaque page.
    """
    from pathlib import Path

    if gis_dir is None:
        gis_dir = DATA_DIR / "gis"
    gis_dir = Path(gis_dir)
    parts: list[str] = []
    try:
        if gis_dir.exists() and gis_dir.is_dir():
            for path in sorted(gis_dir.glob("*.geojson")):
                try:
                    parts.append(f"{path.name}:{_sha256_fichier(path)}")
                except OSError:
                    continue
    except OSError:
        pass
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()


def _risk_cache_signature(
    graph: nx.MultiDiGraph,
    zones: list[FloodZone],
    corridor: object | None,
    gis_dir: object = None,
    method: str | None = None,
) -> str:
    """Empreinte du graphe, des zones, du corridor et des geojson, pour valider
    le cache disque."""
    parts = [
        "risk_cache_v2",
        method or ("polygones" if _polygon_mode(zones) else "demonstration"),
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
        _signature(zones, corridor),
        _gis_files_fingerprint(gis_dir),
    ]
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()


def _read_risk_cache(signature: str, cache_path: Path) -> dict[EdgeKey, float] | None:
    """Relit les scores si le fichier de cache correspond aux données."""
    if not cache_path.exists():
        return None
    try:
        with cache_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            return None
        if data.get("signature") != signature:
            return None
        brut = data.get("scores")
        if not isinstance(brut, dict):
            return None
        scores: dict[EdgeKey, float] = {}
        for cle, valeur in brut.items():
            morceaux = str(cle).split(",")
            if len(morceaux) != 3:
                return None
            try:
                u, v, key = int(morceaux[0]), int(morceaux[1]), int(morceaux[2])
                scores[(u, v, key)] = float(valeur)
            except (TypeError, ValueError):
                return None
        if not scores:
            return None
        return scores
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def _write_risk_cache(
    scores: dict[EdgeKey, float], signature: str, cache_path: Path
) -> None:
    """Écrit les scores et leur signature dans le cache disque."""
    if not scores:
        return
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "signature": signature,
            "scores": {f"{u},{v},{key}": float(score) for (u, v, key), score in scores.items()},
        }
        cache_path.write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
    except OSError:
        return


def road_risk_score(
    graph: nx.MultiDiGraph,
    susceptibility: Iterable[FloodZone],
    corridor: object | None = None,
    *,
    use_cache: bool = True,
    cache_path: Path | None = None,
    gis_dir: object = None,
) -> dict[EdgeKey, float]:
    """Score RoadRisk 0-100 des tronçons évalués.

    Avec des polygones (couche de la Géoinformation), le tronçon prend le score
    du niveau le plus élevé touché par son milieu ou ses extrémités, modulé par
    le type de route à l'intérieur de la classe de ce niveau. Sans polygone
    (zones de démonstration), l'ancienne interpolation IDW s'applique.

    :param graph: graphe routier.
    :param susceptibility: zones de susceptibilité (polygones ou cercles).
    :param corridor: emprise du corridor ; si elle est fournie, les tronçons
        dont le milieu en sort ne sont pas évalués.
    :return: scores par tronçon ``(u, v, key)``. Les tronçons hors corridor,
        ou hors de toute zone, sont **absents** du dictionnaire : ils sont
        « non évalués » (voir :func:`unassessed_segment_count`).
    """
    zones = list(susceptibility)
    cle = (
        id(graph),
        graph.number_of_nodes(),
        graph.number_of_edges(),
        _signature(zones, corridor),
        _gis_files_fingerprint(gis_dir),
    )
    cached = _SCORE_CACHE.get(cle)
    if cached is not None:
        return dict(cached)

    chemin_cache = cache_path or RISK_CACHE_PATH
    signature_disque = _risk_cache_signature(graph, zones, corridor, gis_dir=gis_dir)
    if use_cache:
        disque = _read_risk_cache(signature_disque, chemin_cache)
        if disque is not None:
            _remember(cle, disque)
            return dict(disque)

    if _polygon_mode(zones):
        scores = _polygon_scores(graph, zones, corridor)
    else:
        scores = _demo_scores(graph, zones)
    if use_cache:
        _write_risk_cache(scores, signature_disque, chemin_cache)
    return _remember(cle, scores)


def assessed_segment_count(scores: Mapping[EdgeKey, float]) -> int:
    """Nombre de tronçons physiques évalués (chaque route comptée une fois)."""
    return len({frozenset((u, v)) for u, v, _key in scores})


def unassessed_segment_count(
    graph: nx.MultiDiGraph, scores: Mapping[EdgeKey, float]
) -> int:
    """Nombre de tronçons physiques sans score (« non évalués »)."""
    total = len({frozenset((u, v)) for u, v, _key in graph.edges(keys=True)})
    return max(0, total - assessed_segment_count(scores))


def risk_class(score: float) -> str:
    """Classe de risque (« Faible » … « Très élevé ») d'un score 0-100.

    Les classes sont des intervalles entiers : un score décimal comme 49,7
    reste « Moyen » (les pages annoncent « score ≥ 50 » pour le risque élevé),
    et 74,9 reste « Élevé » — sans faille entre deux classes.
    """
    if score != score:  # NaN : tronçon non évalué, aucune classe inventée
        return UNASSESSED_LABEL
    for name, low, high in RISK_CLASSES:
        if low <= score < high + 1:
            return name
    return "Très élevé" if score > 100 else "Faible"


def risk_counts(scores: Mapping[EdgeKey, float]) -> dict[str, int]:
    """Nombre de tronçons physiques par classe de risque.

    Un tronçon bidirectionnel (deux arêtes orientées) n'est compté qu'une
    fois : la classe retenue est celle du score le plus élevé parmi ses
    sens, pour ne pas sous-estimer l'exposition. Le total correspond donc
    au nombre de tronçons physiques, comme ``assessed_segment_count``.
    """
    counts = {name: 0 for name, _low, _high in RISK_CLASSES}
    par_segment: dict[frozenset[int], float] = {}
    for (u, v, _key), score in scores.items():
        reference = frozenset((u, v))
        par_segment[reference] = max(
            par_segment.get(reference, float("-inf")), float(score)
        )
    for score in par_segment.values():
        classe = risk_class(score)
        counts[classe] = counts.get(classe, 0) + 1
    return counts


def high_risk_count(scores: Mapping[EdgeKey, float]) -> int:
    """Nombre de tronçons en classes « Élevé » et « Très élevé »."""
    counts = risk_counts(scores)
    return counts["Élevé"] + counts["Très élevé"]
