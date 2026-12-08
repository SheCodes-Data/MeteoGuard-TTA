"""Chargement des couches GeoJSON de la Géoinformation (Pack 1).

Trois couches sont lues dans ``data/gis/`` :

* ``corridor_tta.geojson`` — emprise du corridor TTA (MultiPolygon WGS84) ;
* ``susceptibilite_sig.geojson`` — susceptibilité SIG multicritère, un
  polygone par niveau (champ ``niveau`` : Faible / Moyen / Élevé / Très élevé) ;
* ``susceptibilite_ml.geojson`` — susceptibilité Machine learning (même schéma,
  champ ``LSI``) ; à défaut, ``susceptibilite_ml_provisoire.geojson`` est lu et
  signalé comme provisoire.

La géométrie complète est conservée pour les calculs (surface, point
représentatif) ; ``display_geometry`` et ``SusceptibilityPolygon.geometry_affichee``
donnent une version simplifiée (tolérance ~0,0003°) pour l'affichage cartographique.

Chaque lecture est mise en cache et invalidée quand le fichier change (date de
modification et taille). Un fichier absent renvoie une valeur vide : les
appelants retombent alors sur les zones de démonstration.
"""

from __future__ import annotations

import json
import math
import unicodedata
import warnings
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Mapping

import pandas as pd
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.validation import make_valid

from ..roads.graph import DATA_DIR

#: Dossier des couches fournies par la Géoinformation.
DATA_GIS_DIR: Final[Path] = DATA_DIR / "gis"

#: Emprise du corridor TTA.
CORRIDOR_PATH: Final[Path] = DATA_GIS_DIR / "corridor_tta.geojson"
#: Susceptibilité SIG multicritère.
SIG_PATH: Final[Path] = DATA_GIS_DIR / "susceptibilite_sig.geojson"
#: Susceptibilité Machine learning (version définitive).
ML_PATH: Final[Path] = DATA_GIS_DIR / "susceptibilite_ml.geojson"
#: Susceptibilité Machine learning provisoire (géométries identiques au SIG).
ML_PROVISIONAL_PATH: Final[Path] = DATA_GIS_DIR / "susceptibilite_ml_provisoire.geojson"

#: Table attributaire des tronçons sensibles du Pack 3 (une ligne par arête orientée).
ROAD_RISK_PATH: Final[Path] = DATA_GIS_DIR / "troncons_risque_jointure.csv"
#: Emprise GeoJSON des routes sensibles du Pack 3 (une feature par arête orientée).
SENSITIVE_ROADS_PATH: Final[Path] = DATA_GIS_DIR / "points_sensibles_routes.geojson"

#: Colonnes attendues dans ``troncons_risque_jointure.csv``, dans l'ordre du fichier.
ROAD_RISK_COLUMNS: Final[tuple[str, ...]] = (
    "u",
    "v",
    "key",
    "name",
    "ref",
    "highway",
    "longueur_m",
    "susc_sig_niveau",
    "dist_oued_m",
    "croise_oued",
    "s1_freq_max",
    "s1_inonde",
    "point_sensible",
    "motif_risque",
)

#: Colonnes numériques de la table des tronçons sensibles.
ROAD_RISK_NUMERIC_COLUMNS: Final[tuple[str, ...]] = (
    "longueur_m",
    "dist_oued_m",
    "s1_freq_max",
)

#: Colonnes booléennes de la table des tronçons sensibles.
ROAD_RISK_BOOL_COLUMNS: Final[tuple[str, ...]] = (
    "croise_oued",
    "s1_inonde",
    "point_sensible",
)

#: Tolérance de simplification pour l'affichage, en degrés (~30 m).
DISPLAY_TOLERANCE_DEG: Final[float] = 0.0003

#: Niveaux de susceptibilité attendus dans les fichiers.
SUSCEPTIBILITY_LEVELS: Final[tuple[str, ...]] = (
    "Faible",
    "Moyen",
    "Élevé",
    "Très élevé",
)

