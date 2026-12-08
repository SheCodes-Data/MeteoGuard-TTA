"""Contrôle de jointure entre le graphe et la table Géoinformation.

Usage :

    python scripts/check_join.py
    python scripts/check_join.py --rapport docs/verification_jointure.txt

Le script ne modifie aucune donnée. Il écrit un rapport lisible et ne renvoie
un code non nul que si la table ou le graphe est inutilisable (fichier absent,
colonnes obligatoires absentes, table vide). Les anomalies de contenu sont
signalées mais ne font pas échouer le contrôle.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

import networkx as nx
import pandas as pd

#: Le contrôle est en lecture seule : ses caches restent hors de ``data/``.
_TEMP_CACHE = tempfile.TemporaryDirectory()
_CACHE_DIR = Path(_TEMP_CACHE.name)
for _variable in (
    "METEOGUARD_GRAPH_CACHE_PATH",
    "METEOGUARD_RANKING_CACHE_PATH",
    "METEOGUARD_RISK_CACHE_PATH",
):
    os.environ.setdefault(_variable, str(_CACHE_DIR / _variable.lower()))

RACINE_PROJET: Final[Path] = Path(__file__).resolve().parents[1]

#: Colonnes sans lesquelles la table ne peut pas être exploitée.
COLONNES_OBLIGATOIRES: Final[tuple[str, ...]] = (
    "u",
    "v",
    "key",
    "longueur_m",
    "susc_sig_niveau",
    "s1_freq_max",
    "point_sensible",
)

#: Niveaux de susceptibilité admis, y compris l'absence de zone.
NIVEAUX_CONNUS: Final[frozenset[str]] = frozenset(
    {"Faible", "Moyen", "Élevé", "Très élevé", "Hors zone"}
)

#: Plage admise de la fréquence Sentinel-1 (0 à 4 passages observés).
S1_FREQ_MIN: Final[int] = 0
S1_FREQ_MAX: Final[int] = 4

#: Écart relatif au-delà duquel une longueur est incohérente.
ECART_LONGUEUR_MAX: Final[float] = 0.10


def _cle(row: object) -> tuple[int, int, int] | None:
    """Clé ``(u, v, key)`` d'une ligne, ou ``None`` si elle est invalide."""
    try:
        u = int(getattr(row, "u", row[0]))  # type: ignore[index]
        v = int(getattr(row, "v", row[1]))  # type: ignore[index]
        key = int(getattr(row, "key", row[2]))  # type: ignore[index]
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    return u, v, key


def _cles_graphe(graph: nx.MultiDiGraph) -> set[tuple[int, int, int]]:
    """Toutes les arêtes orientées du graphe."""
    return {(int(u), int(v), int(key)) for u, v, key in graph.edges(keys=True)}


def _cles_table(table: pd.DataFrame) -> tuple[set[tuple[int, int, int]], int]:
    """Clés valides de la table et nombre de lignes à clé invalide."""
    cles: set[tuple[int, int, int]] = set()
    invalides = 0
    for row in table.itertuples(index=False):
        cle = _cle(row)
        if cle is None:
            invalides += 1
        else:
            cles.add(cle)
    return cles, invalides


def _longueurs_graphe(graph: nx.MultiDiGraph) -> dict[tuple[int, int, int], float]:
    """Longueur de chaque arête orientée, quand elle est exploitable."""
    longueurs: dict[tuple[int, int, int], float] = {}
    for u, v, key, data in graph.edges(keys=True, data=True):
        try:
            longueur = float(data.get("length", 0.0) or 0.0)
        except (TypeError, ValueError):
            continue
        if longueur > 0:
            longueurs[(int(u), int(v), int(key))] = longueur
    return longueurs


