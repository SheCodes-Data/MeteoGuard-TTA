"""Palette unique, CSS commun et composants d'affichage de MeteoGuard TTA.

Toutes les couleurs du projet sont définies ici (le fichier
``.streamlit/config.toml`` reprend les mêmes valeurs, TOML ne pouvant pas
importer Python). Aucune page ni aucun module ne doit écrire de couleur en dur.

Palette de marque :
    Oxford Blue #02122F — texte et titres
    Storm       #23354D — couleur principale, barre latérale
    Steel       #495B7D — éléments secondaires
    Frost Blue  #8BA3C5 — accents, réseau routier en fond de carte
    Moonlight   #F0ECDD — fond de page
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import streamlit as st

from .colors import NIVEAU_COLORS, PALETTE, rgba

#: Racine du projet (dossier ``meteoguard/``).
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[2]

#: Logo affiché dans la barre latérale (facultatif).
LOGO_PATH: Final[Path] = PROJECT_ROOT / "assets" / "logo.png"

#: Couleurs des badges de statut : (fond, texte).
_BADGE_COLORS: Final[dict[str, tuple[str, str]]] = {
    "faible": (PALETTE["surface"], PALETTE["steel"]),
    "moyen": (PALETTE["frost"], PALETTE["oxford"]),
    "eleve": (PALETTE["allonge"], PALETTE["moonlight"]),
    "critique": (PALETTE["ferme"], PALETTE["moonlight"]),
    "demonstration": (PALETTE["steel"], PALETTE["moonlight"]),
    "ok": (PALETTE["detour"], PALETTE["moonlight"]),
    "info": (PALETTE["surface"], PALETTE["storm"]),
}

#: Accent et libellé par défaut des encadrés ``callout``.
_CALLOUT_STYLES: Final[dict[str, tuple[str, str]]] = {
    "info": (PALETTE["steel"], "Information"),
    "avertissement": (PALETTE["allonge"], "Avertissement"),
    "demonstration": (PALETTE["frost"], "Démonstration"),
    "succes": (PALETTE["detour"], "OK"),
}

# Feuille de style : les jetons @nom@ sont remplacés par la palette, ce qui
# évite d'échapper les accolades CSS dans une f-string.
_CSS_TEMPLATE: Final[str] = """
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
  .mg-hero {
    background: @surface@;
    border: 1px solid @bordure@;
    border-radius: 12px;
    padding: 24px 28px;
    margin-bottom: 18px;
    box-shadow: 0 1px 3px rgba(2, 18, 47, 0.06);
  }
  .mg-hero h1 {
    color: @oxford@;
    font-family: var(--mg-font-sans);
    font-size: 2.1rem;
    font-weight: 600;
    margin: 0 0 8px 0;
  }
  .mg-hero p {
    color: @steel@;
    margin: 0;
    font-size: 1.05rem;
  }
  .mg-metric {
    background: @surface@;
    border: 1px solid @bordure@;
    border-top: 4px solid @storm@;
    border-radius: 10px;
    padding: 16px 18px;
    min-height: 108px;
    box-shadow: 0 1px 3px rgba(2, 18, 47, 0.06);
  }
  .mg-metric-label {
    color: @steel@;
    font-size: 0.78rem;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    font-weight: 600;
  }
  .mg-metric-value {
    color: @oxford@;
    font-family: var(--mg-font-serif);
    font-size: 2rem;
    font-weight: 600;
    line-height: 1.2;
    margin: 4px 0;
  }
  .mg-metric-help {
    color: @steel@;
    font-size: 0.78rem;
  }
  .mg-legend {
    background: @surface@;
    border: 1px solid @bordure@;
    border-radius: 10px;
    padding: 8px 12px;
    font-family: var(--mg-font-sans);
    font-size: 12px;
    color: @oxford@;
    box-shadow: 0 1px 3px rgba(2, 18, 47, 0.08);
  }
  .mg-panel {
    border: 1px solid @bordure@;
    border-radius: 10px;
    padding: 12px 14px;
    background: @surface@;
  }
  .mg-panel-title {
    color: @storm@;
    font-family: var(--mg-font-serif);
    font-size: 1.05rem;
    font-weight: 600;
    margin: 0 0 8px 0;
  }
  .mg-legend strong {
    color: @oxford@;
    display: block;
    margin-bottom: 4px;
  }
  .mg-legend span.dot {
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 2px;
    margin-right: 6px;
  }
  /* Typographie */
  :root {
    --mg-font-serif: 'Inter', system-ui, sans-serif;
    --mg-font-sans: 'Inter', system-ui, sans-serif;
    --mg-color-oxford: @oxford@;
    --mg-color-storm: @storm@;
    --mg-color-steel: @steel@;
    --mg-color-frost: @frost@;
    --mg-color-surface: @surface@;
    --mg-color-bordure: @bordure@;
    --mg-radius: 10px;
    --mg-radius-lg: 12px;
    --mg-shadow: 0 1px 3px rgba(2, 18, 47, 0.06);
    --mg-space: 0.85rem;
  }
  .stApp, .stMarkdown, .stText, .stCaption, [data-testid="stWidgetLabel"] p {
    font-family: var(--mg-font-sans);
  }
  h1, h2, h3, h4 {
    font-family: var(--mg-font-serif);
    color: @oxford@;
    line-height: 1.25;
    margin-top: 1.2rem;
    margin-bottom: 0.6rem;
  }
  h1 { font-size: 2.2rem; font-weight: 600; }
  h2 { font-size: 1.6rem; font-weight: 600; }
  h3 { font-size: 1.25rem; font-weight: 600; }
  p, li { line-height: 1.6; }
  .mg-prose { max-width: 720px; margin: 0 auto; }
  .mg-quote {
    border-left: 4px solid @storm@;
    padding: 12px 18px;
    margin: 12px 0 18px 0;
    font-family: var(--mg-font-serif);
    font-size: 1.25rem;
    color: @oxford@;
    background: @surface@;
    border-radius: 0 8px 8px 0;
  }

  /* Boutons */
  .stButton > button {
    background: @storm@;
    color: @moonlight@;
    border: none;
    border-radius: 10px;
    font-weight: 500;
    padding: 0.45rem 1.1rem;
    transition: background 0.15s ease;
  }
  .stButton > button:hover {
    background: @steel@;
    color: @moonlight@;
  }
  .stButton > button[kind="secondary"] {
    background: transparent;
    color: @storm@;
    border: 1px solid @storm@;
  }
  .stButton > button[kind="secondary"]:hover {
    background: @surface@;
  }

  /* Champs et sélecteurs */
  .stTextInput input, .stNumberInput input, .stTextArea textarea,
  [data-baseweb="select"] > div, .stDateInput input {
    border: 1px solid @bordure@ !important;
    border-radius: 8px !important;
  }

  /* Barre latérale Oxford Blue : textes en Moonlight. */
  [data-testid="stSidebar"] {
    background: @oxford@;
  }
  [data-testid="stSidebar"] a[aria-current="page"] {
    background: @steel@;
    color: @frost@;
  }
  .mg-info-banner {
    background: @surface@;
    border: 1px solid @bordure@;
    border-left: 4px solid @steel@;
    border-radius: 6px;
    padding: 8px 14px;
    margin: 6px 0 14px 0;
    font-size: 0.85rem;
    color: @oxford@;
  }
  .mg-info-banner strong { color: @storm@; }
  .mg-badge {
    display: inline-block;
    padding: 1px 8px;
    border-radius: 999px;
    background: @steel@;
    color: @moonlight@;
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    vertical-align: middle;
  }

  /* Tableau des événements documentés (badges de précision, liens source) */
  div[data-testid="stMarkdownContainer"] .mg-events-table {
    width: 100%;
    border-collapse: collapse;
    border: none;
    font-size: 0.82rem;
    color: @oxford@;
    margin: 4px 0 6px 0;
  }
  div[data-testid="stMarkdownContainer"] .mg-events-table th {
    text-align: left;
    padding: 6px 10px;
    border: none;
    border-bottom: 1px solid @bordure@;
    background: transparent;
    color: @steel@;
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.07em;
    text-transform: uppercase;
  }
  div[data-testid="stMarkdownContainer"] .mg-events-table td {
    padding: 7px 10px;
    border: none;
    border-bottom: 1px solid @bordure@;
    background: transparent;
    color: @oxford@;
    vertical-align: middle;
  }
  div[data-testid="stMarkdownContainer"] .mg-events-table tr:last-child td {
    border-bottom: none;
  }
  div[data-testid="stMarkdownContainer"] .mg-events-table a {
    color: @steel@;
    text-decoration: none;
    border-bottom: 1px solid @frost@;
  }
  div[data-testid="stMarkdownContainer"] .mg-events-table a:hover {
    color: @oxford@;
    border-bottom-color: @oxford@;
  }
  div[data-testid="stMarkdownContainer"] .mg-event-source {
    margin: -6px 0 12px 0;
    color: @steel@;
    font-size: 0.78rem;
  }
  div[data-testid="stMarkdownContainer"] .mg-event-source a {
    color: @steel@;
    text-decoration: none;
    border-bottom: 1px solid @frost@;
  }

  /* Navigation du haut : soulignement bleu pour la page active. */
  [data-testid="stTopNav"] a {
    background: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    padding: 6px 12px;
    color: @oxford@;
    text-decoration: none;
  }
  [data-testid="stTopNav"] a:hover {
    border-bottom-color: @steel@;
    color: @storm@;
  }
  [data-testid="stTopNav"] a[aria-current="page"] {
    background: transparent;
    border-bottom: 2px solid @storm@;
    color: @storm@;
    font-weight: 600;
  }
  [data-testid="stTopNav"] a[aria-current="page"] p,
  [data-testid="stTopNav"] a[aria-current="page"] span {
    color: @storm@;
  }
  /* Sections de navigation du haut : boutons déroulants en pastilles. */
  [data-testid="stTopNav"] button {
    background: @surface@;
    border: 1px solid @bordure@;
    border-radius: 999px;
    padding: 5px 14px;
    color: @oxford@;
  }
  [data-testid="stTopNav"] button:hover {
    border-color: @storm@;
    color: @storm@;
  }

  [data-testid="stSidebar"] h2,
  [data-testid="stSidebar"] h3 {
    color: @moonlight@;
  }
  [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
  [data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {
    color: @moonlight@;
  }
  [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
    color: @frost@;
  }
  [data-testid="stSidebarNav"] a span {
    color: @moonlight@;
  }
  [data-testid="stSidebarNav"] a:hover {
    background: @steel@;
    border-radius: 6px;
  }
  [data-testid="stSidebarNav"] a[aria-current="page"] {
    background: @steel@;
    border-radius: 6px;
  }
  /* En-tête compact des pages carte */
  .mg-compact-header {
    background: @surface@;
    border: 1px solid @bordure@;
    border-left: 4px solid @storm@;
    border-radius: 10px;
    padding: 8px 14px;
    margin: 4px 0 12px 0;
    display: flex;
    align-items: baseline;
    gap: 10px;
    flex-wrap: wrap;
  }
  .mg-compact-header .mg-compact-title {
    font-family: var(--mg-font-serif);
    color: @storm@;
    font-size: 1.25rem;
    font-weight: 600;
    margin: 0;
  }
  .mg-compact-header .mg-compact-subtitle {
    color: @steel@;
    font-size: 0.85rem;
    margin: 0;
  }
  .mg-compact-header .mg-compact-status {
    margin-left: auto;
    display: inline-flex;
    align-items: center;
  }

  /* Cartes repliables du panneau latéral */
  .st-key-mg-side-card, .st-key-mg-side-card-principale {
    background: @surface@;
    border: 1px solid @bordure@;
    border-radius: 10px;
    margin-bottom: 10px;
    overflow: hidden;
  }
  .st-key-mg-side-card-principale {
    border-left: 4px solid @storm@;
  }
  .st-key-mg-side-card [data-testid="stExpander"] summary,
  .st-key-mg-side-card-principale [data-testid="stExpander"] summary {
    font-family: var(--mg-font-serif);
    color: @storm@;
    font-weight: 600;
    padding: 10px 12px;
  }
  .st-key-mg-side-card-principale [data-testid="stExpander"] summary {
    color: @moonlight@;
    background: @storm@;
  }
  .st-key-mg-side-card [data-testid="stExpander"] details > div,
  .st-key-mg-side-card-principale [data-testid="stExpander"] details > div {
    padding: 8px 12px 12px 12px;
  }

  /* Cartes cliquables */
  .st-key-mg-link-card {
    background: @surface@;
    border: 1px solid @bordure@;
    border-radius: 10px;
    padding: 10px 12px;
    margin-bottom: 8px;
    transition: border-color 0.15s ease;
  }
  .st-key-mg-link-card:hover {
    border-color: @storm@;
  }
  .st-key-mg-link-card a {
    text-decoration: none;
    color: @oxford@;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .st-key-mg-link-card .mg-link-title {
    font-weight: 600;
    color: @oxford@;
  }
  .st-key-mg-link-card .mg-link-subtitle {
    color: @steel@;
    font-size: 0.8rem;
  }

  /* Pastilles de statut */
  .mg-status-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 0.8rem;
    font-weight: 600;
    background: @surface@;
    border: 1px solid @bordure@;
    color: @oxford@;
  }
  .mg-status-chip .mg-chip-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    display: inline-block;
  }

  /* Carte résultat */
  .mg-result-card {
    background: @surface@;
    border: 1px solid @bordure@;
    border-left: 4px solid @storm@;
    border-radius: 10px;
    padding: 12px 14px;
    margin: 8px 0;
  }
  .mg-result-card .mg-result-title {
    font-family: var(--mg-font-serif);
    font-size: 1.1rem;
    font-weight: 600;
    color: @oxford@;
    margin: 4px 0;
  }
  .mg-result-card .mg-result-subtitle {
    color: @steel@;
    font-size: 0.9rem;
    margin: 0;
  }
  .mg-result-card .mg-result-sources {
    color: @steel@;
    font-size: 0.75rem;
    margin-top: 6px;
  }

  /* Panneau défilant gauche */
  .st-key-panneau_gauche {
    border: none;
  }

  /* Largeur de page et espacements cohérents */
  .block-container {
    padding-top: 2.2rem;
    padding-bottom: 3rem;
    max-width: 1440px;
  }
  [data-testid="stVerticalBlock"] {
    gap: 0.85rem;
  }
  hr {
    border-color: @bordure@;
  }

  /* En-tête global de la plateforme */
  .st-key-mg-app-header {
    background: @surface@;
    border: 1px solid @bordure@;
    border-left: 4px solid @storm@;
    border-radius: 10px;
    padding: 10px 16px;
    margin-bottom: 10px;
    box-shadow: 0 1px 3px rgba(2, 18, 47, 0.06);
  }
  .mg-app-title {
    font-family: var(--mg-font-serif);
    color: @oxford@;
    font-size: 1.5rem;
    font-weight: 600;
    line-height: 1.1;
    margin: 0;
  }
  .mg-app-subtitle {
    color: @steel@;
    font-size: 0.86rem;
    margin: 2px 0 0 0;
  }
  .mg-app-status-label {
    display: block;
    color: @steel@;
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin-bottom: 3px;
  }

  /* Badges de statut */
  .mg-status-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 3px 10px;
    border-radius: 999px;
    font-family: var(--mg-font-sans);
    font-size: 0.74rem;
    font-weight: 600;
    letter-spacing: 0.03em;
    white-space: nowrap;
  }
  .mg-status-badge .mg-badge-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
    display: inline-block;
  }

  /* Encadrés info / avertissement / démonstration */
  .mg-callout {
    display: flex;
    gap: 10px;
    background: @surface@;
    border: 1px solid @bordure@;
    border-left: 4px solid @steel@;
    border-radius: 10px;
    padding: 10px 14px;
    margin: 6px 0 12px 0;
  }
  .mg-callout-label {
    display: block;
    color: @steel@;
    font-size: 0.68rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin-bottom: 2px;
  }
  .mg-callout-text {
    color: @oxford@;
    font-size: 0.86rem;
    line-height: 1.5;
    margin: 0;
  }
  .mg-callout-text strong {
    color: @storm@;
  }

  /* Carte d'information */
  .mg-info-card {
    background: @surface@;
    border: 1px solid @bordure@;
    border-radius: 10px;
    padding: 14px 16px;
    margin-bottom: 10px;
    box-shadow: 0 1px 2px rgba(2, 18, 47, 0.05);
  }
  .mg-info-card-title {
    font-family: var(--mg-font-serif);
    color: @storm@;
    font-size: 1.05rem;
    font-weight: 600;
    margin: 0 0 4px 0;
  }
  .mg-info-card-text {
    color: @oxford@;
    font-size: 0.88rem;
    line-height: 1.55;
    margin: 0;
  }

  /* Sections de contenu */
  .mg-section {
    margin: 1.4rem 0 0.4rem 0;
    padding-top: 0.9rem;
    border-top: 1px solid @bordure@;
  }
  .mg-section-title {
    font-family: var(--mg-font-serif);
    color: @oxford@;
    font-size: 1.35rem;
    font-weight: 600;
    margin: 0;
  }
  .mg-section-desc {
    color: @steel@;
    font-size: 0.88rem;
    margin: 4px 0 0 0;
  }

  /* Variation d'un indicateur */
  .mg-metric-variation {
    font-size: 0.76rem;
    font-weight: 600;
    margin-left: 6px;
  }

  /* Tableaux, onglets et formulaires harmonisés */
  [data-testid="stDataFrame"] {
    border: 1px solid @bordure@;
    border-radius: 10px;
    overflow: hidden;
    background: @blanc@;
  }
  [data-testid="stDataFrame"] [role="columnheader"] {
    background: @surface@ !important;
    font-family: var(--mg-font-sans);
    font-weight: 600;
  }
  [data-testid="stForm"] {
    background: @surface@;
    border: 1px solid @bordure@;
    border-radius: 10px;
    padding: 1rem 1.1rem 0.7rem 1.1rem;
    box-shadow: 0 1px 2px rgba(2, 18, 47, 0.04);
  }
  [data-testid="stTabs"] [data-baseweb="tab-list"] {
    gap: 6px;
    border-bottom: 1px solid @bordure@;
  }
  [data-testid="stTabs"] button[aria-selected="true"] {
    color: @storm@;
    font-weight: 600;
  }

  /* Bandeau « En cas de danger » de la page Situation : numéros cliquables. */
  .mg-urgence {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 14px;
    background: @surface@;
    border: 1px solid @bordure@;
    border-left: 4px solid @ferme@;
    border-radius: 10px;
    padding: 10px 14px;
    margin: 2px 0 10px 0;
  }
  .mg-urgence-titre {
    color: @ferme@;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }
  .mg-urgence a {
    display: inline-flex;
    align-items: baseline;
    gap: 7px;
    min-height: 34px;
    padding: 3px 10px;
    border: 1px solid @bordure@;
    border-radius: 999px;
    background: @blanc@;
    color: @oxford@;
    text-decoration: none;
    font-size: 0.82rem;
  }
  .mg-urgence a:hover,
  .mg-urgence a:focus {
    border-color: @ferme@;
    color: @oxford@;
  }
  .mg-urgence a strong {
    font-family: var(--mg-font-serif);
    font-size: 1.3rem;
    color: @ferme@;
  }
  .mg-urgence-note {
    flex-basis: 100%;
    color: @steel@;
    font-size: 0.74rem;
  }

  /* Carte principale de la page Situation : au moins 70 % de l'écran. */
  .st-key-carte_situation iframe[title="streamlit_folium.st_folium"] {
    height: 74vh !important;
    min-height: 520px !important;
  }
  @media (max-width: 700px) {
    .st-key-carte_situation iframe[title="streamlit_folium.st_folium"] {
      height: 64vh !important;
      min-height: 420px !important;
    }
    .mg-urgence-titre {
      flex-basis: 100%;
    }
  }

  /* Mobile : pas de défilement horizontal, colonnes qui se replient, cibles tactiles. */
  @media (max-width: 480px) {
    html, body, .stApp {
      overflow-x: hidden !important;
    }
    .block-container {
      padding-left: 0.6rem !important;
      padding-right: 0.6rem !important;
      overflow-x: hidden !important;
    }
    img, iframe, [data-testid="stDataFrame"] {
      max-width: 100% !important;
    }
    [data-testid="stHorizontalBlock"] {
      flex-wrap: wrap !important;
      gap: 0.5rem !important;
    }
    .stButton > button,
    .stDownloadButton > button {
      min-height: 44px !important;
    }
    .mg-metric {
      min-height: 88px;
    }
  }
