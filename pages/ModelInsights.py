"""Model Insights — résultats réels du modèle Random Forest V2.

Les valeurs affichées proviennent de ``docs/lsi1/resultats_ML.md`` et du
fichier SHAP ``data/ml/interpretabilite/importance_shap_variables.csv``.
Aucune métrique n'est inventée ; lorsqu'une donnée n'est pas documentée,
elle est indiquée comme indisponible.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from src.ui.colors import PALETTE
from src.ui.plotly_theme import TEMPLATE_NAME
from src.ui.style import PROJECT_ROOT, callout, page_header, panel, section

page_header(
    "Model Insights",
    "Résultats réels du modèle Random Forest V2 (susceptibilité spatiale).",
)

callout(
    "Le score de susceptibilité ML n'est pas une probabilité directe de "
    "prédiction d'une future inondation. Les performances mesurent la "
    "reproduction des labels Sentinel-1, pas la prévision d'événements futurs.",
    "info",
    titre="Lecture scientifique",
)

# --- Tableau de bord des performances -------------------------------------
section(
    "Tableau de bord des performances",
    "Validation croisée spatiale GroupKFold à 5 folds.",
)

metriques = {
    "Précision": 0.2033,
    "Rappel": 0.7055,
    "F1-score": 0.3142,
    "Average Precision": 0.2648,
    "ROC-AUC": 0.9219,
}
cols = st.columns(len(metriques))
for colonne, (nom, valeur) in zip(cols, metriques.items()):
    colonne.metric(nom, f"{valeur:.4f}")

st.caption(
    "Accuracy : non disponible dans les résultats documentés ; elle n'est pas "
    "rapportée pour éviter toute métrique non vérifiée."
)

with panel("Métriques détaillées"):
    df_metriques = pd.DataFrame(
        {"Indicateur": list(metriques), "Valeur": list(metriques.values())}
    )
    st.dataframe(df_metriques, hide_index=True, width="stretch")

st.caption(
    "Les labels proviennent de détections Sentinel-1. Ces performances "
    "mesurent la reproduction de ces labels, pas la capacité à prévoir des "
    "inondations futures."
)

# --- Matrice de confusion --------------------------------------------------
section(
    "Matrice de confusion",
    "Effectifs VP / FP / VN / FN.",
)
with panel("Matrice de confusion"):
    st.info(
        "Les effectifs de la matrice de confusion (VP, FP, VN, FN) ne sont pas "
        "fournis dans les résultats documentés. Seules les métriques agrégées "
        "(précision, rappel, F1, Average Precision, ROC-AUC) sont disponibles. "
        "Aucune valeur n'est inventée."
    )
    st.caption(
        "Définitions : VP = inondation correctement détectée ; FP = faux "
        "positif ; VN = absence correctement identifiée ; FN = inondation non "
        "détectée."
    )

# --- Analyse SHAP interactive ---------------------------------------------
section("Analyse SHAP", "Importance SHAP moyenne absolue (modèle réel).")

chemin_shap = PROJECT_ROOT / "data" / "ml" / "interpretabilite" / "importance_shap_variables.csv"
if chemin_shap.exists():
    df_shap = pd.read_csv(chemin_shap, encoding="utf-8-sig")
    st.dataframe(df_shap, hide_index=True, width="stretch")

    try:
        import plotly.express as px

        colonne_variable = df_shap.columns[0]
        colonne_importance = df_shap.columns[1]
        figure = px.bar(
            df_shap.sort_values(colonne_importance, ascending=True),
            x=colonne_importance,
            y=colonne_variable,
            orientation="h",
            title="Classement des variables (SHAP)",
        )
        figure.update_layout(template=TEMPLATE_NAME, height=360)
        st.plotly_chart(figure, width="stretch")
    except Exception:  # noqa: BLE001
        st.caption("Graphique SHAP indisponible (plotly).")

    chemin_summary = (
        PROJECT_ROOT / "data" / "ml" / "interpretabilite" / "shap_summary.png"
    )
    chemin_importance = (
        PROJECT_ROOT / "data" / "ml" / "interpretabilite" / "shap_importance.png"
    )
    if chemin_summary.exists():
        st.image(str(chemin_summary), caption="SHAP Summary Plot")
    if chemin_importance.exists():
        st.image(str(chemin_importance), caption="Importance SHAP")

    variables = df_shap.iloc[:, 0].astype(str).tolist()
    variable_choisie = st.selectbox(
        "Variable SHAP", variables, key="shap_variable_selection"
    )
    if variable_choisie:
        st.caption(
            f"La variable « {variable_choisie} » est classée selon son importance "
            "SHAP moyenne absolue. SHAP décrit le comportement du modèle, pas "
            "une relation causale."
        )
else:
    st.warning("Fichier SHAP introuvable.")

st.caption(
    "SHAP décrit le comportement du modèle, pas une cause physique. "
    "Les codes d'occupation du sol sont des catégories."
)

# --- Importance Random Forest ----------------------------------------------
section("Importance du Random Forest", "Valeurs de docs/lsi1/resultats_ML.md §3.")
st.markdown(
    "- Altitude : 46,76 %\n- Pente : 27,61 %\n"
    "- Distance aux oueds : 16,68 %\n- Occupation du sol : 8,95 %"
)
st.caption("Ces pourcentages sont l'importance du Random Forest, pas du SHAP.")

# --- Comparaison SIG vs ML -------------------------------------------------
section("Comparaison SIG vs ML", "Performances et résultats cartographiques.")
with panel("Comparaison"):
    st.markdown(
        "**SIG multicritère**\n"
        "- Approche fondée sur des règles expertes et des critères pondérés.\n"
        "- Transparent et interprétable par construction.\n"
        "- Dépend de l'expertise et des hypothèses de pondération.\n\n"
        "**Machine Learning (Random Forest V2)**\n"
        "- Apprend des associations à partir des labels Sentinel-1.\n"
        "- Peut capturer des interactions non linéaires.\n"
        "- Dépend de la qualité et de la couverture des labels ; ne prouve pas "
        "de causalité.\n\n"
        "Aucune méthode n'est présentée comme systématiquement supérieure : "
        "le SIG est explicite, le ML est exploratoire."
    )
    st.caption(
        "Comparaison expérimentale documentée : l'ajout de la pente améliore "
        "l'Average Precision (0,2227 → 0,2648) et le ROC-AUC (0,8995 → 0,9219)."
    )

# --- Transparence scientifique ---------------------------------------------
section("Transparence scientifique", "Limites, données et hypothèses.")
with st.expander("Sources et méthode"):
    st.markdown(
        "- **Métriques et SHAP** : docs/lsi1/resultats_ML.md.\n"
        "- **Limites** : docs/lsi1/limites_scientifiques.md.\n"
        "- **Modèle** : Random Forest V2, 100 arbres, 4 variables.\n"
        "- **Labels** : détections Sentinel-1 (référence d'apprentissage, non "
        "inventaire exhaustif).\n"
        "- **Scores** : non calibrés comme probabilités réelles d'inondation.\n"
        "- **Seuil de classification** : 0,5 (paramètre, pas frontière physique).\n"
        "Un indice est un calcul, pas une consigne officielle."
    )

st.caption(
    "Le score de susceptibilité ML n'est pas une probabilité directe de "
    "prédiction d'une future inondation."
)