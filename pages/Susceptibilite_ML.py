"""Page « Susceptibilité ML » — résultats du modèle Random Forest V2."""

from __future__ import annotations

import io
from pathlib import Path

import folium
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from PIL import Image

from src.ui.raster_layer import (
    class_stats,
    classify,
    load_initial_classes,
    load_scores,
    reproject_to_web_mercator,
    render_class_rgba,
    render_score_rgba,
    score_histogram,
)
from src.ui.colors import PALETTE
from src.ui.map import base_tile_layers, BASE_TILE_NAMES
from src.ui.style import PROJECT_ROOT, apply_style, page_header, status_badge

apply_style()

st.set_page_config(page_title="MeteoGuard TTA", layout="wide")

# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------


@st.cache_data(show_spinner=False)
def _scores() -> tuple[np.ndarray, dict]:
    return load_scores()


@st.cache_data(show_spinner=False)
def _classes() -> np.ndarray:
    return load_initial_classes()


@st.cache_data(show_spinner=False)
def _score_image() -> np.ndarray:
    scores, _ = _scores()
    return render_score_rgba(scores)


@st.cache_data(show_spinner=False)
def _class_image(seuil: float) -> np.ndarray:
    scores, _ = _scores()
    classes = classify(scores, seuil)
    return render_class_rgba(classes)


@st.cache_data(show_spinner=False)
def _shap_table() -> pd.DataFrame:
    chemin = PROJECT_ROOT / "data" / "ml" / "interpretabilite" / "importance_shap_variables.csv"
    df = pd.read_csv(chemin, encoding="utf-8-sig")
    total = float(df["importance_shap_moyenne_absolue"].sum())
    df = df.copy()
    df["pourcentage"] = 100.0 * df["importance_shap_moyenne_absolue"] / total
    return df


# ---------------------------------------------------------------------------
# En-tête
# ---------------------------------------------------------------------------

page_header(
    "Susceptibilité ML — Random Forest V2",
    "Cartographie de la susceptibilité spatiale aux inondations, "
    "région Tanger-Tétouan-Al Hoceïma. Le score est une sortie du modèle, "
    "pas une probabilité calibrée d'inondation.",
)
status_badge("Résultat de modèle, exploratoire", "demonstration")

# Seuil partagé entre les onglets.
if "seuil_ml" not in st.session_state:
    st.session_state["seuil_ml"] = 0.50
if "seuil_ml_pending" in st.session_state:
    st.session_state["seuil_ml"] = st.session_state.pop("seuil_ml_pending")

onglets = st.tabs(
    ["Score continu", "Classification interactive", "Statistiques", "Explicabilité", "Méthode et limites"]
)

# ---------------------------------------------------------------------------
# Onglet 1 — Score continu
# ---------------------------------------------------------------------------

with onglets[0]:
    scores, meta = _scores()
    st.markdown(
        "**Encadré :** Le score est une sortie du modèle, pas une probabilité "
        "calibrée d'inondation."
    )
    col_carte, col_ctrl = st.columns([3, 1])
    with col_ctrl:
        fond = st.selectbox("Fond de carte", list(BASE_TILE_NAMES), index=0, key="fond_score")
        opacite = st.slider("Opacité", 0.1, 1.0, 0.7, 0.05, key="opacite_score")
        masquer_faibles = st.checkbox(
            "Masquer les scores très faibles (< 0,05)", value=True, key="masquer_faibles_score"
        )
        echelle_label = st.selectbox(
            "Échelle", ["Racine carrée", "Linéaire"], key="echelle_score"
        )
    score_min_visible = 0.05 if masquer_faibles else 0.0
    echelle = "racine" if echelle_label == "Racine carrée" else "lineaire"
    rgba = render_score_rgba(scores, score_min_visible=score_min_visible, echelle=echelle)
    web, bounds = reproject_to_web_mercator(rgba, meta["transform"], meta["crs"])
    img = Image.fromarray(web.astype("uint8"), mode="RGBA")
    centre = [(bounds[0][0] + bounds[1][0]) / 2, (bounds[0][1] + bounds[1][1]) / 2]
    carte = folium.Map(location=centre, zoom_start=10, tiles=None, control_scale=True)
    base_tile_layers(carte, fond)
    folium.raster_layers.ImageOverlay(
        image=img, bounds=bounds, opacity=opacite, name="Score du modèle"
    ).add_to(carte)
    folium.LayerControl(collapsed=True).add_to(carte)
    # Affichage via streamlit-folium si disponible.
    try:
        from streamlit_folium import st_folium as _st_folium

        _st_folium(carte, width=None, height=600, returned_objects=[])
    except Exception:
        import streamlit.components.v1 as components

        components.html(carte._repr_html_(), height=600)

    # Part des pixels masqués.
    valid = ~np.isnan(scores)
    seuil_masque = 0.05 if masquer_faibles else 0.0
    masques = int(np.sum(valid & (scores < seuil_masque)))
    pct_masques = 100.0 * masques / int(valid.sum()) if int(valid.sum()) else 0.0
    st.caption(
        f"{pct_masques:.0f} % des pixels valides ont un score inférieur à 0,05 "
        f"et sont masqués."
    )
    st.caption("Cet affichage ne change ni les scores ni les statistiques.")
    # Légende
    st.markdown(
        f'<div style="display:flex;align-items:center;gap:8px;font-size:0.85rem;">'
        f'<span style="width:180px;height:12px;border-radius:6px;'
        f'background:linear-gradient(90deg,rgb(255,245,200),rgb(255,165,0),'
        f'rgb(220,50,50),rgb(139,0,0),rgb(75,0,130));display:inline-block;"></span>'
        f'<span>0</span><span style="margin-left:auto;">1</span></div>'
        f'<div style="font-size:0.8rem;color:{PALETTE["steel"]};margin-top:4px;">'
        f'Pas de données : transparent. Score masqué : transparent.</div>',
        unsafe_allow_html=True,
    )

