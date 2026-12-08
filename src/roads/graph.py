"""Chargement du graphe routier, rattachement des villages et fermetures.

Le graphe réel est un MultiDiGraph OSMnx sauvegardé dans ``data/graph.graphml``
par ``scripts/build_graph.py``. S'il est absent — ou illisible — un graphe de
démonstration couvrant le corridor est construit pour que le moteur reste
utilisable, et un avertissement jaune est affiché dans Streamlit.

Un tronçon est identifié par ``(u, v, key)``.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import pickle
import re
import sys
import warnings
from pathlib import Path
from typing import Final, Mapping

import networkx as nx
import pandas as pd
import streamlit as st

from ..chemins import chemin_env
from .speeds import add_travel_times, haversine_km

#: Racine du projet (dossier ``meteoguard/``).
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
DATA_DIR: Final[Path] = PROJECT_ROOT / "data"
GRAPH_PATH: Final[Path] = DATA_DIR / "graph.graphml"
#: Cache pickle du graphe, écrit à côté du GraphML (``data/graph.pkl``).
GRAPH_CACHE_PATH: Final[Path] = chemin_env(
    "METEOGUARD_GRAPH_CACHE_PATH", GRAPH_PATH.with_suffix(".pkl")
)
VILLAGES_PATH: Final[Path] = DATA_DIR / "villages.csv"

#: Version du format de cache : à incrémenter si la structure change.
_GRAPH_CACHE_VERSION: Final[int] = 2

#: Identifiant d'une arête orientée : (nœud de départ, nœud d'arrivée, clé).
EdgeKey = tuple[int, int, int]


class Destination(tuple):
    """Destination de référence : coordonnées et accrochage optionnel.

    La valeur reste un couple ``(latitude, longitude)`` pour les appelants
    existants ; ``noeud_acces`` et ``justification`` sont des attributs
    optionnels. Si ``noeud_acces`` est renseigné, le moteur utilise ce nœud
    OSM au lieu du nœud le plus proche.
    """

    def __new__(
        cls,
        lat: float,
        lon: float,
        noeud_acces: int | None = None,
        justification: str = "",
    ) -> "Destination":
        instance = super().__new__(cls, (float(lat), float(lon)))
        instance.noeud_acces = (
            None if noeud_acces is None else int(noeud_acces)
        )
        instance.justification = str(justification)
        return instance

    @property
    def lat(self) -> float:
        return float(self[0])

    @property
    def lon(self) -> float:
        return float(self[1])

#: Boîte englobante du corridor : (lat_min, lon_min, lat_max, lon_max).
ZONE_BOUNDS: Final[tuple[float, float, float, float]] = (35.45, -5.65, 36.00, -5.15)

#: Destinations de référence : nom -> coordonnées et accrochage optionnel.
DESTINATIONS: Final[dict[str, Destination]] = {
    "Tétouan": Destination(
        35.5730,
        -5.3720,
        noeud_acces=658745898,
        justification="Nœud sur axe secondaire (Av. Al Jazaer). À confirmer par la Géoinformation.",
    ),
    "Port de Tanger Med": Destination(
        35.8850,
        -5.5050,
        noeud_acces=4001932238,
        justification="Accès près du Tanger Med Port Center. À confirmer par la Géoinformation.",
    ),
    "Hôpital de Tétouan": Destination(35.573265, -5.355674),  # Coordonnées à confirmer avec la Géoinformation (validation prévue avant le 14/12)
}

_EARTH_RADIUS_KM: Final[float] = 6371.0088

#: Sommets du graphe de démonstration : nom -> (latitude, longitude).
#: Les villages reprennent ``data/villages.csv``, plus le port.
_DEMO_PLACES: Final[dict[str, tuple[float, float]]] = {
    "Port de Tanger Med": (35.8850, -5.5050),
    "Ksar Sghir": (35.8420, -5.5510),
    "Ksar El Majaz": (35.8150, -5.4700),
    "Fnideq": (35.8490, -5.3570),
    "Belyounech": (35.8990, -5.3900),
    "M'diq": (35.6850, -5.3250),
    "Martil": (35.6160, -5.2760),
    "Zaitoune": (35.6000, -5.3600),
    "Tétouan": (35.5730, -5.3720),
    "Hôpital de Tétouan": (35.573265, -5.355674),
    "Allyene": (35.6500, -5.4100),
    "Melloussa": (35.7800, -5.6400),
    "Gueznaia": (35.7350, -5.6350),
    "Jouamaa": (35.6600, -5.5100),
    "Bni Idder": (35.7000, -5.4700),
    "Mallalienne": (35.6350, -5.4300),
    "Saddina": (35.6300, -5.4500),
    "Bni Harchen": (35.5200, -5.3500),
    "Aïn Lahsan": (35.5500, -5.3000),
    "Souk Kdim": (35.5200, -5.4000),
    "Al Hamra": (35.5600, -5.5000),
    "Bni Saïd": (35.5000, -5.4200),
}

#: Routes du graphe de démonstration : (départ, arrivée, tag highway, nom).
#: Le réseau mélange autoroute, nationales, routes secondaires et pistes afin
#: que les fermetures créent de vrais détours (coastal N13 contre A7/R412).
_DEMO_ROADS: Final[tuple[tuple[str, str, str, str], ...]] = (
    # Corridor littoral — N13.
    ("Port de Tanger Med", "Ksar Sghir", "trunk", "N13"),
    ("Ksar Sghir", "Ksar El Majaz", "primary", "N13"),
    ("Ksar El Majaz", "Fnideq", "primary", "N13"),
    ("Fnideq", "M'diq", "primary", "N13"),
    ("M'diq", "Martil", "primary", "N13"),
    ("Martil", "Tétouan", "secondary", "N13"),
    # Corridor intérieur — A7 puis R412.
    ("Port de Tanger Med", "Melloussa", "motorway", "A7"),
    ("Melloussa", "Gueznaia", "motorway", "A7"),
    ("Gueznaia", "Jouamaa", "secondary", "R412"),
    ("Jouamaa", "Bni Idder", "secondary", "R412"),
    ("Bni Idder", "Mallalienne", "secondary", "R412"),
    ("Mallalienne", "Tétouan", "secondary", "R412"),
    # Liaisons transversales.
    ("Ksar Sghir", "Bni Idder", "tertiary", "R408"),
    ("Fnideq", "Allyene", "tertiary", "R418"),
    ("Allyene", "Martil", "tertiary", "R418"),
    ("M'diq", "Allyene", "tertiary", "R417"),
    ("Allyene", "Tétouan", "tertiary", "R417"),
    ("Al Hamra", "Tétouan", "secondary", "R445"),
    # Dessertes de villages.
    ("Fnideq", "Belyounech", "track", "P4705"),
    ("Martil", "Zaitoune", "residential", "P4705"),
    ("Mallalienne", "Saddina", "residential", "P4712"),
    ("Tétouan", "Bni Harchen", "residential", "P4718"),
    ("Tétouan", "Hôpital de Tétouan", "residential", "P4720"),
    ("Tétouan", "Aïn Lahsan", "residential", "P4706"),
    ("Al Hamra", "Souk Kdim", "residential", "P4709"),
    ("Souk Kdim", "Bni Saïd", "residential", "P4710"),
)


def _build_demo_graph() -> nx.MultiDiGraph:
    """Construit le graphe de démonstration du corridor.

    Chaque route est ajoutée dans les deux sens ; les longueurs sont approchées
    par la distance à vol d'oiseau multipliée par un facteur de sinuosité.
    """
    graph = nx.MultiDiGraph(name="MeteoGuard TTA — graphe de démonstration")
    node_ids: dict[str, int] = {}
    for node_id, (name, (lat, lon)) in enumerate(_DEMO_PLACES.items()):
        node_ids[name] = node_id
        graph.add_node(node_id, x=lon, y=lat, nom=name)

    for start, end, highway, road_name in _DEMO_ROADS:
        u, v = node_ids[start], node_ids[end]
        start_lat, start_lon = _DEMO_PLACES[start]
        end_lat, end_lon = _DEMO_PLACES[end]
        length_m = 1000.0 * haversine_km(start_lat, start_lon, end_lat, end_lon) * 1.3
        for origin, target in ((u, v), (v, u)):
            graph.add_edge(
                origin,
                target,
                highway=highway,
                name=road_name,
                length=length_m,
                oneway=False,
            )

    graph.graph.update(crs="epsg:4326", source="demo")
    return add_travel_times(graph)


def _has_travel_times(graph: nx.MultiDiGraph) -> bool:
    """Indique si toutes les arêtes portent déjà un temps de trajet."""
    return all("travel_time" in data for _, _, _, data in graph.edges(keys=True, data=True))


def ensure_travel_times(graph: nx.MultiDiGraph) -> nx.MultiDiGraph:
    """Ajoute les temps de trajet manquants, une seule fois par graphe.

    Les fonctions du moteur supposent toutes l'attribut ``travel_time``. Un
    graphe construit à la main ou chargé par un autre outil ne le porte pas
    forcément : ce garde-fou évite une ``NetworkXError`` (attribut de poids
    inconnu) et permet au calcul de continuer. Le graphe est enrichi en place,
    comme lors du chargement OSM.
    """
    if graph.graph.get("_travel_times_ok"):
        return graph
    if graph.number_of_edges() and not _has_travel_times(graph):
        add_travel_times(graph)
    graph.graph["_travel_times_ok"] = True
    return graph


def _in_streamlit() -> bool:
    """Vrai si l'appel provient d'un script Streamlit (et non d'un test terminal)."""
    try:
        from streamlit import runtime
    except ImportError:
        return False
    try:
        return bool(runtime.exists())
    except (AttributeError, RuntimeError):
        return False


#: Texte du bandeau de démonstration, partagé par toutes les pages.
DEMO_MESSAGE: Final[str] = (
    "Graphe de démonstration utilisé : `data/graph.graphml` est absent. "
    "Lancez `python scripts/build_graph.py` pour télécharger le réseau réel "
    "depuis OpenStreetMap."
)


def demo_warning_message(graph: nx.MultiDiGraph) -> str | None:
    """Message du bandeau jaune, ou ``None`` si le graphe réel est utilisé."""
    if not is_demo(graph):
        return None
    message = DEMO_MESSAGE
    error = graph.graph.get("source_error")
    if error:
        message += f" Lecture impossible du fichier existant : {error}."
    return message


def _warn_demo(graph: nx.MultiDiGraph) -> None:
    """Affiche l'avertissement jaune : le graphe réel n'est pas disponible."""
    if not _in_streamlit():
        return
    message = demo_warning_message(graph)
    if message:
        st.warning(message)


def _graph_fingerprint(path: Path) -> tuple[int, int]:
    """Empreinte légère du GraphML : taille et date de modification (nanosecondes)."""
    stat = path.stat()
    return (int(stat.st_size), int(stat.st_mtime_ns))


#: Suffixe du JSON d'empreintes associé au cache (``data/graph.pkl.json``).
GRAPH_CACHE_MANIFEST_SUFFIX: Final[str] = ".json"


def _sha256_file(path: Path, *, block_size: int = 1024 * 1024) -> str:
    """SHA-256 d'un fichier, lu par blocs de 1 Mo."""
    digest = hashlib.sha256()
    with path.open("rb") as fichier:
        for bloc in iter(lambda: fichier.read(block_size), b""):
            digest.update(bloc)
    return digest.hexdigest()


def _manifest_path(cache_path: Path) -> Path:
    """Chemin du JSON d'empreintes associé à un cache pickle."""
    return cache_path.with_name(cache_path.name + GRAPH_CACHE_MANIFEST_SUFFIX)


def _read_graph_cache(graph_path: Path, cache_path: Path) -> nx.MultiDiGraph | None:
    """Graphe relu du cache pickle, ou ``None`` si le cache n'est pas vérifié.

    Le JSON ``graph.pkl.json`` doit exister et correspondre exactement :
    version du cache, version de Python, version de NetworkX, SHA-256 du
    GraphML et SHA-256 du fichier pkl. Les deux empreintes sont recalculées
    ici, avant tout ``pickle.load`` : un pkl modifié, tronqué ou périmé n'est
    jamais désérialisé.

    Limite honnête : cette vérification protège contre les caches périmés,
    tronqués ou modifiés par erreur (ou par un programme tiers qui ne réécrit
    pas le JSON). Elle ne protège pas contre quelqu'un qui peut écrire à la
    fois le pkl et son JSON : il pourrait fournir des empreintes cohérentes
    avec un pkl malveillant. Ce n'est pas une barrière de sécurité contre un
    accès en écriture au dossier ``data/``.
    """
    manifest_path = _manifest_path(cache_path)
    if not cache_path.exists() or not manifest_path.exists():
        return None

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            return None
        if manifest.get("version") != _GRAPH_CACHE_VERSION:
            return None
        if tuple(manifest.get("python", ())) != tuple(sys.version_info[:2]):
            return None
        if manifest.get("networkx") != nx.__version__:
            return None
        # Empreintes recalculées par blocs de 1 Mo, avant toute désérialisation.
        if manifest.get("graphml_sha256") != _sha256_file(graph_path):
            return None
        if manifest.get("pkl_sha256") != _sha256_file(cache_path):
            return None
    except (OSError, TypeError, ValueError):
        return None

    try:
        with cache_path.open("rb") as fichier:
            payload = pickle.load(fichier)
        if not isinstance(payload, dict):
            return None
        if payload.get("version") != _GRAPH_CACHE_VERSION:
            return None
        if tuple(payload.get("python", ())) != tuple(sys.version_info[:2]):
            return None
        if payload.get("networkx") != nx.__version__:
            return None
        graph = payload.get("graph")
        if not isinstance(graph, nx.MultiDiGraph):
            return None
        return graph
    except Exception:  # noqa: BLE001 — cache illisible : repli sur le GraphML
        return None


def _write_graph_cache(
    cache_path: Path, graph: nx.MultiDiGraph, graphml_sha256: str
) -> None:
    """Écrit le pkl et son JSON d'empreintes de façon atomique.

    Le JSON n'est publié qu'après le pkl, et seulement si les deux écritures
    ont réussi : un échec (dossier en lecture seule par exemple) n'est pas
    bloquant et laisse le cache précédent intact.
    """
    payload = {
        "version": _GRAPH_CACHE_VERSION,
        "python": list(sys.version_info[:2]),
        "networkx": nx.__version__,
        "graph": graph,
    }
    manifest_path = _manifest_path(cache_path)
    temporaire_pkl = cache_path.with_name(cache_path.name + ".tmp")
    temporaire_json = manifest_path.with_name(manifest_path.name + ".tmp")
    try:
        with temporaire_pkl.open("wb") as fichier:
            pickle.dump(payload, fichier, protocol=pickle.HIGHEST_PROTOCOL)
        manifest = {
            "version": _GRAPH_CACHE_VERSION,
            "python": list(sys.version_info[:2]),
            "networkx": nx.__version__,
            "graphml_sha256": graphml_sha256,
            "pkl_sha256": _sha256_file(temporaire_pkl),
        }
        temporaire_json.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        os.replace(temporaire_pkl, cache_path)
        os.replace(temporaire_json, manifest_path)
    except Exception:  # noqa: BLE001 — dossier en lecture seule par exemple
        for temporaire in (temporaire_pkl, temporaire_json):
            try:
                temporaire.unlink(missing_ok=True)
            except OSError:
                pass


@st.cache_resource(show_spinner=False)
def _load_graph_cached(path: str | None = None) -> nx.MultiDiGraph:
    """Lit le graphe via son cache pickle, sinon le GraphML, sinon la démo.

    Le cache binaire (``data/graph.pkl``) évite de relire les 27 Mo de GraphML
    à chaque démarrage. Il n'est relu que si son JSON d'empreintes
    (``data/graph.pkl.json``) confirme la version du cache, la version de
    Python, la version de NetworkX et les SHA-256 du GraphML et du pkl ; un
    cache périmé, tronqué ou modifié est ignoré et reconstruit. Le GraphML
    reste la source de vérité. Voir ``_read_graph_cache`` pour la limite de
    cette vérification.
    """
    graph_path = Path(path) if path else GRAPH_PATH
    if not graph_path.exists():
        demo = _build_demo_graph()
        demo.graph.update(
            source_path=str(graph_path),
            source_size=0,
            source_mtime_ns=0,
        )
        return demo

    try:
        fingerprint: tuple[int, int] | None = _graph_fingerprint(graph_path)
    except OSError:
        fingerprint = None
    try:
        graphml_sha256: str | None = _sha256_file(graph_path)
    except OSError:
        graphml_sha256 = None

    cache_path = (
        GRAPH_CACHE_PATH if path is None else graph_path.with_suffix(".pkl")
    )
    cached = _read_graph_cache(graph_path, cache_path)
    if cached is not None:
        add_travel_times(cached)
        cached.graph.update(
            source="osm",
            source_path=str(graph_path),
            source_size=fingerprint[0] if fingerprint is not None else 0,
            source_mtime_ns=fingerprint[1] if fingerprint is not None else 0,
        )
        return cached

    try:
        import osmnx as ox  # import local : OSMnx ne sert qu'à la lecture

        graph = ox.load_graphml(graph_path)
        add_travel_times(graph)
        graph.graph.update(
            source="osm",
            source_path=str(graph_path),
            source_size=fingerprint[0] if fingerprint is not None else 0,
            source_mtime_ns=fingerprint[1] if fingerprint is not None else 0,
        )
        if graphml_sha256 is not None:
            _write_graph_cache(cache_path, graph, graphml_sha256)
        return graph
    except Exception as error:  # noqa: BLE001 — bascule volontaire sur la démo
        demo = _build_demo_graph()
        demo.graph["source_error"] = f"{type(error).__name__}: {error}"
        demo.graph.update(
            source_path=str(graph_path),
            source_size=fingerprint[0] if fingerprint is not None else 0,
            source_mtime_ns=fingerprint[1] if fingerprint is not None else 0,
        )
        return demo


def load_graph(path: str | Path | None = None, *, warn: bool = True) -> nx.MultiDiGraph:
    """Charge le graphe routier (réel ou de démonstration) mis en cache.

    Le graphe est lu une seule fois par processus via ``st.cache_resource``.
    L'avertissement de démonstration est affiché lorsque ``warn`` est vrai ;
    ``app.py`` l'affiche une seule fois via ``demo_banner``, donc les pages
    passent ``warn=False``.
    """
    graph = _load_graph_cached(str(path) if path is not None else None)
    if warn and is_demo(graph):
        _warn_demo(graph)
    return graph


def is_demo(graph: nx.MultiDiGraph) -> bool:
    """Vrai si le graphe courant est le graphe de démonstration."""
    return graph.graph.get("source") == "demo"


@st.cache_data(show_spinner=False)
def load_villages(path: str | Path | None = None) -> pd.DataFrame:
    """Charge ``data/villages.csv`` (colonnes nom, lat, lon, population).

    Seules ``nom``, ``lat`` et ``lon`` sont obligatoires : le fichier peut être
    remplacé par les données réelles de Géoinformation sans toucher au code.
    """
    csv_path = Path(path) if path is not None else VILLAGES_PATH
    if not csv_path.exists():
        return pd.DataFrame(columns=["nom", "lat", "lon", "population"])

    try:
        villages = pd.read_csv(csv_path, dtype={"population": "Float64"})
    except (OSError, ValueError, pd.errors.ParserError, pd.errors.EmptyDataError):
        # Fichier vide ou illisible : la plateforme reste utilisable.
        warnings.warn(
            f"Fichier des villages illisible ({csv_path.name}) : liste vide utilisée.",
            UserWarning,
            stacklevel=2,
        )
        return pd.DataFrame(columns=["nom", "lat", "lon", "population"])
    missing = {"nom", "lat", "lon"} - set(villages.columns)
    if missing:
        warnings.warn(
            f"Colonnes manquantes dans {csv_path.name} : {sorted(missing)}. "
            "Liste des villages vide utilisée.",
            UserWarning,
            stacklevel=2,
        )
        return pd.DataFrame(columns=["nom", "lat", "lon", "population"])
    if "population" not in villages.columns:
        villages["population"] = pd.NA

    villages["lat"] = pd.to_numeric(villages["lat"], errors="coerce")
    villages["lon"] = pd.to_numeric(villages["lon"], errors="coerce")
    villages = villages.dropna(subset=["lat", "lon"]).reset_index(drop=True)
    return villages[["nom", "lat", "lon", "population"]]


def nearest_node(graph: nx.MultiDiGraph, lat: float, lon: float) -> int:
    """Nœud du graphe le plus proche d'un point géographique."""
    if graph.number_of_nodes() == 0:
        raise ValueError("Le graphe ne contient aucun nœud.")

    best_node: int | None = None
    best_distance = float("inf")
    for node, data in graph.nodes(data=True):
        try:
            node_lat, node_lon = float(data["y"]), float(data["x"])
        except (KeyError, TypeError, ValueError):
            continue
        distance = haversine_km(lat, lon, node_lat, node_lon)
        if distance < best_distance:
            best_distance = distance
            best_node = node
    if best_node is None:
        raise ValueError(
            "Aucun nœud routier avec des coordonnées valides n'est disponible."
        )
    return best_node


#: Seuil d'alerte (mètres) au-delà duquel un rattachement est à vérifier.
SEUIL_RATTACHEMENT_M: Final[float] = 1000.0


def nearest_node_distance(
    graph: nx.MultiDiGraph, lat: float, lon: float
) -> tuple[int, float]:
    """Nœud le plus proche et distance en mètres."""
    node = nearest_node(graph, lat, lon)
    data = graph.nodes[node]
    distance_m = 1000.0 * haversine_km(lat, lon, float(data["y"]), float(data["x"]))
    return node, float(distance_m)


def rattachement_a_verifier(
    distance_m: float, seuil_m: float = SEUIL_RATTACHEMENT_M
) -> bool:
    """Vrai si la distance de rattachement dépasse le seuil d'alerte."""
    return float(distance_m) > float(seuil_m)


def statut_rattachement(
    distance_m: float, seuil_m: float = SEUIL_RATTACHEMENT_M
) -> str:
    """Statut lisible d'un rattachement (``ok`` ou à vérifier)."""
    if rattachement_a_verifier(distance_m, seuil_m):
        return "rattachement à vérifier"
    return "ok"


def snap_villages_distances(
    graph: nx.MultiDiGraph, villages: pd.DataFrame
) -> dict[str, tuple[int, float]]:
    """Nœud le plus proche et distance, en réutilisant le cache de rattachement."""
    if graph.number_of_nodes() == 0 or villages.empty:
        return {}
    noeuds = snap_villages(graph, villages)
    resultat = {}
    for row in villages.itertuples(index=False):
        nom = str(row.nom)
        node = noeuds[nom]
        data = graph.nodes[node]
        distance_m = 1000.0 * haversine_km(
            float(row.lat), float(row.lon), float(data["y"]), float(data["x"])
        )
        resultat[nom] = (node, float(distance_m))
    return resultat




def _valider_noeud_acces(
    graph: nx.MultiDiGraph, nom: str, noeud_acces: int
) -> int:
    """Vérifie qu'un nœud d'accès configuré existe dans le graphe."""
    try:
        identifiant = int(noeud_acces)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Destination {nom!r} : noeud_acces={noeud_acces!r} n'est pas "
            "un identifiant OSM entier."
        ) from exc
    if identifiant not in graph:
        raise ValueError(
            f"Destination {nom!r} : noeud_acces={identifiant} absent du "
            "graphe routier chargé."
        )
    return identifiant


