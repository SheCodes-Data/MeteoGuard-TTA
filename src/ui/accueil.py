"""Page d'accueil animée de MeteoGuard TTA.

L'animation « orage → éclaircie » est réalisée uniquement en CSS/SVG local.
"""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from .colors import PALETTE
from .style import LOGO_PATH

_ACCUEIL_CSS = r"""
<style>
/* Scène plein écran : le fond de l'application passe au bleu nuit. */
[data-testid="stApp"], .stApp { background: linear-gradient(160deg, #02122F 0%, #23354D 60%, #495B7D 100%) !important; }
[data-testid="stHeader"] { background: transparent !important; }
.mg-accueil-root {
  position: relative;
  min-height: 62vh;
  overflow: hidden;
  border-radius: 16px;
  padding: 90px 20px 30px;
  color: #F0ECDD;
}
.mg-accueil-cloud { position: absolute; top: 0; left: 0; width: 100%; height: 38%; pointer-events: none; }
.mg-accueil-logo-img { width: 88px; max-width: 30vw; height: auto; border-radius: 12px; }
.st-key-mg-accueil-bouton { display: flex; justify-content: center; margin-top: 8px; }
.st-key-mg-accueil-bouton button { min-width: min(320px, 90vw); }
.mg-accueil-root::before {
  content: "";
  position: absolute;
  inset: 0;
  background:
    radial-gradient(circle at 15% 25%, rgba(139,163,197,0.22), transparent 42%),
    radial-gradient(circle at 85% 75%, rgba(46,196,182,0.16), transparent 38%);
  animation: mg-clouds 16s ease-in-out infinite;
  pointer-events: none;
}
@keyframes mg-clouds {
  0% { transform: translateX(-4%); }
  50% { transform: translateX(4%); }
  100% { transform: translateX(-4%); }
}
.mg-accueil-rain {
  position: fixed;
  inset: 0;
  pointer-events: none;
  background-image: repeating-linear-gradient(
    110deg,
    rgba(139,163,197,0.18) 0px,
    rgba(139,163,197,0.18) 1px,
    transparent 1px,
    transparent 14px
  );
  background-size: 14px 120px;
  animation: mg-rain 0.9s linear infinite;
  opacity: 0.55;
}
@keyframes mg-rain {
  0% { background-position: 0 0; }
  100% { background-position: -14px 120px; }
}
.mg-accueil-lightning {
  position: fixed;
  inset: 0;
  pointer-events: none;
  background: radial-gradient(circle at 70% 20%, rgba(240,236,221,0.18), transparent 35%);
  animation: mg-lightning 8s ease-in-out infinite;
  opacity: 0;
}
@keyframes mg-lightning {
  0%, 92%, 100% { opacity: 0; }
  93% { opacity: 0.35; }
  94% { opacity: 0.1; }
  95% { opacity: 0.28; }
  96% { opacity: 0; }
}
.mg-accueil-content {
  position: relative;
  z-index: 2;
  max-width: 760px;
  margin: 0 auto;
  text-align: center;
}
.mg-accueil-logo { margin-bottom: 16px; }
.mg-accueil-title {
  font-size: 2.6rem;
  font-weight: 700;
  margin: 0 0 10px 0;
  color: #F0ECDD;
}
.mg-accueil-slogan {
  font-size: 1.1rem;
  color: #8BA3C5;
  margin: 0 0 24px 0;
}
.mg-accueil-stats {
  display: flex;
  gap: 14px;
  justify-content: center;
  flex-wrap: wrap;
  margin-bottom: 26px;
}
.mg-accueil-stat {
  background: rgba(255,255,255,0.10);
  border: 1px solid rgba(255,255,255,0.18);
  border-radius: 12px;
  padding: 12px 16px;
  min-width: 150px;
}
.mg-accueil-stat-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #F0ECDD;
}
.mg-accueil-stat-label {
  font-size: 0.78rem;
  color: #8BA3C5;
  text-transform: uppercase;
  letter-spacing: 0.06em;
}
.mg-accueil-button { display: flex; justify-content: center; }
@media (max-width: 480px) {
  .mg-accueil-root { padding: 70px 8px 16px; min-height: 60vh; }
  .mg-accueil-stat { min-width: 120px; flex: 1 1 120px; }
  .mg-accueil-title { font-size: 2rem; }
  .mg-accueil-stats { gap: 10px; }
}
@media (prefers-reduced-motion: reduce) {
  .mg-accueil-root::before,
  .mg-accueil-rain,
  .mg-accueil-lightning {
    animation: none !important;
  }
}
</style>
"""