def _lire_points(path: Path) -> tuple[list[Mapping[str, Any]], str | None]:
    """Propriétés des points sensibles, ou message d'erreur."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as erreur:
        return [], f"points sensibles illisibles : {erreur}"
    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list):
        return [], "points sensibles : aucune liste « features »"
    proprietes = []
    for feature in features:
        if isinstance(feature, Mapping):
            props = feature.get("properties")
            if isinstance(props, Mapping):
                proprietes.append(props)
    return proprietes, None


def analyser_jointure(
    graph: nx.MultiDiGraph,
    table: pd.DataFrame | None,
    points: list[Mapping[str, Any]] | None = None,
    *,
    csv_path: Path | None = None,
    points_path: Path | None = None,
) -> dict[str, Any]:
    """Analyse une table et un graphe sans écrire ni modifier les données."""
    erreurs: list[str] = []
    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        erreurs.append("graphe vide ou absent")
    if table is None:
        erreurs.append("table de jointure absente")
        table = pd.DataFrame()
    manquantes_colonnes = [
        colonne for colonne in COLONNES_OBLIGATOIRES if colonne not in table.columns
    ]
    if manquantes_colonnes:
        erreurs.append(
            "colonnes obligatoires absentes : " + ", ".join(manquantes_colonnes)
        )
    if table.empty:
        erreurs.append("table de jointure vide")
    utilisable = not erreurs

    cles_graphe = _cles_graphe(graph)
    cles_table, cles_invalides = _cles_table(table)
    manquantes = (
        table[list(COLONNES_OBLIGATOIRES)].isna().sum().to_dict()
        if not manquantes_colonnes
        else {}
    )
    niveau_inconnu = 0
    s1_hors_plage = 0
    longueurs_incoherentes = 0
    exemples: list[str] = []
    if "susc_sig_niveau" in table.columns:
        valeurs = table["susc_sig_niveau"].dropna().astype(str).str.strip()
        niveau_inconnu = int((~valeurs.isin(NIVEAUX_CONNUS)).sum())
    if "s1_freq_max" in table.columns:
        s1 = pd.to_numeric(table["s1_freq_max"], errors="coerce")
        s1_hors_plage = int(
            ((s1 < S1_FREQ_MIN) | (s1 > S1_FREQ_MAX)).fillna(False).sum()
        )
    if "longueur_m" in table.columns and cles_graphe:
        longueurs = _longueurs_graphe(graph)
        for row in table.itertuples(index=False):
            cle = _cle(row)
            if cle is None or cle not in longueurs:
                continue
            try:
                longueur_csv = float(row.longueur_m)
            except (TypeError, ValueError, AttributeError):
                continue
            longueur_graphe = longueurs[cle]
            ecart = abs(longueur_csv - longueur_graphe) / longueur_graphe
            if ecart > ECART_LONGUEUR_MAX:
                longueurs_incoherentes += 1
                if len(exemples) < 5:
                    exemples.append(
                        f"{cle} : CSV {longueur_csv:.1f} m, graphe "
                        f"{longueur_graphe:.1f} m"
                    )

    points = points or []
    points_absents = 0
    points_invalides = 0
    for props in points:
        cle_brute = (props.get("u"), props.get("v"), props.get("key"))
        try:
            cle = (int(cle_brute[0]), int(cle_brute[1]), int(cle_brute[2]))
        except (TypeError, ValueError):
            points_invalides += 1
            continue
        if cle not in cles_graphe:
            points_absents += 1
            if len(exemples) < 10:
                exemples.append(f"point sensible absent du graphe : {cle}")

    return {
        "utilisable": utilisable,
        "erreurs": erreurs,
        "csv": str(csv_path) if csv_path is not None else "",
        "points": str(points_path) if points_path is not None else "",
        "aretes_graphe": len(cles_graphe),
        "lignes_table": len(table),
        "cles_table": len(cles_table),
        "cles_invalides": cles_invalides,
        "graphe_absentes_table": len(cles_graphe - cles_table),
        "table_absentes_graphe": len(cles_table - cles_graphe),
        "valeurs_manquantes": manquantes,
        "niveau_inconnu": niveau_inconnu,
        "s1_hors_plage": s1_hors_plage,
        "longueurs_incoherentes": longueurs_incoherentes,
        "points_total": len(points),
        "points_absents_graphe": points_absents,
        "points_invalides": points_invalides,
        "exemples": exemples,
        "code_retour": 0 if utilisable else 2,
    }


def _texte(resultat: Mapping[str, Any]) -> str:
    """Rapport lisible d'un résultat d'analyse."""
    lignes = [
        "MeteoGuard TTA — contrôle de jointure Géoinformation",
        "=" * 72,
        f"Table : {resultat['csv'] or '(non fournie)'}",
        f"Points sensibles : {resultat['points'] or '(non fournis)'}",
        f"Utilisable : {'oui' if resultat['utilisable'] else 'non'}",
    ]
    for erreur in resultat["erreurs"]:
        lignes.append(f"  ERREUR : {erreur}")
    lignes += [
        "-" * 72,
        f"Arêtes du graphe : {resultat['aretes_graphe']}",
        f"Lignes de la table : {resultat['lignes_table']}",
        f"Clés valides de la table : {resultat['cles_table']}",
        f"Clés invalides : {resultat['cles_invalides']}",
        f"Arêtes du graphe absentes de la table : {resultat['graphe_absentes_table']}",
        f"Clés de la table absentes du graphe : {resultat['table_absentes_graphe']}",
        f"Niveaux de susceptibilité inconnus : {resultat['niveau_inconnu']}",
        f"Fréquences Sentinel-1 hors plage 0-4 : {resultat['s1_hors_plage']}",
        f"Longueurs incohérentes (> 10 %) : {resultat['longueurs_incoherentes']}",
        f"Points sensibles : {resultat['points_total']} "
        f"(absents du graphe : {resultat['points_absents_graphe']}, "
        f"invalides : {resultat['points_invalides']})",
    ]
    if resultat["valeurs_manquantes"]:
        lignes.append("Valeurs manquantes par colonne obligatoire :")
        for colonne, nombre in resultat["valeurs_manquantes"].items():
            lignes.append(f"  - {colonne} : {nombre}")
    if resultat["exemples"]:
        lignes.append("Exemples :")
        lignes.extend(f"  - {exemple}" for exemple in resultat["exemples"])
    lignes += [
        "=" * 72,
        "Code de retour : "
        + ("0 (anomalies mineures éventuelles)" if resultat["code_retour"] == 0 else "2 (fichier inutilisable)"),
    ]
    return "\n".join(lignes) + "\n"


def ecrire_rapport(resultat: Mapping[str, Any], chemin: Path) -> Path:
    """Écrit le rapport, jamais dans ``data/`` si le chemin par défaut est utilisé."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(_texte(resultat), encoding="utf-8")
    return chemin


