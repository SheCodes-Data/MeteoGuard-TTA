"""Model Insights — comparaison SIG multicritère / machine learning.

Les valeurs ci-dessous sont des données de démonstration, clairement affichées
comme telles : les modèles ne sont pas encore entraînés. Le machine learning ne
concerne que la carte de susceptibilité, jamais la partie routière.
"""

from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

#: Importance des variables (valeurs SHAP de démonstration).
FEATURE_IMPORTANCE: Final[dict[str, float]] = {
    "Pente": 0.22,
    "Distance aux oueds": 0.28,
    "Altitude": 0.17,
    "Précipitations": 0.14,
    "Occupation du sol": 0.11,
}

#: Courbes ROC de démonstration (listes de points (faux positifs, vrais positifs)).
ROC_CURVES: Final[dict[str, list[tuple[float, float]]]] = {
    "SIG multicritère": [
        (0.0, 0.0), (0.05, 0.18), (0.12, 0.34), (0.22, 0.52),
        (0.35, 0.68), (0.50, 0.78), (0.68, 0.86), (0.85, 0.93), (1.0, 1.0),
    ],
    "Machine learning": [
        (0.0, 0.0), (0.03, 0.25), (0.08, 0.46), (0.15, 0.64),
        (0.25, 0.78), (0.40, 0.88), (0.60, 0.94), (0.80, 0.97), (1.0, 1.0),
    ],
}

#: Matrices de confusion de démonstration (lignes = réalité, colonnes = prédiction).
CONFUSION_MATRICES: Final[dict[str, list[list[int]]]] = {
    "SIG multicritère": [[42, 18], [24, 36]],
    "Machine learning": [[51, 9], [15, 45]],
}


def _auc(points: list[tuple[float, float]]) -> float:
    """Aire sous la courbe ROC par intégration trapézoïdale."""
    fpr = np.array([point[0] for point in points], dtype=float)
    tpr = np.array([point[1] for point in points], dtype=float)
    trapz = getattr(np, "trapezoid", None) or getattr(np, "trapz", None)
    if trapz is None:
        # Repli manuel si aucune fonction numpy n'est disponible.
        aire = 0.0
        for i in range(1, len(fpr)):
            aire += (fpr[i] - fpr[i - 1]) * (tpr[i] + tpr[i - 1]) / 2.0
        return float(aire)
    return float(trapz(tpr, fpr))


def get_model_metrics() -> pd.DataFrame:
    """Tableau comparatif des métriques (AUC, précision, rappel).

    La précision et le rappel sont calculés depuis les matrices de confusion,
    l'AUC par intégration trapézoïdale des courbes ROC.
    """
    rows: list[dict[str, object]] = []
    for method in CONFUSION_MATRICES:
        matrix = CONFUSION_MATRICES[method]
        vp = int(matrix[0][0])
        fp = int(matrix[1][0])
        fn = int(matrix[0][1])
        precision = vp / (vp + fp) if (vp + fp) else 0.0
        rappel = vp / (vp + fn) if (vp + fn) else 0.0
        auc = _auc(ROC_CURVES[method])
        rows.append(
            {
                "Méthode": method,
                "AUC": round(auc, 2),
                "Précision": round(precision, 2),
                "Rappel": round(rappel, 2),
            }
        )
    return pd.DataFrame(rows, columns=["Méthode", "AUC", "Précision", "Rappel"])


def get_roc_curves() -> dict[str, pd.DataFrame]:
    """Courbes ROC des deux méthodes, sous forme de tableaux (fpr, tpr)."""
    result: dict[str, pd.DataFrame] = {}
    for method, points in ROC_CURVES.items():
        frame = pd.DataFrame(points, columns=["fpr", "tpr"])
        result[method] = frame
    return result


def get_confusion_matrix(method: str) -> pd.DataFrame:
    """Matrice de confusion pour la méthode choisie (réalité × prédiction)."""
    matrix = CONFUSION_MATRICES.get(method, CONFUSION_MATRICES["SIG multicritère"])
    frame = pd.DataFrame(
        matrix,
        index=["Réel : inondé", "Réel : non inondé"],
        columns=["Prédit : inondé", "Prédit : non inondé"],
    )
    return frame


def get_shap_importance() -> pd.DataFrame:
    """Importance des variables, triée de la plus forte à la plus faible."""
    frame = pd.DataFrame(
        {"variable": list(FEATURE_IMPORTANCE), "importance": list(FEATURE_IMPORTANCE.values())}
    )
    return frame.sort_values("importance", ascending=False, ignore_index=True)


def is_available() -> bool:
    """Vrai si les résultats réels du modèle sont branchés (pas encore)."""
    return False


def confusion_totals(matrix: pd.DataFrame) -> dict[str, int]:
    """Totaux utiles d'une matrice de confusion (VP, VN, FP, FN)."""
    values = matrix.to_numpy()
    vp = int(values[0, 0])
    fn = int(values[0, 1])
    fp = int(values[1, 0])
    vn = int(values[1, 1])
    return {"VP": vp, "VN": vn, "FP": fp, "FN": fn}