# ---------------------------------------------------------------------------
# Onglet 2 — Classification interactive
# ---------------------------------------------------------------------------

with onglets[1]:
    scores, meta = _scores()
    seuil = st.slider(
        "Seuil de classification", 0.0, 1.0, float(st.session_state["seuil_ml"]), 0.05,
        key="seuil_ml",
    )
    c1, c2, c3, c4 = st.columns(4)
    if c1.button("Seuil 0,30"):
        st.session_state["seuil_ml_pending"] = 0.30
        st.rerun()
    if c2.button("Seuil 0,50"):
        st.session_state["seuil_ml_pending"] = 0.50
        st.rerun()
    if c3.button("Seuil 0,70"):
        st.session_state["seuil_ml_pending"] = 0.70
        st.rerun()
    if c4.button("Réinitialiser"):
        st.session_state["seuil_ml_pending"] = 0.50
        st.rerun()
    seuil = float(st.session_state["seuil_ml"])

    img = Image.fromarray(_class_image(seuil).astype("uint8"), mode="RGBA")
    # Reprojection de l'image de classes.
    classes_arr = classify(scores, seuil)
    web, bounds = reproject_to_web_mercator(
        render_class_rgba(classes_arr), meta["transform"], meta["crs"]
    )
    img = Image.fromarray(web.astype("uint8"), mode="RGBA")
    centre = [(bounds[0][0] + bounds[1][0]) / 2, (bounds[0][1] + bounds[1][1]) / 2]
    carte = folium.Map(location=centre, zoom_start=10, tiles=None, control_scale=True)
    base_tile_layers(carte, st.session_state.get("fond_class", "Neutre"))
    st.selectbox("Fond de carte", list(BASE_TILE_NAMES), index=0, key="fond_class")
    folium.raster_layers.ImageOverlay(
        image=img, bounds=bounds, opacity=0.6, name="Classification"
    ).add_to(carte)
    try:
        from streamlit_folium import st_folium as _st_folium

        _st_folium(carte, width=None, height=600, returned_objects=[])
    except Exception:
        import streamlit.components.v1 as components

        components.html(carte._repr_html_(), height=600)

    # Comparaison pixel par pixel avec la classification initiale.
    if abs(seuil - 0.50) < 1e-9:
        init = _classes()
        calc = classify(scores, 0.50)
        valid = ~np.isnan(scores)
        identique = bool((calc[valid] == init[valid]).all())
        if identique:
            st.success("Identique à la classification initiale de LSI1.")
        else:
            st.warning("Différence détectée avec la classification initiale de LSI1.")

    st.markdown(
        f'<div style="font-size:0.85rem;">'
        f'<span style="display:inline-block;width:12px;height:12px;background:{PALETTE["storm"]};margin-right:4px;"></span>Classe 1 (score ≥ seuil)<br>'
        f'<span style="display:inline-block;width:12px;height:12px;background:{PALETTE["frost"]};margin-right:4px;"></span>Classe 0<br>'
        f'<span style="display:inline-block;width:12px;height:12px;border:1px solid {PALETTE["bordure"]};margin-right:4px;"></span>Pas de données</div>',
        unsafe_allow_html=True,
    )

# ---------------------------------------------------------------------------
# Onglet 3 — Statistiques
# ---------------------------------------------------------------------------