</style>
"""


def apply_style() -> None:
    """Injecte la feuille de style globale et le logo de la plateforme.

    Appelée une seule fois dans ``app.py``, avant ``navigation.run()`` : le
    contenu écrit dans le fichier d'entrée est conservé entre les pages par
    ``st.navigation``.
    """
    css = _CSS_TEMPLATE
    for name, value in PALETTE.items():
        css = css.replace(f"@{name}@", value)
    st.markdown(css, unsafe_allow_html=True)


def logo(path: str | Path | None = None) -> None:
    """Affiche le logo en haut de la barre latérale, s'il est présent.

    Sans fichier ``assets/logo.png``, la fonction ne fait rien et ne lève pas
    d'erreur : la plateforme reste utilisable.
    """
    logo_path = Path(path) if path is not None else LOGO_PATH
    if not logo_path.exists():
        return
    # Le logo fourni est vertical : on l'affiche à taille lisible dans la barre
    # latérale plutôt qu'en icône d'en-tête (qui l'écraserait en 32 px).
    st.sidebar.image(str(logo_path), width=160)


def demo_banner() -> None:
    """Affiche le bandeau jaune si le graphe de démonstration est utilisé.

    Appelé une seule fois dans ``app.py``, avant ``navigation.run()`` : le
    contenu écrit dans le fichier d'entrée est conservé entre les pages par
    ``st.navigation``.
    """
    from ..roads.graph import demo_warning_message, load_graph

    message = demo_warning_message(load_graph(warn=False))
    if not message:
        return
    callout(
        f"{message} Temps de trajet estimés à partir de vitesses par type de route.",
        "demonstration",
        titre="Données de démonstration",
    )


import html as _html


def hero(title: str, subtitle: str) -> None:
    """Affiche l'en-tête de page (titre + accroche)."""
    st.markdown(
        f'<div class="mg-hero"><h1>{_html.escape(str(title))}</h1>'
        f'<p>{_html.escape(str(subtitle))}</p></div>',
        unsafe_allow_html=True,
    )


