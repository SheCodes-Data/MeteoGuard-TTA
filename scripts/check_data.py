"""État des fichiers de données attendus par MeteoGuard TTA.

Usage (depuis la racine du projet) :

    python scripts/check_data.py

Le script ne lit pas le contenu des données : il vérifie leur présence, leur
taille et rappelle le repli de l'application lorsqu'elles manquent. Il ne
plante jamais si un fichier ou un dossier est absent.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Final

RACINE_PROJET: Final[Path] = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class EtatFichier:
    """Présence, taille et repli d'un fichier ou dossier attendu."""

    chemin: str
    description: str
    present: bool
    taille_octets: int | None
    repli: str
    usage: str = ""


#: Fichiers suivis, dans l'ordre de lecture de l'application.
FICHIERS_ATTENDUS: Final[tuple[tuple[str, str, str], ...]] = (
    (
        "data/graph.graphml",
        "Graphe routier OpenStreetMap",
        "graphe de démonstration et bandeau jaune",
    ),
    (
        "data/villages.csv",
        "Villages suivis (nom, lat, lon, population)",
        "aucun village suivi",
    ),
    (
        "data/flood_events.csv",
        "Points d'inondation documentés",
        "aucun point d'inondation affiché",
    ),
    (
        "data/gis/corridor_tta.geojson",
        "Emprise du corridor TTA",
        "contour du corridor masqué",
    ),
    (
        "data/gis/susceptibilite_sig.geojson",
        "Susceptibilité SIG multicritère",
        "zones circulaires de démonstration",
    ),
    (
        "data/gis/susceptibilite_ml.geojson",
        "Susceptibilité Machine learning finale",
        "version provisoire si présente, sinon démonstration",
    ),
    (
        "data/gis/susceptibilite_ml_provisoire.geojson",
        "Susceptibilité Machine learning provisoire",
        "modèle final si présent, sinon démonstration",
    ),
    (
        "data/gis/troncons_risque_jointure.csv",
        "Table des routes sensibles (Pack 3)",
        "couche Routes sensibles masquée et scénario Pack 3 absent",
    ),
    (
        "data/gis/points_sensibles_routes.geojson",
        "GeoJSON des routes sensibles (Pack 3)",
        "couche GeoJSON Pack 3 masquée",
    ),
)


def _taille_lisible(octets: int) -> str:
    """Taille lisible en o, Ko ou Mo (français)."""
    if octets < 1024:
        return f"{octets} o"
    if octets < 1024 * 1024:
        return f"{octets / 1024:.1f} Ko"
    return f"{octets / (1024 * 1024):.1f} Mo"


def _ligne(racine: Path, chemin: str, description: str, repli: str) -> EtatFichier:
    """État d'un fichier, sans lever d'exception."""
    cible = racine / chemin
    try:
        present = cible.is_file()
        taille = cible.stat().st_size if present else None
    except OSError:
        present = False
        taille = None
    return EtatFichier(
        chemin=chemin,
        description=description,
        present=present,
        taille_octets=taille,
        repli=repli,
    )


def _etats_ml(racine: Path) -> list[EtatFichier]:
    """États du modèle ML final et de sa version provisoire.

    Le fichier final est prioritaire ; la version provisoire n'est utilisée
    que s'il est absent, et reste alors signalée comme provisoire.
    """
    final = _ligne(
        racine,
        "data/gis/susceptibilite_ml.geojson",
        "Susceptibilité Machine learning finale",
        "version provisoire utilisée avec la mention « provisoire », sinon démonstration",
    )
    provisoire = _ligne(
        racine,
        "data/gis/susceptibilite_ml_provisoire.geojson",
        "Susceptibilité Machine learning provisoire",
        "modèle final si présent, sinon démonstration",
    )
    if final.present:
        final = EtatFichier(
            **{**final.__dict__, "usage": "utilisé (modèle final prioritaire)"}
        )
        provisoire = EtatFichier(
            **{
                **provisoire.__dict__,
                "usage": (
                    "ignoré (modèle final prioritaire)" if provisoire.present else ""
                ),
            }
        )
    elif provisoire.present:
        provisoire = EtatFichier(
            **{
                **provisoire.__dict__,
                "usage": "utilisé avec la mention « provisoire »",
            }
        )
    else:
        final = EtatFichier(
            **{**final.__dict__, "repli": "zones circulaires de démonstration"}
        )
        provisoire = EtatFichier(
            **{**provisoire.__dict__, "repli": "zones circulaires de démonstration"}
        )
    return [final, provisoire]