def _destination_node(
    graph: nx.MultiDiGraph, nom: str, cible: object
) -> tuple[int, float]:
    """Nœud d'accès (imposé ou le plus proche) et distance au point."""
    lat = float(cible[0])  # type: ignore[index]
    lon = float(cible[1])  # type: ignore[index]
    noeud_acces = getattr(cible, "noeud_acces", None)
    # ``noeud_acces`` n'est appliqué que sur le graphe OSM réel : les graphes
    # de démonstration et les graphes synthétiques (tests, petits graphes)
    # n'ont pas ces nœuds OSM. On retombe alors sur le nœud le plus proche,
    # comme avant. Sur le graphe réel, un nœud imposé absent lève toujours
    # une erreur (voir ``_valider_noeud_acces``).
    if graph.graph.get("source") != "osm":
        noeud_acces = None
    if noeud_acces is None:
        return nearest_node_distance(graph, lat, lon)
    node = _valider_noeud_acces(graph, nom, noeud_acces)
    data = graph.nodes[node]
    distance_m = (
        haversine_km(lat, lon, float(data["y"]), float(data["x"])) * 1000.0
    )
    return node, distance_m


def snap_destinations_distances(graph, destinations=None):
    if graph.number_of_nodes() == 0:
        return {}
    cibles = destinations or DESTINATIONS
    resultat = {}
    for nom, cible in cibles.items():
        node, distance_m = _destination_node(graph, str(nom), cible)
        resultat[str(nom)] = (node, distance_m)
    return resultat