def metric_card(
    label: str,
    value: str | int | float,
    help_text: str | None = None,
    niveau: str | None = None,
    badge: str | None = None,
    variation: str | None = None,
    variation_niveau: str | None = None,
) -> None:
    """Affiche un indicateur chiffré dans une carte (à placer dans une colonne).

    ``niveau`` colore le filet supérieur : None, "faible", "moyen", "eleve",
    "critique". ``badge`` ajoute une pastille (par exemple « DÉMO ») devant
    le libellé. ``variation`` ajoute un écart court après la valeur (par
    exemple « +3 min »), coloré selon ``variation_niveau`` (à défaut
    ``niveau``).
    """
    couleur_filet = PALETTE["storm"]
    if niveau is not None:
        couleur_filet = NIVEAU_COLORS.get(str(niveau).lower(), couleur_filet)
    aide = f'<div class="mg-metric-help">{_html.escape(str(help_text))}</div>' if help_text else ""
    pastille = (
        f' <span class="mg-badge">{_html.escape(str(badge))}</span>' if badge else ""
    )
    ecart = ""
    if variation:
        couleur_ecart = NIVEAU_COLORS.get(
            str(variation_niveau or niveau or "moyen").lower(), PALETTE["steel"]
        )
        ecart = (
            f'<span class="mg-metric-variation" style="color:{couleur_ecart};">'
            f"{_html.escape(str(variation))}</span>"
        )
    st.markdown(
        f'<div class="mg-metric" style="border-top-color:{couleur_filet};">'
        f'<div class="mg-metric-label">{_html.escape(str(label))}{pastille}</div>'
        f'<div class="mg-metric-value">{value}{ecart}</div>'
        f"{aide}"
        f"</div>",
        unsafe_allow_html=True,
    )


