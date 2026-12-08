from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_modelinsights_lit_table_shap_csv() -> None:
    texte = (ROOT / "pages" / "ModelInsights.py").read_text(encoding="utf-8")
    assert "Table SHAP indisponible" not in texte
    assert "importance_shap_variables.csv" in texte
    assert "read_csv" in texte