def _statistiques_reelles() -> list[tuple[str, str]]:
    stats: list[tuple[str, str]] = []

    zones = "n.c."
    try:
        from src.gis import METHODS, get_susceptibility_layer

        methode = METHODS[0] if METHODS else "SIG multicritère"
        zones_list = get_susceptibility_layer(methode)
        zones = str(
            sum(
                1
                for zone in zones_list
                if str(getattr(zone, "niveau", "")).casefold()
                in ("élevé", "très élevé")
            )
        )
    except Exception:  # noqa: BLE001
        pass
    stats.append(("Zones à risque élevé", zones))

    villages = "n.c."
    try:
        from src.roads.graph import load_villages

        villages = str(len(load_villages()))
    except Exception:  # noqa: BLE001
        pass
    stats.append(("Villages surveillés", villages))

    troncons = "n.c."
    try:
        from src.routing import build_graph

        troncons = str(build_graph(warn=False).number_of_edges())
    except Exception:  # noqa: BLE001
        pass
    stats.append(("Tronçons routiers analysés", troncons))

    return stats


def _logo_data_uri() -> str:
    """Logo local encodé en data URI (aucune ressource externe)."""
    import base64

    try:
        if LOGO_PATH.exists():
            octets = LOGO_PATH.read_bytes()
            return "data:image/png;base64," + base64.b64encode(octets).decode("ascii")
    except OSError:
        pass
    return ""


_NUAGE_SVG = (
    '<svg class="mg-accueil-cloud" viewBox="0 0 800 200" aria-hidden="true" '
    'xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMidYMin slice">'
    '<g fill="#02122F" opacity="0.85">'
    '<ellipse cx="140" cy="70" rx="150" ry="60"/><ellipse cx="320" cy="50" rx="170" ry="62"/>'
    '<ellipse cx="520" cy="62" rx="180" ry="66"/><ellipse cx="700" cy="76" rx="140" ry="58"/>'
    '<rect x="0" y="0" width="800" height="70"/></g>'
    '<g fill="#23354D" opacity="0.7"><ellipse cx="230" cy="96" rx="140" ry="44"/>'
    '<ellipse cx="610" cy="100" rx="150" ry="46"/></g></svg>'
)


def afficher_accueil() -> bool:
    """Affiche l'accueil animé ; renvoie True tant que l'utilisateur n'est pas entré.

    Ignoré (renvoie False) si ``mg_entre`` est vrai en session ou si
    ``METEOGUARD_SKIP_ACCUEIL=1`` est défini.
    """
    if st.session_state.get("mg_entre", False):
        return False
    if os.environ.get("METEOGUARD_SKIP_ACCUEIL") == "1":
        return False

    st.markdown(_ACCUEIL_CSS, unsafe_allow_html=True)

    logo_uri = _logo_data_uri()
    logo = (
        f'<img class="mg-accueil-logo-img" src="{logo_uri}" alt="Logo MeteoGuard TTA"/>'
        if logo_uri
        else ""
    )
    blocs = "".join(
        f'<div class="mg-accueil-stat"><div class="mg-accueil-stat-value">{valeur}</div>'
        f'<div class="mg-accueil-stat-label">{libelle}</div></div>'
        for libelle, valeur in _statistiques_reelles()
    )
    st.markdown(
        '<div class="mg-accueil-root">'
        f"{_NUAGE_SVG}"
        '<div class="mg-accueil-rain"></div><div class="mg-accueil-lightning"></div>'
        '<div class="mg-accueil-content">'
        f'<div class="mg-accueil-logo">{logo}</div>'
        '<h1 class="mg-accueil-title">MeteoGuard TTA</h1>'
        '<p class="mg-accueil-slogan">Surveiller les inondations et l’accessibilité '
        "routière, de Tanger Med à Tétouan.</p>"
        f'<div class="mg-accueil-stats">{blocs}</div>'
        "</div></div>",
        unsafe_allow_html=True,
    )

    # Le bouton reste un vrai widget Streamlit, centré sous le bloc.
    with st.container(key="mg-accueil-bouton"):
        if st.button("Explorer MeteoGuard", key="btn_explorer_meteoguard", type="primary"):
            st.session_state["mg_entre"] = True
            st.session_state["mg_transition"] = True
            st.rerun()
    return True


def afficher_transition_entree() -> None:
    """Transition douce unique après l'entrée dans l'application."""
    if not st.session_state.get("mg_transition", False):
        return
    st.markdown(
        """
        <style>
        .mg-transition-entree {
          position: fixed;
          inset: 0;
          z-index: 9999;
          pointer-events: none;
          background: linear-gradient(135deg, #02122F, #23354D);
          animation: mg-fade-out 1s ease-out forwards;
        }
        @keyframes mg-fade-out {
          from { opacity: 1; }
          to { opacity: 0; }
        }
        @media (prefers-reduced-motion: reduce) {
          .mg-transition-entree { animation: none; opacity: 0; }
        }
        </style>
        <div class="mg-transition-entree"></div>
        """,
        unsafe_allow_html=True,
    )
    st.session_state["mg_transition"] = False