def metric_row(
    items: list[
        tuple[str, object, str | None]
        | tuple[str, object, str | None, str | None]
    ],
) -> None:
    """Affiche une ligne d'indicateurs dans des colonnes via ``metric_card``.

    Chaque élément vaut ``(libellé, valeur, aide)``, éventuellement suivi d'un
    badge : ``(libellé, valeur, aide, "DÉMO")``.
    """
    if not items:
        return
    colonnes = st.columns(len(items), gap="small")
    for colonne, item in zip(colonnes, items):
        label, valeur, aide, *reste = item
        with colonne:
            metric_card(label, valeur, aide, badge=reste[0] if reste else None)


def panel(titre: str) -> object:
    """Conteneur bordé et arrondi pour regrouper des contrôles.

    Renvoie un conteneur Streamlit utilisable comme gestionnaire de contexte :

        with panel("Couches"):
            st.multiselect(...)
    """
    st.markdown(
        f'<div class="mg-panel-title">{_html.escape(str(titre))}</div>',
        unsafe_allow_html=True,
    )
    return st.container(border=True)


def map_page_layout() -> None:
    """Injecte le CSS propre aux pages carte (marges réduites, carte haute).

    À appeler une fois en haut de ``FloodMap`` et ``RoadWatch``.
    """
    css = """
    <style>
      .block-container {
        padding-top: 4rem !important;
        padding-left: 1rem !important;
        padding-right: 1rem !important;
        max-width: 100% !important;
      }
      iframe[title="streamlit_folium.st_folium"] {
        height: calc(100vh - 150px) !important;
        min-height: 560px !important;
      }
    </style>
    """
    st.markdown(css, unsafe_allow_html=True)


