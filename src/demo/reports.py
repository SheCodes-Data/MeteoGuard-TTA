"""Points d'inondation documentés et exports.

Les événements sont lus dans ``data/flood_events.csv`` (date, lieu, lat, lon,
type, source). Le fichier est remplaçable par la liste réelle constituée à
partir de la presse : seul le nom des colonnes compte. Deux colonnes
facultatives sont reconnues si elles existent : ``source_url`` (lien vers la
source) et ``precision`` (exacte / quartier / ville).

Les dates du fichier sont irrégulières (« 1970-01 », « 1998-12 »,
« 2022-04-04/2022-04-05 ») : :func:`parse_event_date` les lit de façon
tolérante (année seule, mois facultatif, première date d'une période) sans
jamais lever d'exception, et la chaîne d'origine reste affichée telle quelle.
"""

from __future__ import annotations

import datetime
import json
import re
import warnings
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from ..database.reports import get_confirmed_closures
from ..roads.graph import DATA_DIR

#: Fichier des points d'inondation.
FLOOD_EVENTS_PATH: Path = DATA_DIR / "flood_events.csv"

#: Colonnes du fichier de signalements.
REPORT_COLUMNS: tuple[str, ...] = (
    "date",
    "lieu",
    "lat",
    "lon",
    "type",
    "source",
    "statut",
)

#: Colonnes attendues dans le fichier.
FLOOD_EVENT_COLUMNS: tuple[str, ...] = ("date", "lieu", "lat", "lon", "type", "source")

#: Colonnes facultatives conservées lorsqu'elles sont présentes.
OPTIONAL_EVENT_COLUMNS: tuple[str, ...] = ("source_url", "precision")

#: Séparateurs d'une période (première date retenue) : slash, tiret, « au »…
_PERIOD_SEPARATORS: re.Pattern[str] = re.compile(
    r"\s*(?:/|–|—|\|\||\s-\s|\bau\b|\bto\b)\s*"
)

#: Date partielle : année, puis mois et jour facultatifs.
_PARTIAL_DATE: re.Pattern[str] = re.compile(
    r"(\d{4})(?:[-/.](\d{1,2}))?(?:[-/.](\d{1,2}))?"
)


def parse_event_date(valeur: object) -> pd.Timestamp | None:
    """Date d'un événement lue de façon tolérante, ou ``None`` si illisible.

    Accepte « 1970-01 » (mois facultatif), « 1998-12 », « 2022-04-04/2022-04-05 »
    (première date de la période), les dates ISO et les objets date. Ne lève
    jamais d'exception : une valeur incompréhensible renvoie ``None``.
    """
    if valeur is None:
        return None
    try:
        if pd.isna(valeur):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(valeur, pd.Timestamp):
        return valeur
    if isinstance(valeur, (datetime.date, datetime.datetime)):
        return pd.Timestamp(valeur)
    texte = str(valeur).strip()
    if not texte or texte.lower() in {"nan", "nat", "none", ""}:
        return None

    # Une période se lit sur sa première date : « 2022-04-04/2022-04-05 ».
    candidats = [texte]
    premier = _PERIOD_SEPARATORS.split(texte)[0].strip()
    if premier and premier != texte:
        candidats.insert(0, premier)
    for candidat in candidats:
        for dayfirst in (False, True):
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    date = pd.to_datetime(candidat, errors="coerce", dayfirst=dayfirst)
            except (TypeError, ValueError):
                continue
            if pd.notna(date):
                return pd.Timestamp(date)

    trouve = _PARTIAL_DATE.search(texte)
    if trouve is None:
        return None
    annee, mois, jour = (
        int(trouve.group(1)),
        int(trouve.group(2) or 1),
        int(trouve.group(3) or 1),
    )
    for candidat_annee, candidat_mois, candidat_jour in ((annee, mois, jour), (annee, 1, 1)):
        try:
            return pd.Timestamp(year=candidat_annee, month=candidat_mois, day=candidat_jour)
        except (TypeError, ValueError):
            continue
    return None


def event_year(valeur: object) -> int | None:
    """Année d'un événement, ou ``None`` si la date est illisible."""
    date = parse_event_date(valeur)
    return None if date is None else int(date.year)


def event_dates(events: pd.DataFrame | None) -> pd.Series:
    """Dates analysées d'un tableau d'événements (``NaT`` si illisibles)."""
    if events is None or events.empty or "date" not in events.columns:
        return pd.Series(dtype="datetime64[ns]")
    dates = pd.to_datetime(
        [parse_event_date(valeur) for valeur in events["date"]], errors="coerce"
    )
    return pd.Series(dates, index=events.index, name="date_analysee")


def event_columns(events: pd.DataFrame | None) -> list[str]:
    """Colonnes à conserver : obligatoires, puis facultatives présentes."""
    colonnes = list(FLOOD_EVENT_COLUMNS)
    if events is not None:
        colonnes += [nom for nom in OPTIONAL_EVENT_COLUMNS if nom in events.columns]
    return colonnes


