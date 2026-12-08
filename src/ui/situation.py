"""Aides de la page « Situation » : état des données, urgences, tuiles.

Le module n'invente aucune donnée : il lit les fichiers du projet
(``data/villages.csv``, ``data/graph.graphml``, ``data/gis/*.geojson``,
``data/flood_events.csv``) et les résultats déjà calculés par ``src/roads``.
Aucune couleur n'est écrite ici : tout vient de ``src/ui/colors.py``.
"""

from __future__ import annotations

import html
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final, Iterable, Mapping

import pandas as pd
import streamlit as st

from ..gis.loader import has_susceptibility, is_provisional
from ..roads.graph import DATA_DIR, EdgeKey, is_demo
from ..roads.stats import part_du_reseau
from .badge import badge
from .style import status_badge

#: Fichiers de données dont la date de modification est suivie.
FICHIERS_SUIVIS: Final[tuple[Path, ...]] = (
    DATA_DIR / "villages.csv",
    DATA_DIR / "flood_events.csv",
    DATA_DIR / "graph.graphml",
)

# Numéros d'urgence marocains affichés sur la page Situation.
# À vérifier avec la Protection civile avant toute mise en production.
NUMEROS_URGENCE: Final[tuple[tuple[str, str], ...]] = (
    ("Protection civile", "15"),
    ("Police", "19"),
    ("Gendarmerie royale", "177"),
)
#: Alias conservé pour compatibilité.
URGENCES = NUMEROS_URGENCE


@dataclass(frozen=True)
class EtatDonnees:
    """État affiché des données chargées et date de leur dernière mise à jour."""

    libelle: str
    niveau: str
    explication: str
    derniere_maj: datetime | None = None


def derniere_modification(chemins: Iterable[Path] | None = None) -> datetime | None:
    """Date de modification la plus récente des fichiers de données du projet.

    Les couches ``data/gis/*.geojson`` sont ajoutées aux fichiers suivis quand
    elles existent. Renvoie ``None`` si aucun fichier n'est lisible : aucune
    date n'est alors inventée.
    """
    fichiers = list(FICHIERS_SUIVIS if chemins is None else chemins)
    gis_dir = DATA_DIR / "gis"
    if chemins is None and gis_dir.is_dir():
        fichiers.extend(sorted(gis_dir.glob("*.geojson")))

    dates: list[datetime] = []
    for fichier in fichiers:
        try:
            dates.append(datetime.fromtimestamp(Path(fichier).stat().st_mtime))
        except OSError:
            continue
    return max(dates) if dates else None


def _donnees_validees() -> bool:
    """Vrai si les données sont explicitement marquées validées dans
    ``data/statut_donnees.json``.

    Par défaut (fichier absent ou statut non « validé »), les données sont
    considérées comme livrées mais non validées.
    """
    chemin = DATA_DIR / "statut_donnees.json"
    try:
        with chemin.open("r", encoding="utf-8") as fichier:
            contenu = json.load(fichier)
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    if not isinstance(contenu, dict):
        return False
    statut_global = str(contenu.get("statut_global", "")).strip().lower()
    if statut_global == "valide":
        return True
    donnees = contenu.get("donnees")
    if isinstance(donnees, dict) and donnees:
        return all(
            str(valeur).strip().lower() == "valide" for valeur in donnees.values()
        )
    return False