def page_header(
    titre: str,
    sous_titre: str,
    compact: bool = False,
    statut: tuple[str, str] | None = None,
    aide: str | None = None,
) -> None:
    """En-tête de page standard (appelle ``hero``).

    En mode compact (pages carte), une seule ligne fine est affichée.
    ``statut`` ajoute un badge d'état à droite du bandeau compact :
    ``(libellé, niveau)``, par exemple ``system_status(graph)``.
    """
    if compact:
        badge = ""
        if statut is not None:
            libelle, niveau = statut
            fond, couleur = _BADGE_COLORS.get(
                str(niveau).lower(), _BADGE_COLORS["info"]
            )
            infobulle = f' title="{_html.escape(str(aide))}"' if aide else ""
            badge = (
                '<span class="mg-compact-status">'
                f'<span class="mg-status-badge" style="background:{fond};color:{couleur};"{infobulle}>'
                f'<span class="mg-badge-dot"></span>{_html.escape(str(libelle))}'
                "</span></span>"
            )
        st.markdown(
            f'<div class="mg-compact-header">'
            f'<p class="mg-compact-title">{_html.escape(str(titre))}</p>'
            f'<p class="mg-compact-subtitle">{_html.escape(str(sous_titre))}</p>'
            f"{badge}"
            f'</div>',
            unsafe_allow_html=True,
        )
        return
    hero(titre, sous_titre)