def snap_distances(graph, villages, destinations=None):
    resultat = {}
    resultat.update(snap_villages_distances(graph, villages))
    resultat.update(snap_destinations_distances(graph, destinations))
    return resultat




def villages_rattachement_douteux(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    seuil_m: float = SEUIL_RATTACHEMENT_M,
) -> pd.DataFrame:
    """Villages rattachés au réseau au-delà du seuil d'alerte.

    Renvoie ``nom``, ``noeud`` et ``distance_m`` pour chaque village dont la
    distance dépasse ``seuil_m``. Aucun rattachement n'est modifié.
    """
    rows = [
        {"nom": nom, "noeud": int(noeud), "distance_m": float(distance)}
        for nom, (noeud, distance) in snap_villages_distances(graph, villages).items()
        if float(distance) > float(seuil_m)
    ]
    return pd.DataFrame(rows, columns=["nom", "noeud", "distance_m"])


def rattachements_table(
    graph: nx.MultiDiGraph,
    villages: pd.DataFrame,
    destinations: Mapping[str, tuple[float, float]] | None = None,
    seuil_m: float = SEUIL_RATTACHEMENT_M,
) -> pd.DataFrame:
    """Table des rattachements villages et destinations, avec leur statut."""
    rows = []
    for nom, (node, distance_m) in snap_villages_distances(graph, villages).items():
        rows.append({"type": "village", "nom": nom, "noeud": node, "distance_m": distance_m, "statut": statut_rattachement(distance_m, seuil_m)})
    for nom, (node, distance_m) in snap_destinations_distances(graph, destinations).items():
        rows.append({"type": "destination", "nom": nom, "noeud": node, "distance_m": distance_m, "statut": statut_rattachement(distance_m, seuil_m)})
    return pd.DataFrame(rows, columns=["type", "nom", "noeud", "distance_m", "statut"])


