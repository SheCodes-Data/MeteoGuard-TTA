"""Petit composant ``badge(statut)`` pour les statuts de données.

Les couleurs proviennent de ``src/ui/colors.py`` (palette unique) ; aucune
couleur n'est écrite en dur ici. Le composant rend un badge en ligne.
"""

from __future__ import annotations

import html

import streamlit as st

from .colors import PALETTE

#: Couleurs (fond, texte) par statut, toutes issues de la palette.
_COULEURS_BADGE: dict[str, tuple[str, str]] = {
    "Démonstration": (PALETTE["steel"], PALETTE["moonlight"]),
    "Provisoire": (PALETTE["allonge"], PALETTE["moonlight"]),
    "Validé": (PALETTE["detour"], PALETTE["moonlight"]),
    "Données": (PALETTE["frost"], PALETTE["oxford"]),
    "Non vérifié": (PALETTE["frost"], PALETTE["oxford"]),
}


def badge_html(statut: str) -> str:
    """Renvoie le HTML du badge, pour insertion en ligne."""
    fond, couleur = _COULEURS_BADGE.get(
        str(statut), (PALETTE["surface"], PALETTE["oxford"])
    )
    return (
        f'<span class="mg-status-badge" style="background:{fond};color:{couleur};" '
        f'title="{html.escape(str(statut))}">'
        f'<span class="mg-badge-dot"></span>{html.escape(str(statut))}</span>'
    )


def badge(statut: str) -> None:
    """Affiche un badge de statut (Démonstration, Provisoire, Validé, Non vérifié)."""
    st.markdown(badge_html(statut), unsafe_allow_html=True)