def status_badge(texte: str, niveau: str = "info", aide: str | None = None) -> None:
    """Affiche un badge de statut coloré (faible, moyen, eleve, critique,
    demonstration, ok, info).

    ``aide`` est ajouté en infobulle native (``title``).
    """
    fond, couleur = _BADGE_COLORS.get(str(niveau).lower(), _BADGE_COLORS["info"])
    infobulle = f' title="{_html.escape(str(aide))}"' if aide else ""
    st.markdown(
        f'<span class="mg-status-badge" style="background:{fond};color:{couleur};"{infobulle}>'
        f'<span class="mg-badge-dot"></span>{_html.escape(str(texte))}'
        f"</span>",
        unsafe_allow_html=True,
    )


def callout(texte: str, type: str = "info", titre: str | None = None) -> None:
    """Encadré discret : information, avertissement, démonstration ou succès.

    Remplace les bandeaux HTML ad hoc pour uniformiser les messages.
    """
    accent, libelle = _CALLOUT_STYLES.get(
        str(type).lower(), _CALLOUT_STYLES["info"]
    )
    st.markdown(
        f'<div class="mg-callout" style="border-left-color:{accent};">'
        f'<div>'
        f'<span class="mg-callout-label" style="color:{accent};">'
        f"{_html.escape(str(titre or libelle))}</span>"
        f'<p class="mg-callout-text">{_html.escape(str(texte))}</p>'
        f"</div></div>",
        unsafe_allow_html=True,
    )


def info_card(titre: str, texte: str) -> None:
    """Panneau d'information à bordure discrète et ombre légère."""
    st.markdown(
        f'<div class="mg-info-card">'
        f'<p class="mg-info-card-title">{_html.escape(str(titre))}</p>'
        f'<p class="mg-info-card-text">{_html.escape(str(texte))}</p>'
        f"</div>",
        unsafe_allow_html=True,
    )