def etat_donnees(graph: object, methode: str) -> EtatDonnees:
    """État des données : « Démonstration », « Provisoire » ou « Validé ».

    * démonstration : le graphe routier est le graphe de secours construit par
      le moteur, pas le réseau OpenStreetMap ;
    * provisoire : la couche de susceptibilité vient de la maquette ou du
      modèle ML non finalisé ;
    * validé : graphe OSM réel et couche SIG livrée dans ``data/gis``.
    """
    derniere = derniere_modification()
    if is_demo(graph):
        return EtatDonnees(
            "Démonstration",
            "demonstration",
            "Graphe de démonstration : le réseau OpenStreetMap n'est pas chargé, "
            "les temps de trajet sont illustratifs.",
            derniere,
        )
    if not has_susceptibility(methode) or is_provisional(methode):
        return EtatDonnees(
            "Provisoire",
            "moyen",
            "Couche de susceptibilité provisoire (maquette ou modèle ML non "
            "finalisé) : les niveaux peuvent encore changer.",
            derniere,
        )
    if not _donnees_validees():
        return EtatDonnees(
            "Données",
            "neutre",
            "",
            derniere,
        )
    return EtatDonnees(
        "Validé",
        "ok",
        "Graphe routier OpenStreetMap et couche de susceptibilité livrée dans "
        "data/gis. Données explicitement marquées validées.",
        derniere,
    )


def afficher_etat_donnees(etat: EtatDonnees) -> None:
    """Badge discret d'état des données, avec son explication en une ligne.

    Même pour un état « Démonstration » ou « Provisoire », on rappelle que les
    données ne sont pas validées tant que ``statut_donnees.json`` ne les marque
    pas « valide ».
    """
    col_badge, col_note = st.columns([1, 3.4], vertical_alignment="center")
    with col_badge:
        badge(etat.libelle)
    with col_note:
        st.caption(etat.explication)
    if not _donnees_validees():
        st.caption(
            "Données non validées : statut_donnees.json ne les marque pas « valide »."
        )


def bandeau_urgences() -> None:
    """Bandeau « En cas de danger » : numéros cliquables sur téléphone.

    Les numéros sont des liens ``tel:`` pour composer directement depuis un
    mobile. Ils restent à confirmer auprès de la Protection civile.
    """
    liens = "".join(
        f'<a href="tel:{numero}">{html.escape(libelle)} '
        f"<strong>{html.escape(numero)}</strong></a>"
        for libelle, numero in NUMEROS_URGENCE
    )
    st.markdown(
        '<div class="mg-urgence" role="region" aria-label="Numéros d\'urgence">'
        '<span class="mg-urgence-titre">En cas de danger</span>'
        f"{liens}"
        '<span class="mg-urgence-note">Numéros à vérifier auprès de la '
        "Protection civile. MeteoGuard informe, mais ne donne pas de consigne "
        "de sécurité : suivez les autorités.</span>"
        "</div>",
        unsafe_allow_html=True,
    )


def part_risque_eleve(
    scores: Mapping[EdgeKey, float], total_troncons: int
) -> tuple[float, int, int]:
    """Part des tronçons en risque « Élevé » ou « Très élevé ».

    Le dénominateur est le nombre de tronçons physiques du réseau, comme dans
    les scénarios du moteur (``part_reseau``). Renvoie
    ``(part, tronçons à risque élevé, total)`` ; la part vaut 0 sur réseau vide.
    """
    from ..roads.risk import high_risk_count

    total = max(0, int(total_troncons))
    hauts = high_risk_count(scores)
    part = part_du_reseau(hauts, total)
    return part, hauts, total


def nombre_ponts(ranking: pd.DataFrame | None) -> int:
    """Tronçons dont la fermeture coupe au moins un trajet de référence.

    Le classement critique évalue les ponts du réseau et les tronçons les plus
    impactants ; ``trajets_coupes`` indique combien de trajets village →
    destination deviennent impossibles. Aucun chiffre n'est extrapolé : les
    tronçons non évalués par le classement ne sont pas comptés.
    """
    if ranking is None or ranking.empty or "trajets_coupes" not in ranking.columns:
        return 0
    coupes = pd.to_numeric(ranking["trajets_coupes"], errors="coerce").fillna(0)
    return int((coupes > 0).sum())


def formater_date(valeur: datetime | None) -> str:
    """Date au format français (jj/mm/aaaa), ou « — » si elle est inconnue."""
    return valeur.strftime("%d/%m/%Y") if valeur is not None else "—"