def analyser_depuis_racine(
    racine: Path | str | None = None,
    *,
    csv_path: Path | str | None = None,
    points_path: Path | str | None = None,
    rapport: Path | str | None = None,
) -> dict[str, Any]:
    """Charge les fichiers réels et analyse la jointure."""
    base = Path(racine) if racine is not None else RACINE_PROJET
    if str(base) not in sys.path:
        sys.path.insert(0, str(base))
    from src.roads.graph import load_graph

    table_path = Path(csv_path) if csv_path is not None else base / "data" / "gis" / "troncons_risque_jointure.csv"
    points_path = Path(points_path) if points_path is not None else base / "data" / "gis" / "points_sensibles_routes.geojson"
    erreurs_fichiers: list[str] = []
    try:
        table = pd.read_csv(table_path)
    except (OSError, pd.errors.ParserError, pd.errors.EmptyDataError) as erreur:
        table = None
        erreurs_fichiers.append(f"table illisible : {erreur}")
    points, erreur_points = _lire_points(points_path)
    if erreur_points:
        erreurs_fichiers.append(erreur_points)
    try:
        graph = load_graph(warn=False)
    except Exception as erreur:  # noqa: BLE001 — le script doit produire un rapport
        graph = nx.MultiDiGraph()
        erreurs_fichiers.append(f"graphe illisible : {erreur}")
    resultat = analyser_jointure(
        graph,
        table,
        points,
        csv_path=table_path,
        points_path=points_path,
    )
    resultat["erreurs"].extend(erreurs_fichiers)
    if erreurs_fichiers:
        resultat["utilisable"] = False
        resultat["code_retour"] = 2
    if rapport is not None:
        ecrire_rapport(resultat, Path(rapport))
    return resultat


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--racine", default=str(RACINE_PROJET))
    parser.add_argument(
        "--rapport",
        default="docs/verification_jointure.txt",
        help="rapport lisible (par défaut : docs/verification_jointure.txt)",
    )
    options = parser.parse_args(argv)
    resultat = analyser_depuis_racine(
        options.racine, rapport=Path(options.racine) / options.rapport
    )
    print(_texte(resultat))
    return int(resultat["code_retour"])


if __name__ == "__main__":
    raise SystemExit(main())
