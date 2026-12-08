"""Filtres et affichage des événements documentés.

Les dates du fichier sont irrégulières : la lecture passe par
``src.demo.reports.parse_event_date`` (année seule, mois facultatif, première
date d'une période) et la chaîne d'origine reste affichée telle quelle.
"""

from __future__ import annotations

import html
import unicodedata

import pandas as pd

from ..demo.reports import event_dates, event_year
from .colors import PALETTE

#: Libellé du filtre « toutes les années ».
TOUTES_ANNEES: str = "Toutes les années"

#: Précisions reconnues dans ``data/flood_events.csv``.
PRECISIONS: tuple[str, ...] = ("exacte", "quartier", "ville")

#: En-têtes du tableau HTML des événements.
EVENT_TABLE_COLUMNS: tuple[str, ...] = ("Date", "Lieu", "Type", "Précision", "Source")

#: Précisions retenues pour les statistiques de validation.
PRECISIONS_VALIDATION: tuple[str, ...] = ("exacte", "quartier")


def annees_evenements(events: pd.DataFrame) -> list[str]:
    """Années présentes dans les événements, de la plus récente à la plus ancienne."""
    if events is None or events.empty or "date" not in events.columns:
        return []
    annees = {annee for annee in (event_year(valeur) for valeur in events["date"]) if annee is not None}
    return [str(annee) for annee in sorted(annees, reverse=True)]


def filtrer_evenements(events: pd.DataFrame, annee: str | None) -> pd.DataFrame:
    """Événements de l'année choisie ; tous si ``annee`` vaut ``TOUTES_ANNEES``."""
    if events is None or events.empty:
        return events if events is not None else pd.DataFrame()
    if not annee or annee == TOUTES_ANNEES:
        return events
    cible = int(annee)
    masque = events["date"].map(lambda valeur: event_year(valeur) == cible)
    return events.loc[masque.astype(bool)]


def trier_evenements(
    events: pd.DataFrame, *, ascending: bool = False
) -> pd.DataFrame:
    """Trie les événements par date analysée, sans modifier les colonnes.

    Les dates illisibles restent en fin de tableau ; le tri ne dépend donc plus
    de l'ordre lexicographique des chaînes originales.
    """
    if events is None or events.empty:
        return events
    dates = event_dates(events)
    if dates.empty:
        return events
    ordre = dates.sort_values(ascending=ascending, na_position="last").index
    return events.loc[ordre]


def lien_source(source: object, url: object = "") -> str:
    """Texte de source, transformé en lien cliquable si ``source_url`` existe."""
    texte = str(source or "").strip()
    adresse = str(url or "").strip()
    if adresse.startswith(("http://", "https://")):
        return f"[{texte or adresse}]({adresse})"
    return texte or "—"


def filtrer_par_precision(
    events: pd.DataFrame,
    precisions: tuple[str, ...] = PRECISIONS_VALIDATION,
) -> pd.DataFrame:
    """Ne garde que les événements dont la précision figure dans ``precisions``.

    Filtre facultatif, utilisé pour les statistiques de validation : sans
    colonne ``precision`` (ou sans tableau), les événements restent inchangés
    afin de ne jamais masquer de point par surprise.
    """
    if events is None or events.empty or "precision" not in events.columns:
        return events
    retenues = set(precisions)
    masque = events["precision"].map(
        lambda valeur: precision_libelle(valeur) in retenues
    )
    return events.loc[masque.astype(bool)]


def precision_libelle(precision: object) -> str | None:
    """Précision reconnue (« exacte », « quartier », « ville »), insensible aux accents."""
    texte = unicodedata.normalize("NFKD", str(precision or "").strip().casefold())
    texte = "".join(caractere for caractere in texte if not unicodedata.combining(caractere))
    texte = " ".join(texte.split())
    return texte if texte in PRECISIONS else None


def badge_precision(precision: object) -> str:
    """Pastille discrète de précision (HTML), vide si la valeur est absente ou inconnue.

    Les couleurs viennent de :mod:`src.ui.colors` ; le style est en ligne pour
    fonctionner aussi bien dans Streamlit que dans les infobulles de la carte.
    """
    libelle = precision_libelle(precision)
    if libelle is None:
        return ""
    couleur = PALETTE["steel"]
    return (
        '<span class="mg-precision-badge" style="display:inline-block;'
        f"padding:0 7px;margin-left:6px;border:1px solid {couleur};"
        f"border-radius:999px;color:{couleur};font-size:0.66rem;"
        "font-weight:600;letter-spacing:0.06em;text-transform:uppercase;"
        'white-space:nowrap;vertical-align:middle;">'
        f"{libelle}</span>"
    )


def detail_evenement(evenement: object) -> str:
    """Ligne de détail d'un événement : type, puis précision si elle est fournie."""
    type_evenement = str(getattr(evenement, "type", "") or "").strip()
    precision = str(getattr(evenement, "precision", "") or "").strip()
    return f"{type_evenement} · {precision}" if precision else type_evenement


def detail_evenement_html(evenement: object) -> str:
    """Détail d'un événement en HTML : type suivi de la pastille de précision."""
    type_evenement = html.escape(
        str(getattr(evenement, "type", "") or "").strip()
    )
    return f"{type_evenement}{badge_precision(getattr(evenement, 'precision', ''))}"


def lien_source_html(source: object, url: object = "") -> str:
    """Source en HTML : lien cliquable dans un nouvel onglet si ``source_url`` existe.

    Sans adresse valide, seul le texte de la source est affiché : aucun lien vide.
    """
    texte = html.escape(str(source or "").strip())
    adresse = str(url or "").strip()
    if adresse.startswith(("http://", "https://")):
        sure = html.escape(adresse, quote=True)
        return (
            f'<a href="{sure}" target="_blank" rel="noopener">'
            f"{texte or sure}</a>"
        )
    return texte or "—"


def tableau_evenements_html(events: pd.DataFrame) -> str:
    """Tableau HTML des événements : badge de précision et source cliquable.

    Remplace ``st.dataframe`` pour afficher la précision sous forme de pastille
    et les liens avec ``target="_blank"`` et ``rel="noopener"``.
    """
    if events is None or events.empty:
        return ""
    lignes: list[str] = []
    for evenement in events.itertuples(index=False):
        date = html.escape(str(getattr(evenement, "date", "") or ""))
        lieu = html.escape(str(getattr(evenement, "lieu", "") or ""))
        type_evenement = html.escape(
            str(getattr(evenement, "type", "") or "").strip()
        )
        badge = badge_precision(getattr(evenement, "precision", "")) or "—"
        source = lien_source_html(
            getattr(evenement, "source", ""),
            getattr(evenement, "source_url", ""),
        )
        lignes.append(
            "<tr>"
            f"<td>{date}</td><td>{lieu}</td><td>{type_evenement}</td>"
            f"<td>{badge}</td><td>{source}</td>"
            "</tr>"
        )
    entetes = "".join(f"<th>{nom}</th>" for nom in EVENT_TABLE_COLUMNS)
    return (
        '<table class="mg-events-table"><thead><tr>'
        + entetes
        + "</tr></thead><tbody>"
        + "".join(lignes)
        + "</tbody></table>"
    )