# Cache mémoire du rattachement village -> nœud (calculé une seule fois).
_SNAP_CACHE: dict[tuple, dict[str, int]] = {}


def _graph_signature(graph: nx.MultiDiGraph) -> tuple[int, int, int]:
    """Signature légère du graphe, pour invalider le cache de rattachement."""
    return (id(graph), graph.number_of_nodes(), graph.number_of_edges())


def _noeud_village_tetouan(graph: nx.MultiDiGraph) -> int | None:
    """Nœud imposé pour le village « Tétouan », ou ``None``.

    Le village « Tétouan » partage le nœud d'accès imposé à la destination
    éponyme (voir ``DESTINATIONS["Tétouan"].noeud_acces`` et sa justification) :
    l'accrochage par le nœud le plus proche dépendait d'une rue résidentielle
    en cul-de-sac, et faisait naître un détour artificiel de ~3,4 min entre le
    village et sa propre destination. Aligner les deux sur le même nœud garde
    les temps de trajet cohérents. Sans modifier ``data/villages.csv``.
    """
    cible = DESTINATIONS.get("Tétouan")
    noeud = getattr(cible, "noeud_acces", None) if cible is not None else None
    if noeud is None:
        return None
    try:
        identifiant = int(noeud)
    except (TypeError, ValueError):
        return None
    if identifiant not in graph:
        return None
    return identifiant


