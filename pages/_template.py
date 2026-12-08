"""Gabarit standard d'une page MeteoGuard TTA.

Ce fichier n'est pas déclaré dans ``app.py`` : il sert de modèle pour les
nouvelles pages. Copiez-le et remplacez la zone de contenu.
"""

from __future__ import annotations

import streamlit as st

from src.ui.style import page_header, panel

page_header("Titre de la page", "Sous-titre descriptif.")

# --- Zone de contenu -------------------------------------------------------
with panel("Zone de contenu"):
    st.markdown("Contenu de la page.")

# --- Bas de page -----------------------------------------------------------
st.caption("Les temps de trajet sont estimés à partir de vitesses par type de route.")