def section(titre: str, description: str | None = None) -> None:
    """Titre de section avec description facultative et espacement cohérent."""
    texte = (
        f'<p class="mg-section-desc">{_html.escape(str(description))}</p>'
        if description
        else ""
    )
    st.markdown(
        f'<div class="mg-section">'
        f'<p class="mg-section-title">{_html.escape(str(titre))}</p>'
        f"{texte}</div>",
        unsafe_allow_html=True,
    )


def system_status(graph: object) -> tuple[str, str]:
    """État du système lu sur le graphe chargé : (libellé, niveau de badge)."""
    from ..roads.graph import is_demo

    if is_demo(graph):
        return "Démonstration", "demonstration"
    return "Graphe OSM réel", "ok"


def app_header(signalement_page: object | None = None) -> None:
    """En-tête global : logo, nom, description, état du système et accès au
    signalement.

    Appelé une seule fois dans ``app.py``, juste après ``st.navigation`` (qui
    enregistre les pages) : le contenu du fichier d'entrée est conservé entre
    les pages. ``signalement_page`` est l'objet ``st.Page`` correspondant.
    """
    from ..roads.graph import load_graph

    graph = load_graph(warn=False)
    libelle, niveau = system_status(graph)
    with st.container(key="mg-app-header"):
        col_logo, col_texte, col_etat, col_action = st.columns(
            [0.5, 4.2, 1.5, 1.6], vertical_alignment="center"
        )
        with col_logo:
            if LOGO_PATH.exists():
                st.image(str(LOGO_PATH), width=46)
        with col_texte:
            st.markdown(
                '<p class="mg-app-title">MeteoGuard TTA</p>'
                '<p class="mg-app-subtitle">Intelligence territoriale — Tanger Med → Tétouan</p>',
                unsafe_allow_html=True,
            )
        with col_etat:
            st.markdown(
                '<span class="mg-app-status-label">État du système</span>',
                unsafe_allow_html=True,
            )
            status_badge(
                libelle,
                niveau,
                aide=(
                    f"{graph.number_of_nodes()} nœuds · "
                    f"{graph.number_of_edges()} arêtes"
                ),
            )
        with col_action:
            if signalement_page is not None:
                st.page_link(
                    signalement_page,
                    label="Signaler un incident",
                    icon=":material/add_location_alt:",
                )
            else:
                st.markdown(
                    '<span class="mg-app-subtitle">Signalement disponible dans '
                    "la navigation.</span>",
                    unsafe_allow_html=True,
                )


def side_card(
    titre: str,
    icone: str | None = None,
    badge: str | None = None,
    expanded: bool = True,
    key: str = "mg-side-card",
    variante: str = "claire",
) -> object:
    """Carte repliable (expander) pour le panneau latéral.

    Renvoie l'expander, utilisable comme gestionnaire de contexte.
    ``variante`` vaut ``"principale"`` (en-tête Storm, texte Moonlight) ou
    ``"claire"`` (en-tête Storm pâle, texte Storm).
    """
    libelle = titre
    if icone:
        libelle = f"{icone} {libelle}"
    if badge:
        libelle = f"{libelle} · {badge}"
    principale = variante == "principale"
    # CSS ciblé sur la clé du conteneur (fragile mais scopé).
    fond_entete = PALETTE["storm"] if principale else PALETTE["surface"]
    couleur_entete = PALETTE["moonlight"] if principale else PALETTE["storm"]
    border_left = f"border-left: 4px solid {PALETTE['storm']};" if principale else ""
    st.markdown(
        "<style>"
        f".st-key-{key} {{ background:{PALETTE['surface']}; border:1px solid {PALETTE['bordure']}; "
        f"border-radius:8px; margin-bottom:10px; overflow:hidden; {border_left} }}"
        f".st-key-{key} [data-testid='stExpander'] summary {{ "
        f"font-family:var(--mg-font-serif); color:{couleur_entete}; font-weight:600; "
        f"padding:10px 12px; background:{fond_entete}; }}"
        f".st-key-{key} [data-testid='stExpander'] details > div {{ padding:8px 12px 12px 12px; }}"
        "</style>",
        unsafe_allow_html=True,
    )
    conteneur = st.container(key=key)
    with conteneur:
        return st.expander(libelle, expanded=expanded)


def link_card(
    titre: str,
    sous_titre: str,
    page: str,
    icone: str,
    key: str = "mg-link-card",
) -> None:
    """Carte cliquable (page_link) dans un conteneur à clé."""
    st.markdown(
        f"<style>"
        f".st-key-{key} {{ background:{PALETTE['surface']}; border:1px solid {PALETTE['bordure']}; "
        f"border-radius:8px; padding:10px 12px; margin-bottom:8px; }}"
        f".st-key-{key}:hover {{ border-color:{PALETTE['storm']}; }}"
        f"</style>",
        unsafe_allow_html=True,
    )
    conteneur = st.container(key=key)
    with conteneur:
        try:
            st.page_link(
                page,
                # «  \n » (deux espaces avant le retour) force un vrai saut de
                # ligne Markdown : titre, sous-titre et chevron sur trois lignes.
                label=f"{titre}  \n{sous_titre}  \n›",
                icon=f":material/{icone}:",
            )
        except Exception:  # noqa: BLE001 — page_link hors navigation (tests)
            st.markdown(f"**{titre}**  \\_ {sous_titre}")