with onglets[2]:
    scores, _ = _scores()
    seuil = float(st.session_state.get("seuil_ml", 0.50))
    stats = class_stats(scores, seuil)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Pixels classe 0", f"{stats['classe_0']:,}".replace(",", " "))
    k2.metric("Pixels classe 1", f"{stats['classe_1']:,}".replace(",", " "))
    k3.metric("Surface classe 1 (km²)", f"{stats['surface_classe_1_km2']:.2f}")
    k4.metric("% classe 1", f"{stats['pourcentage_1']:.2f} %")

    # Histogramme (échelle log en ordonnée).
    counts, edges = score_histogram(scores, bins=40)
    centres = (edges[:-1] + edges[1:]) / 2
    fig = go.Figure(go.Bar(x=centres, y=counts + 1, marker_color=PALETTE["steel"]))
    fig.add_vline(x=seuil, line_dash="dash", line_color=PALETTE["ferme"])
    fig.update_yaxes(type="log", title="Nombre de pixels (+1)")
    fig.update_xaxes(title="Score du modèle", range=[0, 1])
    fig.update_layout(height=360, margin=dict(l=40, r=20, t=20, b=40))
    st.plotly_chart(fig, use_container_width=True)

    st.markdown("#### Seuils de référence")
    tableau = []
    for s in (0.30, 0.50, 0.70):
        st_ = class_stats(scores, s)
        tableau.append(
            {
                "Seuil": s,
                "Pixels classe 1": st_["classe_1"],
                "Surface (km²)": round(st_["surface_classe_1_km2"], 2),
                "% pixels valides": round(st_["pourcentage_1"], 2),
            }
        )
    st.dataframe(pd.DataFrame(tableau), hide_index=True, use_container_width=True)

# ---------------------------------------------------------------------------
# Onglet 4 — Explicabilité
# ---------------------------------------------------------------------------

with onglets[3]:
    st.subheader("Importance SHAP (comportement du modèle)")
    st.image(str(PROJECT_ROOT / "data" / "ml" / "interpretabilite" / "shap_importance.png"))
    st.image(str(PROJECT_ROOT / "data" / "ml" / "interpretabilite" / "shap_summary.png"))
    df = _shap_table()
    total = float(df["importance_shap_moyenne_absolue"].sum())
    st.markdown("#### Classement SHAP (pourcentage relatif)")
    for _, ligne in df.sort_values("importance_shap_moyenne_absolue", ascending=False).iterrows():
        st.markdown(
            f"- **{ligne['variable']}** : "
            f"{ligne['importance_shap_moyenne_absolue']:.6f} "
            f"({ligne['pourcentage']:.1f} %)"
        )
    st.caption(
        "SHAP décrit le comportement du modèle, pas une cause physique. "
        "Les codes d'occupation du sol sont des catégories."
    )
    st.markdown("#### Importance du Random Forest (docs/lsi1/resultats_ML.md §3)")
    st.markdown(
        "- Altitude : 46,76 %\n- Pente : 27,61 %\n"
        "- Distance aux oueds : 16,68 %\n- Occupation du sol : 8,95 %"
    )
    st.caption(
        "Ces pourcentages sont l'importance du Random Forest, pas du SHAP."
    )

# ---------------------------------------------------------------------------
# Onglet 5 — Méthode et limites
# ---------------------------------------------------------------------------

with onglets[4]:
    st.subheader("Données d'entraînement")
    st.markdown(
        "- 1 148 248 observations (33 525 positives, 1 114 723 négatives).\n"
        "- Échantillon final : 201 150 observations (rapport 1 positive pour 5 négatives).\n"
        "- 4 variables explicatives : altitude, pente, distance aux oueds, occupation du sol.\n"
        "- Random Forest : 100 arbres, seuil 0,5.\n"
        "- Validation spatiale : GroupKFold à 5 folds (blocs de 34 pixels ≈ 1 km)."
    )
    st.subheader("Métriques (validation spatiale)")
    metriques = pd.DataFrame(
        {
            "Indicateur": ["Précision", "Rappel", "F1-score", "Average Precision", "ROC-AUC"],
            "Valeur": [0.2033, 0.7055, 0.3142, 0.2648, 0.9219],
        }
    )
    st.dataframe(metriques, hide_index=True, use_container_width=True)
    st.markdown(
        "Les labels proviennent de détections Sentinel-1. Ces performances "
        "mesurent la reproduction de ces labels, pas la capacité à prévoir "
        "des inondations futures."
    )
    st.subheader("Limites")
    st.markdown(
        "- Les labels Sentinel-1 ne sont pas un inventaire exhaustif des inondations.\n"
        "- Pas de validation indépendante sur inventaires vérifiés.\n"
        "- Les scores ne sont pas des probabilités calibrées.\n"
        "- Le seuil est un paramètre d'exploration.\n"
        "- Les 4 variables ne couvrent pas tous les mécanismes hydrologiques.\n"
        "- Pas de données pluviométriques événementielles.\n"
        "- SHAP décrit le comportement du modèle, pas une causalité.\n"
        "- Pas de flux en direct ni de consigne officielle : cartographie exploratoire."
    )