def load_flood_events(path: str | Path | None = None) -> pd.DataFrame:
    """Charge les points d'inondation issus de la presse.

    Renvoie un tableau vide (jamais une erreur) si le fichier est absent ou
    incomplet : la carte reste utilisable.
    """
    csv_path = Path(path) if path is not None else FLOOD_EVENTS_PATH
    if not csv_path.exists():
        return pd.DataFrame(columns=list(FLOOD_EVENT_COLUMNS))

    try:
        events = pd.read_csv(csv_path)
    except (OSError, pd.errors.ParserError, pd.errors.EmptyDataError):
        return pd.DataFrame(columns=list(FLOOD_EVENT_COLUMNS))

    missing = {"lieu", "lat", "lon"} - set(events.columns)
    if missing:
        return pd.DataFrame(columns=list(FLOOD_EVENT_COLUMNS))
    for column in FLOOD_EVENT_COLUMNS:
        if column not in events.columns:
            events[column] = ""

    events["lat"] = pd.to_numeric(events["lat"], errors="coerce")
    events["lon"] = pd.to_numeric(events["lon"], errors="coerce")
    for column in OPTIONAL_EVENT_COLUMNS:
        if column in events.columns:
            events[column] = events[column].fillna("").astype(str).str.strip()
    events = events.dropna(subset=["lat", "lon"]).reset_index(drop=True)
    return events[event_columns(events)]


def flood_reports() -> pd.DataFrame:
    """Alias historique : points d'inondation de démonstration."""
    return load_flood_events()


def load_validated_reports() -> pd.DataFrame:
    """Signalements validés, convertis au format des événements de presse.

    Les signalements validés proviennent de ``src.database.reports`` (via
    ``get_confirmed_closures``) ; aucun chemin de fichier n'est donc requis.
    La source reprend la référence du signalement, ce qui permet de la citer
    dans les infobulles. Les lignes sans coordonnées ne peuvent pas être
    cartographiées et sont écartées.
    """
    reports = get_confirmed_closures()
    if reports is None or reports.empty:
        return pd.DataFrame(columns=list(FLOOD_EVENT_COLUMNS))
    result = reports[["date", "lieu", "lat", "lon", "type", "reference"]].copy()
    result["source"] = "Signalement citoyen " + result["reference"].astype(str)
    for column in FLOOD_EVENT_COLUMNS:
        if column not in result.columns:
            result[column] = ""
    result["lat"] = pd.to_numeric(result["lat"], errors="coerce")
    result["lon"] = pd.to_numeric(result["lon"], errors="coerce")
    result = result.dropna(subset=["lat", "lon"]).reset_index(drop=True)
    return result[list(FLOOD_EVENT_COLUMNS)]


def merged_flood_events(
    flood_path: str | Path | None = None,
) -> pd.DataFrame:
    """Fusionne événements de presse et signalements validés, sans doublon.

    Les signalements validés sont lus via ``src.database.reports`` (voir
    ``load_validated_reports``) ; seul ``flood_path`` est utilisé pour les
    événements de presse.
    """
    events = load_flood_events(flood_path)
    validated = load_validated_reports()
    if validated.empty:
        return events
    combined = pd.concat([events, validated], ignore_index=True)
    colonnes = event_columns(combined)
    for column in OPTIONAL_EVENT_COLUMNS:
        if column in combined.columns:
            combined[column] = combined[column].fillna("").astype(str).str.strip()
    return combined[colonnes]



def csv_bytes(table: pd.DataFrame) -> bytes:
    """Sérialise un tableau en CSV UTF-8 (BOM pour Excel)."""
    return table.to_csv(index=False).encode("utf-8-sig")


def geojson_bytes(features: Iterable[dict[str, Any]]) -> bytes:
    """Sérialise une liste de features GeoJSON en FeatureCollection UTF-8."""
    collection = {"type": "FeatureCollection", "features": list(features)}
    return json.dumps(collection, ensure_ascii=False, indent=2).encode("utf-8")


def network_geojson(graph) -> bytes:
    """Sérialise le réseau routier en GeoJSON (une feature par tronçon physique)."""
    seen: set[frozenset[int]] = set()
    features: list[dict[str, Any]] = []
    for u, v, _key, data in graph.edges(keys=True, data=True):
        reference = frozenset((u, v))
        if reference in seen:
            continue
        seen.add(reference)
        geometry = data.get("geometry")
        if geometry is not None and hasattr(geometry, "coords"):
            coords = [[float(point[0]), float(point[1])] for point in geometry.coords]
        else:
            start, end = graph.nodes[u], graph.nodes[v]
            coords = [[float(start["x"]), float(start["y"])], [float(end["x"]), float(end["y"])]]
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": coords},
                "properties": {
                    "nom": data.get("name"),
                    "type": data.get("highway"),
                },
            }
        )
    return geojson_bytes(features)


def ranking_csv_bytes() -> bytes:
    """Exporte le classement critique courant en CSV (sans colonnes u, v, key).

    Le classement est recalculé à partir du graphe et des villages chargés,
    indépendamment du cache disque, afin d'exporter les données réelles.
    """
    from ..roads.graph import DATA_DIR, load_graph, load_villages
    from ..roads.ranking import rank_critical_edges

    graph = load_graph(warn=False)
    villages = load_villages()
    ranking = rank_critical_edges(graph, villages)
    if ranking.empty:
        return b""
    export = ranking.drop(columns=["u", "v", "key"], errors="ignore")
    return export.to_csv(index=False).encode("utf-8-sig")
