"""Modèle Plotly « meteoguard » partagé par tous les graphiques.

Le module enregistre le modèle dans ``plotly.io.templates`` à l'import. Les
couleurs de séries proviennent de :mod:`src.ui.colors`.
"""

from __future__ import annotations

from typing import Final

import plotly.graph_objects as go
import plotly.io as pio

from .colors import PALETTE, RISK_COLORS

TEMPLATE_NAME: Final[str] = "meteoguard"

SERIES_COLORS: Final[list[str]] = [
    PALETTE["storm"],
    PALETTE["steel"],
    PALETTE["frost"],
    PALETTE["allonge"],
    PALETTE["detour"],
    PALETTE["isole"],
]

METEOGUARD_TEMPLATE: go.layout.Template = go.layout.Template(
    layout=go.Layout(
        font=dict(
            family="Inter, system-ui, sans-serif",
            color=PALETTE["oxford"],
            size=13,
        ),
        title=dict(
            font=dict(
                family="Inter, system-ui, sans-serif",
                color=PALETTE["oxford"],
                size=19,
            ),
            x=0,
            xanchor="left",
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        colorway=SERIES_COLORS,
        hoverlabel=dict(
            bgcolor=PALETTE["surface"],
            bordercolor=PALETTE["bordure"],
            font=dict(
                family="Inter, system-ui, sans-serif",
                color=PALETTE["oxford"],
                size=12,
            ),
        ),
        xaxis=dict(
            gridcolor=PALETTE["bordure"],
            zerolinecolor=PALETTE["bordure"],
            showgrid=True,
            gridwidth=1,
            tickfont=dict(size=11, color=PALETTE["steel"]),
            title=dict(font=dict(size=12, color=PALETTE["steel"])),
        ),
        yaxis=dict(
            gridcolor=PALETTE["bordure"],
            zerolinecolor=PALETTE["bordure"],
            showgrid=True,
            gridwidth=1,
            tickfont=dict(size=11, color=PALETTE["steel"]),
            title=dict(font=dict(size=12, color=PALETTE["steel"])),
        ),
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.15,
            xanchor="center",
            x=0.5,
            font=dict(size=11, color=PALETTE["steel"]),
            bgcolor="rgba(0,0,0,0)",
        ),
        margin=dict(l=40, r=20, t=30, b=50),
    )
)


def register_theme() -> None:
    """Enregistre le modèle ``meteoguard`` et en fait le modèle par défaut.

    Tous les graphiques Plotly (y compris ceux de ``src/ml``) reprennent ainsi
    la palette, la typographie et les infobulles de la plateforme, même sans
    ``template=TEMPLATE_NAME`` explicite.
    """
    pio.templates[TEMPLATE_NAME] = METEOGUARD_TEMPLATE
    pio.templates.default = TEMPLATE_NAME


register_theme()