#: Villages confirmés hors de l'emprise du corridor par la Géoinformation.
#: Le corridor ne sera pas élargi : ces villages restent hors corridor même
#: quand la couche d'emprise est absente.
HORS_CORRIDOR_VILLAGES: Final[tuple[str, ...]] = (
    "Melloussa",
    "Gueznaia",
    "Bni Harchen",
    "Aïn Lahsan",
    "Souk Kdim",
    "Al Hamra",
    "Bni Saïd",
)

#: Nom de la méthode SIG multicritère (colonne « méthode » de la couche).
SIG_METHOD: Final[str] = "SIG multicritère"
#: Nom de la méthode Machine learning.
ML_METHOD: Final[str] = "Machine learning"


@dataclass(frozen=True)
class SusceptibilityPolygon:
    """Polygone de susceptibilité, avec sa géométrie complète et simplifiée."""

    niveau: str
    methode: str
    geometry: BaseGeometry
    geometry_affichee: BaseGeometry
    provisoire: bool = False
    lsi: float | None = None

    @property
    def surface_km2(self) -> float:
        """Surface approchée du polygone, en km² (WGS84, approximation locale)."""
        return _surface_km2(self.geometry)

    @property
    def centre(self) -> tuple[float, float]:
        """Point représentatif du polygone, sous la forme ``(lat, lon)``."""
        point = self.geometry.representative_point()
        return float(point.y), float(point.x)


@dataclass(frozen=True)
class SusceptibilityLayer:
    """Couche lue : polygones, fichier source, caractère provisoire, niveaux ignorés."""

    method: str
    polygons: tuple[SusceptibilityPolygon, ...]
    path: Path | None = None
    provisoire: bool = False
    unknown_levels: tuple[str, ...] = ()


@dataclass(frozen=True)
class SensitiveRoad:
    """Route sensible lue dans le GeoJSON du Pack 3 (une arête orientée)."""

    u: int
    v: int
    key: int
    geometry: Mapping[str, Any]
    properties: Mapping[str, Any]

    @property
    def edge(self) -> tuple[int, int, int]:
        """Identifiant ``(u, v, key)`` de l'arête orientée."""
        return (self.u, self.v, self.key)


def _surface_km2(geometry: BaseGeometry) -> float:
    """Surface d'une géométrie en degrés carrés, convertie en km².

    Conversion locale : un degré de latitude vaut ~110,6 km et un degré de
    longitude ~111,3 km × cos(latitude). Suffisant pour une emprise indicative.
    """
    if geometry.is_empty:
        return 0.0
    latitude = float(geometry.centroid.y)
    km_par_degre_lat = 110.574
    km_par_degre_lon = 111.320 * abs(math.cos(math.radians(latitude)))
    return abs(float(geometry.area) * km_par_degre_lat * km_par_degre_lon)


def _cle_village(nom: object) -> str:
    """Clé de comparaison d'un nom de village : sans casse, accent ni ponctuation."""
    texte = unicodedata.normalize("NFKD", str(nom or ""))
    texte = "".join(caractere for caractere in texte if not unicodedata.combining(caractere))
    return "".join(caractere for caractere in texte.casefold() if caractere.isalnum())


def village_hors_corridor(nom: object) -> bool:
    """Vrai pour un village confirmé hors corridor (indépendant de la couche).

    La liste vient de la Géoinformation, qui a confirmé que le corridor ne sera
    pas élargi : ces villages n'ont donc jamais de niveau de susceptibilité.
    """
    return _cle_village(nom) in {
        _cle_village(village) for village in HORS_CORRIDOR_VILLAGES
    }


def normaliser_niveau(valeur: object) -> str | None:
    """Ramène un libellé de niveau à sa forme officielle.

    « Modéré » (et ses variantes de casse et d'accents) est traité comme
    « Moyen » ; la comparaison ignore casse, accents et tirets. Renvoie
    ``None`` si le niveau est absent ou inconnu.
    """
    if valeur is None:
        return None
    texte = unicodedata.normalize("NFKD", str(valeur))
    texte = "".join(caractere for caractere in texte if not unicodedata.combining(caractere))
    cle = " ".join(texte.casefold().replace("-", " ").split())
    correspondances = {
        "faible": "Faible",
        "moyen": "Moyen",
        "moyenne": "Moyen",
        "modere": "Moyen",
        "moderee": "Moyen",
        "eleve": "Élevé",
        "elevee": "Élevé",
        "tres eleve": "Très élevé",
        "tres elevee": "Très élevé",
    }
    return correspondances.get(cle)


