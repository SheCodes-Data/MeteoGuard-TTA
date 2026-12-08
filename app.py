"""MeteoGuard TTA — point d'entrée et navigation multipage.

L'application déclare les sept pages avec ``st.navigation``, regroupées par
usage. Le style, l'en-tête global et le bandeau de démonstration sont appliqués
une seule fois ici, avant ``navigation.run()`` : le contenu écrit dans ce
fichier est conservé entre les pages par ``st.navigation``.
"""

from __future__ import annotations

import os

import streamlit as st

from src.ui.accueil import afficher_accueil, afficher_transition_entree
from src.ui.style import app_header, apply_style, demo_banner

st.set_page_config(page_title="MeteoGuard TTA", page_icon="🌊", layout="wide")

# Mot de passe administrateur par défaut (démonstration).
os.environ.setdefault("METEOGUARD_ADMIN_PASSWORD", "ADMINADMIN123")

if afficher_accueil():
    st.stop()

afficher_transition_entree()

page_overview = st.Page(
    "pages/Overview.py",
    title="Vue d'ensemble",
    icon=":material/home:",
    default=True,
)
page_floodmap = st.Page("pages/FloodMap.py", title="FloodMap", icon=":material/map:")
page_zone = st.Page(
    "pages/Zone.py", title="Fiche de zone", icon=":material/location_city:"
)
page_roadwatch = st.Page(
    "pages/RoadWatch.py", title="RoadWatch", icon=":material/route:"
)
page_insights = st.Page(
    "pages/ModelInsights.py", title="Model Insights", icon=":material/insights:"
)
page_susceptibilite = st.Page(
    "pages/Susceptibilite_ML.py",
    title="Susceptibilité ML",
    icon=":material/landscape:",
)
page_signalement = st.Page(
    "pages/Signalement.py", title="Signalement", icon=":material/edit_location:"
)
page_administration = st.Page(
    "pages/Administration.py",
    title="Administration",
    icon=":material/admin_panel_settings:",
)
page_method = st.Page(
    "pages/DataMethod.py", title="Données et méthode", icon=":material/menu_book:"
)
page_comprendre = st.Page(
    "pages/Comprendre.py", title="Comprendre et se préparer", icon=":material/school:"
)

# ``st.navigation`` enregistre les pages : l'en-tête peut ensuite pointer vers
# Signalement avec ``st.page_link``.
navigation = st.navigation(
    {
        "Vue d'ensemble": [page_overview],
        "Cartographie": [page_floodmap, page_roadwatch, page_zone],
        "Analyse": [page_insights, page_susceptibilite, page_method],
        "Participation": [page_signalement, page_administration],
        "Préparation": [page_comprendre],
    },
    position="top",
)

apply_style()
app_header(page_signalement)
demo_banner()

# Badge discret si des données de démonstration sont utilisées.
try:
    from src.gis import source_donnees as _source_donnees

    _sources = _source_donnees()
except Exception:  # noqa: BLE001
    _sources = {"susceptibilite": "demonstration", "ml": "demonstration"}
if _sources.get("susceptibilite") != "reelle" or _sources.get("ml") != "reel":
    _quelles = []
    if _sources.get("susceptibilite") != "reelle":
        _quelles.append("susceptibilité")
    if _sources.get("ml") != "reel":
        _quelles.append("ML")
    st.markdown(
        f'<span class="mg-badge" title="Sources en démonstration : '
        f'{", ".join(_quelles)}">Données de démonstration</span>',
        unsafe_allow_html=True,
    )

navigation.run()