def verifier_donnees(racine: Path | str | None = None) -> list[EtatFichier]:
    """Liste l'état de chaque donnée attendue, sans jamais planter."""
    base = Path(racine) if racine is not None else RACINE_PROJET
    connus = {
        "data/gis/susceptibilite_ml.geojson",
        "data/gis/susceptibilite_ml_provisoire.geojson",
    }
    etats: list[EtatFichier] = []
    for chemin, description, repli in FICHIERS_ATTENDUS:
        if chemin in connus:
            continue
        etats.append(_ligne(base, chemin, description, repli))
    etats.extend(_etats_ml(base))

    # Le dossier des rasters ML est suivi comme un ensemble, pas fichier par
    # fichier : son absence masque seulement le score raster.
    dossier_ml = base / "data" / "ml"
    try:
        fichiers_ml = sorted(
            fichier for fichier in dossier_ml.iterdir() if fichier.is_file()
        )
    except OSError:
        fichiers_ml = []
    taille_ml = 0
    for fichier in fichiers_ml:
        try:
            taille_ml += fichier.stat().st_size
        except OSError:
            continue
    etats.append(
        EtatFichier(
            chemin="data/ml/",
            description="Rasters du score Machine learning",
            present=bool(fichiers_ml),
            taille_octets=taille_ml if fichiers_ml else None,
            repli="score raster ML masqué ; la couche de susceptibilité reste disponible",
        )
    )

    # Les autres GeoJSON de data/gis sont listés pour information : ils ne sont
    # pas consommés automatiquement par les pages actuelles.
    connus_geojson = {
        "corridor_tta.geojson",
        "susceptibilite_sig.geojson",
        "susceptibilite_ml.geojson",
        "susceptibilite_ml_provisoire.geojson",
        "points_sensibles_routes.geojson",
    }
    dossier_gis = base / "data" / "gis"
    try:
        autres = sorted(
            fichier
            for fichier in dossier_gis.glob("*.geojson")
            if fichier.is_file() and fichier.name not in connus_geojson
        )
    except OSError:
        autres = []
    for fichier in autres:
        try:
            taille = fichier.stat().st_size
        except OSError:
            taille = None
        etats.append(
            EtatFichier(
                chemin=f"data/gis/{fichier.name}",
                description="Autre couche GeoJSON",
                present=True,
                taille_octets=taille,
                repli="ignorée par l'application actuelle",
            )
        )
    return etats


def verifier_rattachements(racine: Path | str | None = None) -> list[tuple[str, str, float]]:
    """Liste les rattachements au-delà du seuil d'alerte (1000 m par défaut).

    Renvoie une liste de tuples (type, nom, distance_m). Ne plante jamais si
    le graphe ou les villages sont absents/illisibles.
    """
    base = Path(racine) if racine is not None else RACINE_PROJET
    alertes: list[tuple[str, str, float]] = []
    try:
        import sys

        if str(base) not in sys.path:
            sys.path.insert(0, str(base))
        from src.roads.graph import (
            SEUIL_RATTACHEMENT_M,
            load_graph,
            load_villages,
            rattachements_table,
        )

        graph = load_graph(warn=False)
        villages = load_villages()
        table = rattachements_table(graph, villages, seuil_m=SEUIL_RATTACHEMENT_M)
        for row in table.itertuples(index=False):
            if str(row.statut) == "rattachement à vérifier":
                alertes.append((str(row.type), str(row.nom), float(row.distance_m)))
    except Exception:  # noqa: BLE001 — données absentes ou graphe illisible
        return []
    return alertes


def verifier_jointure(racine: Path | str | None = None) -> dict | None:
    """Résumé du contrôle de jointure, sans écrire de rapport."""
    try:
        import sys

        dossier_scripts = str(Path(__file__).resolve().parent)
        if dossier_scripts not in sys.path:
            sys.path.insert(0, dossier_scripts)
        from check_join import analyser_depuis_racine

        return analyser_depuis_racine(racine, rapport=None)
    except Exception:  # noqa: BLE001 — le contrôle ne doit pas casser check_data
        return None


def main(argv: list[str] | None = None) -> int:
    """Affiche l'état des données et renvoie toujours 0."""
    parser = argparse.ArgumentParser(
        description="Vérifie les fichiers de données attendus par MeteoGuard TTA."
    )
    parser.add_argument(
        "--racine",
        default=str(RACINE_PROJET),
        help="racine du projet (par défaut : dossier du script)",
    )
    options = parser.parse_args(argv)
    etats = verifier_donnees(options.racine)

    print("MeteoGuard TTA — état des données")
    print("=" * 78)
    for etat in etats:
        if etat.present:
            taille = _taille_lisible(etat.taille_octets or 0)
            print(f"  PRÉSENT  {etat.chemin}  ({taille})")
            print(f"           {etat.description}")
            if etat.usage:
                print(f"           Rôle : {etat.usage}")
            print(f"           Si absent : {etat.repli}")
        else:
            print(f"  ABSENT   {etat.chemin}")
            print(f"           {etat.description}")
            print(f"           Repli : {etat.repli}")
    print("=" * 78)
    print(
        "Aucun fichier n'est obligatoire : l'application démarre toujours avec "
        "les replis indiqués."
    )

    jointure = verifier_jointure(options.racine)
    print("=" * 78)
    if jointure is None:
        print("Contrôle de jointure : non exécuté (données ou moteur indisponibles).")
    else:
        print("Contrôle de jointure Géoinformation :")
        print(f"  - table utilisable : {'oui' if jointure['utilisable'] else 'non'}")
        print(
            f"  - arêtes du graphe absentes de la table : "
            f"{jointure['graphe_absentes_table']}"
        )
        print(
            f"  - clés de la table absentes du graphe : "
            f"{jointure['table_absentes_graphe']}"
        )
        print(
            f"  - longueurs incohérentes (> 10 %) : "
            f"{jointure['longueurs_incoherentes']}"
        )
        if not jointure["utilisable"]:
            print("  - rapport détaillé : python scripts/check_join.py")

    alertes = verifier_rattachements(options.racine)
    print("=" * 78)
    if alertes:
        print("Rattachements à vérifier (distance > seuil) :")
        for type_objet, nom, distance in alertes:
            print(f"  - {type_objet} « {nom} » : {distance:.0f} m — rattachement à vérifier")
    else:
        print("Aucun rattachement à vérifier (tous sous le seuil).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