def _nombre(valeur: object) -> float | None:
    """Convertit une valeur en nombre, ou ``None`` si ce n'est pas possible."""
    try:
        return float(str(valeur).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _polygoniser(geometry: BaseGeometry | None) -> BaseGeometry | None:
    """Ne conserve que les surfaces d'une géométrie, sous forme de MultiPolygon."""
    if geometry is None or geometry.is_empty:
        return None
    if isinstance(geometry, MultiPolygon):
        return geometry
    if isinstance(geometry, Polygon):
        return MultiPolygon([geometry])
    parties = [partie for partie in getattr(geometry, "geoms", ()) if isinstance(partie, Polygon)]
    if not parties:
        return None
    fusion = unary_union(parties)
    return _polygoniser(fusion)


def _geometry(feature: Mapping[str, Any]) -> BaseGeometry | None:
    """Géométrie surfacique valide d'une feature GeoJSON, ou ``None``."""
    brut = feature.get("geometry")
    if not isinstance(brut, Mapping):
        return None
    try:
        geometry = shape(dict(brut))
    except (TypeError, ValueError, AttributeError):
        return None
    if not geometry.is_valid:
        try:
            geometry = make_valid(geometry)
        except (TypeError, ValueError):
            return None
    return _polygoniser(geometry)


@lru_cache(maxsize=8)
def _features_lues(chemin: str, mtime_ns: int, taille: int) -> tuple[Mapping[str, Any], ...]:
    """Features d'un fichier GeoJSON, mises en cache par version du fichier."""
    del mtime_ns, taille  # présents uniquement dans la clé de cache
    try:
        with open(chemin, encoding="utf-8") as fichier:
            contenu = json.load(fichier)
    except (OSError, json.JSONDecodeError):
        return ()
    if not isinstance(contenu, Mapping):
        return ()
    features = contenu.get("features")
    if not isinstance(features, list):
        return ()
    return tuple(feature for feature in features if isinstance(feature, Mapping))


def load_geojson(path: str | Path) -> tuple[Mapping[str, Any], ...]:
    """Features d'un GeoJSON ; tuple vide si le fichier est absent ou invalide."""
    chemin = Path(path)
    try:
        stat = chemin.stat()
    except OSError:
        return ()
    if not chemin.is_file():
        return ()
    return _features_lues(str(chemin.resolve()), stat.st_mtime_ns, stat.st_size)


def _bool(value: object) -> bool:
    """Booléen tolérant : 1/0, vrai/faux, oui/non, yes/no ; vide = faux."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, float) and math.isnan(value):
        return False
    texte = str(value).strip().casefold()
    if texte in {"1", "true", "vrai", "oui", "yes", "y", "v"}:
        return True
    return False


def _int(value: object) -> int | None:
    """Entier strict (accepte ``12.0`` et les espaces), sinon ``None``."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    texte = str(value).strip().replace(",", ".")
    texte = texte.replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
    if not texte:
        return None
    try:
        nombre = float(texte)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(nombre) or nombre != int(nombre):
        return None
    return int(nombre)


def _float(value: object) -> float | None:
    """Nombre décimal tolérant (virgule acceptée), sinon ``None``."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    texte = str(value).strip().replace(",", ".")
    texte = texte.replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
    if not texte:
        return None
    try:
        nombre = float(texte)
    except (TypeError, ValueError):
        return None
    return nombre if math.isfinite(nombre) else None


def _text(value: object) -> str:
    """Texte nettoyé ; une valeur vide reste une chaîne vide, jamais ``NaN``."""
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value).strip()


def _read_road_risk_table(chemin: Path) -> pd.DataFrame | None:
    """Lit et normalise la table des tronçons sensibles (sans cache)."""
    try:
        brut = pd.read_csv(
            chemin,
            dtype=str,
            keep_default_na=False,
            encoding="utf-8-sig",
        )
    except (OSError, UnicodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as erreur:
        warnings.warn(
            f"Table des routes sensibles illisible ({chemin.name}) : {erreur}. "
            "La couche est ignorée.",
            UserWarning,
            stacklevel=2,
        )
        return None

    brut.columns = [str(colonne).strip().lstrip("\ufeff") for colonne in brut.columns]
    manquantes = {"u", "v", "key"} - set(brut.columns)
    if manquantes:
        warnings.warn(
            f"Table des routes sensibles invalide ({chemin.name}) : colonnes "
            f"obligatoires absentes {sorted(manquantes)}. La couche est ignorée.",
            UserWarning,
            stacklevel=2,
        )
        return None

    for colonne in ROAD_RISK_COLUMNS:
        if colonne not in brut.columns:
            brut[colonne] = ""

    table = pd.DataFrame(index=brut.index)
    for colonne in ("name", "ref", "highway", "susc_sig_niveau", "motif_risque"):
        table[colonne] = brut[colonne].map(_text)
    for colonne in ROAD_RISK_BOOL_COLUMNS:
        table[colonne] = brut[colonne].map(_bool).astype(bool)
    for colonne in ROAD_RISK_NUMERIC_COLUMNS:
        table[colonne] = pd.to_numeric(brut[colonne].map(_float), errors="coerce")

    for colonne in ("u", "v", "key"):
        table[colonne] = brut[colonne].map(_int)

    invalides = table[["u", "v", "key"]].isna().any(axis=1)
    if bool(invalides.any()):
        warnings.warn(
            f"{int(invalides.sum())} ligne(s) sans clé (u, v, key) valide(s) "
            f"ignorée(s) dans {chemin.name}.",
            UserWarning,
            stacklevel=2,
        )
    table = table.loc[~invalides].copy()
    if table.empty:
        warnings.warn(
            f"Aucune ligne exploitable dans la table des routes sensibles "
            f"({chemin.name}) : la couche est ignorée.",
            UserWarning,
            stacklevel=2,
        )
        return None

    for colonne in ("u", "v", "key"):
        table[colonne] = table[colonne].astype("int64")
    table = table.drop_duplicates(subset=["u", "v", "key"], keep="first")
    table = table.set_index(["u", "v", "key"]).sort_index()
    table.index.names = ["u", "v", "key"]
    return table


@lru_cache(maxsize=4)
def _road_risk_cached(
    chemin: str, mtime_ns: int, taille: int
) -> pd.DataFrame | None:
    """Table des routes sensibles mise en cache par version du fichier."""
    del mtime_ns, taille  # présents uniquement dans la clé de cache
    return _read_road_risk_table(Path(chemin))


def road_risk_path(*, directory: str | Path | None = None) -> Path | None:
    """Fichier CSV des routes sensibles réellement présent, ou ``None``."""
    chemin = _directory(directory) / ROAD_RISK_PATH.name
    return chemin if chemin.is_file() else None


def load_road_risk_table(
    *, directory: str | Path | None = None, path: str | Path | None = None
) -> pd.DataFrame | None:
    """Table des tronçons sensibles, indexée par ``(u, v, key)``.

    Le fichier est optionnel : absent, vide ou invalide, la fonction renvoie
    ``None`` sans lever d'exception. Les booléens acceptent 1/0, vrai/faux,
    oui/non et yes/no ; une valeur vide vaut faux. Les valeurs numériques
    vides deviennent ``NaN`` et les lignes sans clé entière sont écartées.
    """
    chemin = Path(path) if path is not None else road_risk_path(directory=directory)
    if chemin is None:
        return None
    try:
        stat = chemin.stat()
    except OSError:
        return None
    table = _road_risk_cached(str(chemin.resolve()), stat.st_mtime_ns, stat.st_size)
    return None if table is None else table.copy()


def has_road_risk_table(*, directory: str | Path | None = None) -> bool:
    """Vrai si la table des routes sensibles est présente et exploitable."""
    return load_road_risk_table(directory=directory) is not None


def _read_sensitive_roads(chemin: Path) -> tuple[SensitiveRoad, ...] | None:
    """Lit le GeoJSON des routes sensibles (sans cache)."""
    features = load_geojson(chemin)
    if not features:
        warnings.warn(
            f"GeoJSON des routes sensibles illisible ou vide ({chemin.name}) : "
            "la couche est ignorée.",
            UserWarning,
            stacklevel=2,
        )
        return None

    routes: list[SensitiveRoad] = []
    for feature in features:
        geometrie = feature.get("geometry")
        if not isinstance(geometrie, Mapping):
            continue
        try:
            forme = shape(dict(geometrie))
        except (TypeError, ValueError, AttributeError):
            continue
        if forme.geom_type not in {"LineString", "MultiLineString"} or forme.is_empty:
            continue
        proprietes = feature.get("properties")
        proprietes = proprietes if isinstance(proprietes, Mapping) else {}
        u = _int(proprietes.get("u"))
        v = _int(proprietes.get("v"))
        key = _int(proprietes.get("key"))
        if u is None or v is None or key is None:
            continue
        normalisees: dict[str, Any] = {
            "name": _text(proprietes.get("name")),
            "ref": _text(proprietes.get("ref")),
            "highway": _text(proprietes.get("highway")),
            "longueur_m": _float(proprietes.get("longueur_m")),
            "susc_sig_niveau": _text(proprietes.get("susc_sig_niveau")),
            "dist_oued_m": _float(proprietes.get("dist_oued_m")),
            "croise_oued": _bool(proprietes.get("croise_oued")),
            "s1_freq_max": _float(proprietes.get("s1_freq_max")),
            "s1_inonde": _bool(proprietes.get("s1_inonde")),
            "point_sensible": _bool(proprietes.get("point_sensible")),
            "motif_risque": _text(proprietes.get("motif_risque")),
        }
        routes.append(
            SensitiveRoad(
                u=u,
                v=v,
                key=key,
                geometry=dict(geometrie),
                properties=normalisees,
            )
        )
    if not routes:
        warnings.warn(
            f"Aucune route sensible exploitable dans {chemin.name} : la couche "
            "est ignorée.",
            UserWarning,
            stacklevel=2,
        )
        return None
    return tuple(routes)


@lru_cache(maxsize=4)
def _sensitive_roads_cached(
    chemin: str, mtime_ns: int, taille: int
) -> tuple[SensitiveRoad, ...] | None:
    """Routes sensibles mises en cache par version du fichier."""
    del mtime_ns, taille  # présents uniquement dans la clé de cache
    return _read_sensitive_roads(Path(chemin))


def sensitive_roads_path(*, directory: str | Path | None = None) -> Path | None:
    """Fichier GeoJSON des routes sensibles réellement présent, ou ``None``."""
    chemin = _directory(directory) / SENSITIVE_ROADS_PATH.name
    return chemin if chemin.is_file() else None


def load_sensitive_roads(
    *, directory: str | Path | None = None, path: str | Path | None = None
) -> tuple[SensitiveRoad, ...] | None:
    """Routes sensibles du GeoJSON, ou ``None`` si le fichier est absent/invalide.

    Chaque feature doit porter ``u``, ``v`` et ``key`` et une géométrie
    linéaire. Les propriétés sont normalisées comme dans la table CSV.
    """
    chemin = Path(path) if path is not None else sensitive_roads_path(directory=directory)
    if chemin is None:
        return None
    try:
        stat = chemin.stat()
    except OSError:
        return None
    return _sensitive_roads_cached(str(chemin.resolve()), stat.st_mtime_ns, stat.st_size)


def has_sensitive_roads(*, directory: str | Path | None = None) -> bool:
    """Vrai si le GeoJSON des routes sensibles est présent et exploitable."""
    return bool(load_sensitive_roads(directory=directory))


def _directory(directory: str | Path | None) -> Path:
    """Dossier des couches : celui fourni, sinon ``data/gis``."""
    return Path(directory) if directory is not None else DATA_GIS_DIR


def _candidate_paths(method: str, directory: Path) -> tuple[Path, ...]:
    """Fichiers candidats pour une méthode, par ordre de priorité."""
    if method == SIG_METHOD:
        return (directory / SIG_PATH.name,)
    if method == ML_METHOD:
        # Le fichier provisoire a la même géométrie que la couche SIG : il n'est
        # plus proposé comme sortie « Machine learning ». La sortie réelle du
        # modèle est le raster de scores (data/ml/). Le fichier provisoire est
        # conservé, mais ignoré par l'interface.
        return (directory / ML_PATH.name,)
    raise ValueError(f"Méthode de susceptibilité inconnue : {method!r}")


def susceptibility_path(method: str, *, directory: str | Path | None = None) -> Path | None:
    """Fichier réellement lu pour une méthode, ou ``None`` s'il est absent."""
    for candidat in _candidate_paths(method, _directory(directory)):
        if candidat.is_file():
            return candidat
    return None


def _signature(directory: Path, method: str) -> tuple[tuple[str, int, int], ...]:
    """Empreinte des fichiers candidats (chemin, date, taille) pour le cache."""
    empreintes: list[tuple[str, int, int]] = []
    for candidat in _candidate_paths(method, directory):
        try:
            stat = candidat.stat()
        except OSError:
            empreintes.append((str(candidat), 0, 0))
            continue
        empreintes.append((str(candidat), stat.st_mtime_ns, stat.st_size))
    return tuple(empreintes)


def _read_layer(directory: Path, method: str) -> "SusceptibilityLayer":
    """Lit la couche de susceptibilité d'une méthode (sans cache)."""
    chemin = susceptibility_path(method, directory=directory)
    if chemin is None:
        return SusceptibilityLayer(method=method, polygons=(), path=None)
    provisoire = chemin.name == ML_PROVISIONAL_PATH.name
    polygones: list[SusceptibilityPolygon] = []
    inconnus: list[str] = []
    for feature in load_geojson(chemin):
        geometry = _geometry(feature)
        if geometry is None:
            continue
        proprietes = feature.get("properties")
        proprietes = proprietes if isinstance(proprietes, Mapping) else {}
        brut = proprietes.get("niveau")
        niveau = normaliser_niveau(brut)
        if niveau is None:
            etiquette = "" if brut is None else str(brut).strip()
            if etiquette and etiquette not in inconnus:
                inconnus.append(etiquette)
                warnings.warn(
                    "Niveau de susceptibilité inconnu ignoré : "
                    f"{etiquette!r} ({chemin.name})",
                    UserWarning,
                    stacklevel=2,
                )
            continue
        polygones.append(
            SusceptibilityPolygon(
                niveau=niveau,
                methode=method,
                geometry=geometry,
                geometry_affichee=geometry.simplify(
                    DISPLAY_TOLERANCE_DEG, preserve_topology=True
                ),
                provisoire=provisoire,
                lsi=_nombre(proprietes.get("LSI")),
            )
        )
    return SusceptibilityLayer(
        method=method,
        polygons=tuple(polygones),
        path=chemin,
        provisoire=provisoire,
        unknown_levels=tuple(inconnus),
    )


@lru_cache(maxsize=8)
def _layer_cached(
    method: str, directory: str, signature: tuple[tuple[str, int, int], ...]
) -> "SusceptibilityLayer":
    """Couche mise en cache par méthode et version des fichiers."""
    del signature  # présent uniquement dans la clé de cache
    return _read_layer(Path(directory), method)


def load_layer(method: str, *, directory: str | Path | None = None) -> "SusceptibilityLayer":
    """Couche de susceptibilité complète (polygones, fichier, avertissements)."""
    dossier = _directory(directory)
    return _layer_cached(method, str(dossier), _signature(dossier, method))


def load_susceptibility_polygons(
    method: str, *, directory: str | Path | None = None
) -> tuple[SusceptibilityPolygon, ...]:
    """Polygones de susceptibilité d'une méthode.

    :param method: « SIG multicritère » ou « Machine learning ».
    :param directory: dossier des couches (``data/gis`` par défaut).
    :raises ValueError: si la méthode est inconnue.
    """
    return load_layer(method, directory=directory).polygons


def susceptibility_report(
    method: str, *, directory: str | Path | None = None
) -> dict[str, Any]:
    """État de la couche lue : fichier, nombre de polygones, niveaux ignorés.

    Sert à signaler dans l'interface un niveau inconnu (ignoré, jamais bloquant)
    et à indiquer si la couche Machine learning est provisoire.
    """
    layer = load_layer(method, directory=directory)
    return {
        "methode": method,
        "fichier": layer.path.name if layer.path is not None else None,
        "polygones": len(layer.polygons),
        "provisoire": layer.provisoire,
        "niveaux_inconnus": layer.unknown_levels,
    }


def has_susceptibility(method: str, *, directory: str | Path | None = None) -> bool:
    """Vrai si la couche réelle de cette méthode est présente et exploitable."""
    return bool(load_susceptibility_polygons(method, directory=directory))


def is_provisional(method: str, *, directory: str | Path | None = None) -> bool:
    """Vrai si la couche lue pour cette méthode est provisoire.

    ``susceptibilite_ml.geojson`` est le modèle final : sa présence suffit à
    faire disparaître le caractère provisoire, sans renommer le fichier de
    repli ``susceptibilite_ml_provisoire.geojson``.
    """
    layer = load_layer(method, directory=directory)
    return layer.provisoire and bool(layer.polygons)


@lru_cache(maxsize=4)
def _corridor_cached(
    chemin: str, signature: tuple[int, int]
) -> BaseGeometry | None:
    """Emprise du corridor, mise en cache par version du fichier."""
    del signature  # présent uniquement dans la clé de cache
    for feature in load_geojson(chemin):
        geometry = _geometry(feature)
        if geometry is not None:
            return geometry
    return None


def load_corridor(*, directory: str | Path | None = None) -> BaseGeometry | None:
    """Emprise du corridor TTA (géométrie complète), ou ``None`` si absente."""
    chemin = _directory(directory) / CORRIDOR_PATH.name
    try:
        stat = chemin.stat()
    except OSError:
        return None
    if not chemin.is_file():
        return None
    return _corridor_cached(str(chemin.resolve()), (stat.st_mtime_ns, stat.st_size))


def has_corridor(*, directory: str | Path | None = None) -> bool:
    """Vrai si le fichier d'emprise du corridor est présent et lisible."""
    return load_corridor(directory=directory) is not None


def corridor_contains(
    lat: float, lon: float, *, directory: str | Path | None = None
) -> bool | None:
    """Point dans l'emprise du corridor ?

    Renvoie ``None`` quand la couche d'emprise est absente : l'appelant affiche
    alors une information indisponible plutôt qu'une valeur inventée.
    """
    from shapely.geometry import Point

    corridor = load_corridor(directory=directory)
    if corridor is None:
        return None
    return bool(corridor.covers(Point(float(lon), float(lat))))


def display_geometry(geometry: BaseGeometry) -> BaseGeometry:
    """Version simplifiée d'une géométrie pour l'affichage cartographique."""
    if geometry.is_empty:
        return geometry
    return geometry.simplify(DISPLAY_TOLERANCE_DEG, preserve_topology=True)


def geometry_to_geojson(geometry: BaseGeometry) -> dict[str, Any]:
    """Géométrie shapely convertie en objet GeoJSON (dict), pour Folium."""
    from shapely.geometry import mapping

    return dict(mapping(geometry))


def clear_cache() -> None:
    """Vide les caches de lecture (utile après remplacement d'un fichier)."""
    _features_lues.cache_clear()
    _layer_cached.cache_clear()
    _corridor_cached.cache_clear()
    _road_risk_cached.cache_clear()
    _sensitive_roads_cached.cache_clear()