def status_chip(niveau: str, texte: str) -> None:
    """Pastille de statut (point coloré + libellé)."""
    couleurs = {
        "ok": PALETTE["detour"],
        "attention": PALETTE["allonge"],
        "critique": PALETTE["isole"],
        "info": PALETTE["steel"],
    }
    couleur = couleurs.get(str(niveau).lower(), PALETTE["steel"])
    st.markdown(
        f'<span class="mg-status-chip">'
        f'<span class="mg-chip-dot" style="background:{couleur};"></span>'
        f'{_html.escape(str(texte))}'
        f'</span>',
        unsafe_allow_html=True,
    )


def result_card(
    niveau: str,
    titre: str,
    sous_texte: str,
    sources: str,
    gras: bool = False,
) -> None:
    """Carte « résultat du scénario » avec pastille, titre, texte et sources.

    ``gras`` met le texte secondaire en gras (phrase de synthèse mise en avant).
    """
    couleurs = {
        "ok": PALETTE["detour"],
        "attention": PALETTE["allonge"],
        "critique": PALETTE["isole"],
        "info": PALETTE["steel"],
    }
    couleur = couleurs.get(str(niveau).lower(), PALETTE["steel"])
    libelles = {
        "ok": "OK",
        "attention": "Attention",
        "critique": "Critique",
        "info": "Info",
    }
    libelle = libelles.get(str(niveau).lower(), "Info")
    texte = _html.escape(str(sous_texte))
    if gras:
        texte = f"<strong>{texte}</strong>"
    st.markdown(
        f'<div class="mg-result-card">'
        f'<span class="mg-status-chip">'
        f'<span class="mg-chip-dot" style="background:{couleur};"></span>'
        f'{_html.escape(libelle)}'
        f'</span>'
        f'<div class="mg-result-title">{_html.escape(str(titre))}</div>'
        f'<p class="mg-result-subtitle">{texte}</p>'
        f'<div class="mg-result-sources">{_html.escape(str(sources))}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def scenario_table_style(table: object) -> object:
    """Tableau avant/après prêt à afficher, avec statuts et écarts colorés.

    Les couleurs viennent de la palette ; les valeurs restent celles de
    ``display_table`` (« Inaccessible », « — »), sans ``NaN`` visible.
    """
    from ..roads.simulator import (
        STATUS_ISOLATED,
        STATUS_LONGER,
        display_table,
    )

    affichage = display_table(table)  # type: ignore[arg-type]

    def _statut(valeur: object) -> str:
        if valeur == STATUS_ISOLATED:
            return (
                f"background-color:{rgba(PALETTE['isole'], 0.10)};"
                f"color:{PALETTE['isole']};font-weight:600;"
            )
        if valeur == STATUS_LONGER:
            return (
                f"background-color:{rgba(PALETTE['allonge'], 0.12)};"
                f"color:{PALETTE['allonge']};font-weight:600;"
            )
        return ""

    def _ecart(valeur: object) -> str:
        if str(valeur).startswith("+"):
            return f"color:{PALETTE['allonge']};font-weight:600;"
        return ""

    return affichage.style.map(_statut, subset=["statut"]).map(
        _ecart, subset=["delta_t"]
    )


def scroll_panel(hauteur: int = 760, key: str = "panneau_gauche") -> object:
    """Conteneur défilant pour le panneau gauche des pages carte."""
    return st.container(height=hauteur, border=False, key=key)


def show_map(
    carte: object,
    hauteur: int | str = 540,
    key: str | None = None,
    returned_objects: list[str] | None = None,
) -> dict | None:
    """Enveloppe de ``st_folium`` pour afficher une carte Folium."""
    from streamlit_folium import st_folium

    kwargs: dict[str, object] = {"height": hauteur}
    if key is not None:
        kwargs["key"] = key
    if returned_objects is not None:
        kwargs["returned_objects"] = returned_objects
    return st_folium(carte, **kwargs)


def info_box(texte: str, type: str = "info") -> None:
    """Affiche une boîte d'information (info, warning, error, success)."""
    afficheurs = {
        "info": st.info,
        "warning": st.warning,
        "error": st.error,
        "success": st.success,
    }
    afficheur = afficheurs.get(type, st.info)
    afficheur(texte)


def legend_html(entries: list[tuple[str, str]], titre: str = "Légende") -> str:
    """Construit le HTML d'une légende à partir de paires (libellé, couleur)."""
    items = "".join(
        f'<div><span class="dot" style="background:{color}"></span>{_html.escape(str(label))}</div>'
        for label, color in entries
    )
    return (
        f'<div class="mg-legend"><strong>{_html.escape(str(titre))}</strong>{items}</div>'
    )

# Réexport du composant badge (couleurs issues de la palette).
from .badge import badge, badge_html  # noqa: E402