def snap_villages(graph: nx.MultiDiGraph, villages: pd.DataFrame) -> dict[str, int]:
    """Rattache chaque village à son nœud routier le plus proche.

    Le village « Tétouan » est rattaché au nœud imposé de la destination
    éponyme (voir ``_noeud_village_tetouan``). Le résultat est mémorisé : un
    même graphe et un même fichier de villages ne sont jamais rattachés deux
    fois.
    """
    if graph.number_of_nodes() == 0 or villages.empty:
        return {}
    key = (
        "villages",
        *_graph_signature(graph),
        tuple(zip(villages["nom"].astype(str), villages["lat"], villages["lon"])),
    )
    cached = _SNAP_CACHE.get(key)
    if cached is None:
        noeud_tetouan = _noeud_village_tetouan(graph)
        cached = {}
        for row in villages.itertuples(index=False):
            nom = str(row.nom)
            if nom == "Tétouan" and noeud_tetouan is not None:
                cached[nom] = noeud_tetouan
            else:
                cached[nom] = nearest_node(graph, float(row.lat), float(row.lon))
        _SNAP_CACHE[key] = cached
    return dict(cached)


def snap_destinations(
    graph: nx.MultiDiGraph,
    destinations: Mapping[str, tuple[float, float]] | None = None,
) -> dict[str, int]:
    """Rattache les destinations à leur nœud routier.

    ``noeud_acces`` impose un nœud OSM existant ; sinon le nœud le plus proche
    est utilisé, comme avant.
    """
    if graph.number_of_nodes() == 0:
        return {}
    cibles = destinations or DESTINATIONS
    key = (
        "destinations",
        *_graph_signature(graph),
        tuple(
            sorted(
                f"{nom}:{float(cible[0]):.5f}:{float(cible[1]):.5f}:"
                f"{getattr(cible, 'noeud_acces', None)}"
                for nom, cible in cibles.items()
            )
        ),
    )
    cached = _SNAP_CACHE.get(key)
    if cached is None:
        cached = {
            str(nom): _destination_node(graph, str(nom), cible)[0]
            for nom, cible in cibles.items()
        }
        _SNAP_CACHE[key] = cached
    return dict(cached)


