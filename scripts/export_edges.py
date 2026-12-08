"""Export des tronçons du réseau pour la Géoinformation.

Lit ``data/graph.graphml`` et écrit, dans ``data/exports/`` :

* ``troncons.csv`` — une ligne par arête ``(u, v, key)``, géométrie en WKT ;
* ``troncons.geojson`` — une FeatureCollection, une feature par arête.

Colonnes : ``u, v, key, name`` (nom court), ``ref, highway, longueur_m,
vitesse_kmh, temps_min, geometry`` (LineString WGS84). Un tronçon correspond à
une arête orientée ``(u, v, key)`` : les deux sens d'une route sont donc deux
lignes, ce qui permet de recoller les attributs au graphe.

À exécuter hors Streamlit :

    python scripts/export_edges.py
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

# Permet d'exécuter le script depuis n'importe quel dossier.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402
from shapely.geometry import LineString, mapping  # noqa: E402

from src.roads.graph import DATA_DIR, GRAPH_PATH, is_demo, load_graph  # noqa: E402
from src.roads.speeds import haversine_km  # noqa: E402

#: Dossier et fichiers produits.
EXPORT_DIR: Path = DATA_DIR / "exports"
CSV_PATH: Path = EXPORT_DIR / "troncons.csv"
GEOJSON_PATH: Path = EXPORT_DIR / "troncons.geojson"

#: Colonnes du tableau exporté, dans l'ordre.
COLUMNS: tuple[str, ...] = (
    "u",
    "v",
    "key",
    "name",
    "ref",
    "highway",
    "longueur_m",
    "vitesse_kmh",
    "temps_min",
    "geometry",
)


def _first_text(value: object) -> str:
    """Première valeur d'un attribut OSM (liste, chaîne « a;b », texte vide)."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        for item in value:
            texte = _first_text(item)
            if texte:
                return texte
        return ""
    texte = str(value).strip()
    if texte.startswith("[") and texte.endswith("]"):
        try:
            parsed = ast.literal_eval(texte)
        except (SyntaxError, ValueError):
            parsed = None
        if isinstance(parsed, (list, tuple)):
            return _first_text(parsed)
    return texte.split(";")[0].strip()


def _highway(value: object) -> str:
    """Tag ``highway`` normalisé en minuscules (première valeur)."""
    return _first_text(value).lower()


def _number(value: object) -> float:
    """Attribut numérique, ou 0.0 s'il est absent ou illisible."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _line(graph, u: int, v: int, data: dict) -> LineString:
    """Géométrie WGS84 d'une arête : tracé OSM, sinon segment droit."""
    geometry = data.get("geometry")
    if geometry is not None and hasattr(geometry, "coords"):
        coords = [(float(point[0]), float(point[1])) for point in geometry.coords]
        if len(coords) >= 2:
            return LineString(coords)
    start, end = graph.nodes[u], graph.nodes[v]
    return LineString(
        [
            (float(start["x"]), float(start["y"])),
            (float(end["x"]), float(end["y"])),
        ]
    )


def _taille(chemin: Path) -> str:
    """Taille lisible d'un fichier (Ko ou Mo)."""
    octets = chemin.stat().st_size
    if octets >= 1024 * 1024:
        return f"{octets / (1024 * 1024):.1f} Mo".replace(".", ",")
    return f"{octets / 1024:.1f} Ko".replace(".", ",")


def export_edges(
    graph=None,
    *,
    export_dir: str | Path | None = None,
    allow_demo: bool = False,
) -> tuple[int, Path, Path]:
    """Exporte les tronçons d'un graphe ; renvoie le nombre et les chemins.

    :param graph: graphe à exporter ; ``data/graph.graphml`` est lu s'il est
        absent.
    :param export_dir: dossier de sortie (``data/exports`` par défaut).
    :param allow_demo: autorise l'export du graphe de démonstration (tests).
    """
    if graph is None:
        if not GRAPH_PATH.exists():
            raise SystemExit(
                f"{GRAPH_PATH.name} est absent : lancez d'abord scripts/build_graph.py."
            )
        graph = load_graph(warn=False)
    if is_demo(graph) and not allow_demo:
        raise SystemExit(
            "Le graphe chargé est celui de démonstration : export interrompu."
        )
    dossier = Path(export_dir) if export_dir is not None else EXPORT_DIR
    csv_path = dossier / CSV_PATH.name
    geojson_path = dossier / GEOJSON_PATH.name

    lignes: list[dict[str, object]] = []
    features: list[dict[str, object]] = []
    for u, v, key, data in graph.edges(keys=True, data=True):
        line = _line(graph, u, v, data)
        longueur_m = _number(data.get("length"))
        if longueur_m <= 0:
            debut, fin = line.coords[0], line.coords[-1]
            longueur_m = 1000.0 * haversine_km(debut[1], debut[0], fin[1], fin[0])
        longueur_m = round(longueur_m, 1)
        vitesse_kmh = round(_number(data.get("speed_kmh")), 1)
        temps_min = round(_number(data.get("travel_time")), 2)
        nom = _first_text(data.get("name"))
        reference = _first_text(data.get("ref"))
        route = _highway(data.get("highway"))

        lignes.append(
            {
                "u": int(u),
                "v": int(v),
                "key": int(key),
                "name": nom,
                "ref": reference,
                "highway": route,
                "longueur_m": longueur_m,
                "vitesse_kmh": vitesse_kmh,
                "temps_min": temps_min,
                "geometry": line.wkt,
            }
        )
        features.append(
            {
                "type": "Feature",
                "geometry": mapping(line),
                "properties": {
                    "u": int(u),
                    "v": int(v),
                    "key": int(key),
                    "name": nom,
                    "ref": reference,
                    "highway": route,
                    "longueur_m": longueur_m,
                    "vitesse_kmh": vitesse_kmh,
                    "temps_min": temps_min,
                },
            }
        )

    dossier.mkdir(parents=True, exist_ok=True)
    table = pd.DataFrame(lignes, columns=list(COLUMNS))
    table.to_csv(csv_path, index=False, encoding="utf-8-sig")
    with geojson_path.open("w", encoding="utf-8") as fichier:
        json.dump(
            {"type": "FeatureCollection", "features": features},
            fichier,
            ensure_ascii=False,
        )
    return len(table), csv_path, geojson_path


def main() -> None:
    """Point d'entrée en ligne de commande."""
    nombre, csv_path, geojson_path = export_edges()
    print(f"Tronçons exportés : {nombre:,}".replace(",", " "))
    print(f"{csv_path.relative_to(PROJECT_ROOT)} : {_taille(csv_path)}")
    print(f"{geojson_path.relative_to(PROJECT_ROOT)} : {_taille(geojson_path)}")


if __name__ == "__main__":
    main()