def _local_xy(lat: float, lon: float, lat_ref: float, lon_ref: float) -> tuple[float, float]:
    """Projection locale équirectangulaire en km (précision suffisante ici)."""
    x = math.radians(lon - lon_ref) * _EARTH_RADIUS_KM * math.cos(math.radians(lat_ref))
    y = math.radians(lat - lat_ref) * _EARTH_RADIUS_KM
    return x, y


def _point_segment_distance(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    """Distance (km) d'un point au segment [a, b] dans le plan local."""
    dx, dy = bx - ax, by - ay
    if dx == 0.0 and dy == 0.0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


#: Boîtes englobantes des arêtes, calculées une fois par graphe.
_EDGE_BBOX_CACHE: dict[tuple, list[tuple[EdgeKey, float, float, float, float]]] = {}


def _edge_bboxes(graph: nx.MultiDiGraph) -> list[tuple[EdgeKey, float, float, float, float]]:
    """Liste ``(arête, lat_min, lon_min, lat_max, lon_max)`` pour un graphe."""
    cache_key = ("bboxes", *_graph_signature(graph))
    cached = _EDGE_BBOX_CACHE.get(cache_key)
    if cached is not None:
        return cached

    bboxes: list[tuple[EdgeKey, float, float, float, float]] = []
    for u, v, key, data in graph.edges(keys=True, data=True):
        geometry = data.get("geometry") if isinstance(data, Mapping) else None
        coords = list(geometry.coords) if geometry is not None and hasattr(geometry, "coords") else []
        if len(coords) >= 2:
            lons = [float(point[0]) for point in coords]
            lats = [float(point[1]) for point in coords]
        else:
            premier, second = graph.nodes[u], graph.nodes[v]
            lats = [float(premier["y"]), float(second["y"])]
            lons = [float(premier["x"]), float(second["x"])]
        bboxes.append(((u, v, key), min(lats), min(lons), max(lats), max(lons)))

    _EDGE_BBOX_CACHE[cache_key] = bboxes
    return bboxes


def nearest_edge(
    graph: nx.MultiDiGraph, lat: float, lon: float, max_distance_km: float = 1.0
) -> EdgeKey | None:
    """Tronçon orienté le plus proche d'un clic (lat, lon).

    Les arêtes sont d'abord présélectionnées par leur boîte englobante, dans un
    rayon de ``max_distance_km`` : sur 24 000 tronçons, seuls les tronçons
    proches du clic passent le calcul précis. Celui-ci se fait dans un plan
    local (km) autour du point cliqué, sans projeter le graphe. Renvoie
    ``None`` si le tronçon le plus proche est plus loin que la limite.
    """
    if graph.number_of_edges() == 0:
        return None

    delta_lat = max_distance_km / 111.0
    delta_lon = max_distance_km / (
        111.0 * max(0.05, math.cos(math.radians(lat)))
    )
    best_edge: EdgeKey | None = None
    best_distance = float("inf")
    for edge, lat_min, lon_min, lat_max, lon_max in _edge_bboxes(graph):
        if lat < lat_min - delta_lat or lat > lat_max + delta_lat:
            continue
        if lon < lon_min - delta_lon or lon > lon_max + delta_lon:
            continue
        u, v, key = edge
        data = graph.get_edge_data(u, v, key) or {}
        geometry = data.get("geometry") if isinstance(data, Mapping) else None
        if geometry is not None and hasattr(geometry, "coords"):
            coords = list(geometry.coords)
            distance = float("inf")
            for first, second in zip(coords, coords[1:]):
                ax, ay = _local_xy(float(first[1]), float(first[0]), lat, lon)
                bx, by = _local_xy(float(second[1]), float(second[0]), lat, lon)
                segment_distance = _point_segment_distance(0.0, 0.0, ax, ay, bx, by)
                if segment_distance < distance:
                    distance = segment_distance
            if not coords or len(coords) < 2:
                start, end = graph.nodes[u], graph.nodes[v]
                ax, ay = _local_xy(start["y"], start["x"], lat, lon)
                bx, by = _local_xy(end["y"], end["x"], lat, lon)
                distance = _point_segment_distance(0.0, 0.0, ax, ay, bx, by)
        else:
            start, end = graph.nodes[u], graph.nodes[v]
            ax, ay = _local_xy(start["y"], start["x"], lat, lon)
            bx, by = _local_xy(end["y"], end["x"], lat, lon)
            distance = _point_segment_distance(0.0, 0.0, ax, ay, bx, by)
        if distance < best_distance:
            best_distance = distance
            best_edge = (u, v, key)
    if best_edge is None or best_distance > max_distance_km:
        return None
    return best_edge


def canonical(edge: EdgeKey) -> EdgeKey:
    """Réordonne un tronçon pour que le sens ne crée pas de doublon."""
    u, v, key = edge
    return (u, v, key) if u <= v else (v, u, key)


#: Écritures arabes, retirées des libellés affichés : la partie latine suffit.
_ARABIC_SCRIPT: Final[re.Pattern[str]] = re.compile(
    "[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]+"
)

#: Libellés français de repli quand un tronçon n'a ni nom latin ni référence.
HIGHWAY_LABELS: Final[dict[str, str]] = {
    "motorway": "Autoroute",
    "motorway_link": "Bretelle d'autoroute",
    "trunk": "Voie rapide",
    "trunk_link": "Bretelle",
    "primary": "Route principale",
    "primary_link": "Bretelle",
    "secondary": "Route secondaire",
    "secondary_link": "Bretelle",
    "tertiary": "Route locale",
    "tertiary_link": "Bretelle",
    "busway": "Voie de bus",
    "residential": "Rue",
    "unclassified": "Route",
    "living_street": "Rue résidentielle",
    "track": "Piste",
    "service": "Voie de service",
}


def tag_values(value: object) -> list[str]:
    """Valeurs d'un tag OSM, dans l'ordre et sans doublon.

    Un tag peut être une liste ou un texte où les valeurs sont séparées par
    « | » (format OSMnx) ou « ; ». Les valeurs vides sont écartées.
    """
    if value is None:
        return []
    values = value if isinstance(value, (list, tuple, set)) else [value]
    parts: list[str] = []
    for item in values:
        for morceau in str(item).replace("|", ";").split(";"):
            texte = morceau.strip()
            if texte and texte not in parts:
                parts.append(texte)
    return parts


def short_road_name(value: object) -> str:
    """Partie latine d'un nom OSM bilingue, sinon le nom nettoyé.

    Les noms réels sont du type « Avenue 9 Avril شارع 9 أبريل » : la partie
    latine qui précède l'écriture arabe est conservée telle quelle. Si le nom
    commence par l'arabe, les caractères arabes sont retirés et ce qui reste de
    latin est gardé.
    """
    text = str(value)
    premier_arabe = _ARABIC_SCRIPT.search(text)
    if premier_arabe is not None and premier_arabe.start() > 0:
        texte = text[: premier_arabe.start()]
    else:
        texte = _ARABIC_SCRIPT.sub(" ", text)
    texte = " ".join(texte.split())
    return texte.strip(" -–—/·,;:")


def short_labels(value: object) -> list[str]:
    """Libellés courts d'un tag (partie latine), dans l'ordre et sans doublon."""
    labels: list[str] = []
    for part in tag_values(value):
        label = short_road_name(part)
        if label and label not in labels:
            labels.append(label)
    return labels


def highway_label(highway: object) -> str:
    """Libellé français d'un tag ``highway`` (listes et valeurs multiples)."""
    for value in tag_values(highway):
        if value.lower() in HIGHWAY_LABELS:
            return HIGHWAY_LABELS[value.lower()]
    return "Tronçon"


def edge_label(graph: nx.MultiDiGraph, edge: EdgeKey) -> str:
    """Libellé court et lisible d'un tronçon : « RN16 (12–34) ».

    La partie latine du nom OSM est privilégiée (« Avenue 9 Avril » plutôt que
    « Avenue 9 Avril شارع 9 أبريل »), sinon la référence (« RN16 »), sinon le
    type de route et l'identifiant (« Rue 12–34 »). Les listes sont
    dédoublonnées et jointes par « / ». Le graphe n'est jamais modifié.
    """
    u, v, key = edge
    data = graph.get_edge_data(u, v, key) or {}
    labels = short_labels(data.get("name")) or short_labels(data.get("ref"))
    if labels:
        return f"{' / '.join(labels)} ({u}–{v})"
    return f"{highway_label(data.get('highway'))} {u}–{v}"


def remove_edges(
    graph: nx.MultiDiGraph,
    edges: list[EdgeKey] | tuple[EdgeKey, ...],
    *,
    both_directions: bool = True,
) -> nx.MultiDiGraph:
    """Copie le graphe sans les tronçons fermés.

    Une fermeture supprime toutes les arêtes parallèles entre les deux nœuds,
    dans les deux sens : la route est bien coupée, pas seulement une voie.
    """
    edges_to_remove: list[EdgeKey] = []
    seen: set[EdgeKey] = set()
    for u, v, _key in edges:
        pairs = [(u, v), (v, u)] if both_directions else [(u, v)]
        for start, end in pairs:
            if not graph.has_edge(start, end):
                continue
            for key in list(graph[start][end]):
                edge = (start, end, key)
                if edge in seen:
                    continue
                seen.add(edge)
                edges_to_remove.append(edge)
    return nx.restricted_view(graph, nodes=[], edges=edges_to_remove)


def segment_count(graph: nx.MultiDiGraph) -> int:
    """Nombre de tronçons physiques (chaque route comptée une seule fois)."""
    return len({canonical((u, v, key)) for u, v, key in graph.edges(keys=True)})


def population_summary(villages: pd.DataFrame) -> str:
    """Population concernée, ou « non renseignée » si elle n'est pas saisie."""
    if "population" not in villages.columns:
        return "non renseignée"
    values = pd.to_numeric(villages["population"], errors="coerce").dropna()
    if values.empty or values.sum() <= 0:
        return "n.c."
    return f"{int(values.sum()):,}".replace(",", " ")
