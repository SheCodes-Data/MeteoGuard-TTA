"""Tests du module src.ml.raster."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("rasterio")

ROOT = Path(__file__).resolve().parents[1]
FICHIERS = [
    "data/ml/score_detection_sentinel1_v2.tif",
    "data/ml/classe_detection_sentinel1_v2.tif",
]


def _hashes(root: Path) -> dict[str, str]:
    return {
        rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in FICHIERS
    }


if not all((ROOT / rel).is_file() for rel in FICHIERS):
    pytest.skip("rasters ML absents", allow_module_level=True)

from src.ml.raster import (
    class_stats,
    classify,
    load_initial_classes,
    load_scores,
    render_class_rgba,
    render_score_rgba,
    reproject_to_web_mercator,
    score_histogram,
)
from src.roads.graph import ZONE_BOUNDS


def test_rasters_lecture_seule() -> None:
    avant = _hashes(ROOT)
    scores, meta = load_scores()
    classes = load_initial_classes()
    c = classify(scores, 0.5)
    _ = class_stats(scores, 0.5)
    _ = score_histogram(scores, 10)
    _ = render_score_rgba(scores)
    _ = render_class_rgba(classes)
    _ = reproject_to_web_mercator(render_score_rgba(scores), meta=meta)
    apres = _hashes(ROOT)
    assert avant == apres


def test_dimensions_et_nodata() -> None:
    scores, meta = load_scores()
    assert scores.dtype == np.float32
    assert scores.shape == (1399, 1064)
    assert str(meta["crs"]) == "EPSG:32630"
    assert int(np.isnan(scores).sum()) == 625685
    assert float(np.nanmean(scores)) == pytest.approx(0.0356925, rel=1e-4)
    classes = load_initial_classes()
    assert classes.dtype == np.uint8
    assert int((classes == 255).sum()) == 625685
    assert int((classes == 0).sum()) + int((classes == 1).sum()) == 862851
    assert int((classes == 1).sum()) == 26123


def test_classify_coincide() -> None:
    scores, _ = load_scores()
    classes = load_initial_classes()
    calc = classify(scores, 0.5)
    valid = ~np.isnan(scores)
    assert bool((calc[valid] == classes[valid]).all())
    assert int((calc == 255).sum()) == 625685


def test_class_stats() -> None:
    scores, _ = load_scores()
    stats = class_stats(scores, 0.5)
    assert stats["classe_1"] == 26123
    assert stats["classe_0"] == 836728
    # alias de clés
    assert stats["classe_1"] == 26123


def test_seuils_documentes() -> None:
    scores, _ = load_scores()
    attendus = {
        0.05: 72500,
        0.10: 57459,
        0.20: 45030,
        0.30: 37799,
        0.50: 26123,
        0.70: 15176,
        0.90: 7041,
        1.00: 5,
    }
    for seuil, attendu in attendus.items():
        assert class_stats(scores, seuil)["classe_1"] == attendu


def test_classify_nodata_et_monotonie() -> None:
    scores, _ = load_scores()
    valid = ~np.isnan(scores)
    n_valid = int(valid.sum())
    seuils = [0.0, 0.05, 0.1, 0.2, 0.3, 0.5, 0.7, 0.9, 1.0]
    precedents = None
    for seuil in seuils:
        c = classify(scores, seuil)
        assert int((c == 255).sum()) == 625685
        assert int((c == 0).sum()) + int((c == 1).sum()) == n_valid
        n1 = int((c == 1).sum())
        if precedents is not None:
            assert n1 <= precedents
        precedents = n1
    # seuil 0 -> tous les pixels valides en classe 1
    c0 = classify(scores, 0.0)
    assert int((c0[valid] == 1).sum()) == n_valid


def test_classify_identique_a_0_5() -> None:
    scores, _ = load_scores()
    classes = load_initial_classes()
    calc = classify(scores, 0.5)
    valid = ~np.isnan(scores)
    assert bool((calc[valid] == classes[valid]).all())


def test_rgba_transparent_nodata() -> None:
    scores, _ = load_scores()
    rgba = render_score_rgba(scores)
    nodata_mask = np.isnan(scores)
    assert bool((rgba[nodata_mask, 3] == 0).all())
    classes = load_initial_classes()
    rgba2 = render_class_rgba(classes)
    assert bool((rgba2[classes == 255, 3] == 0).all())


def test_reprojection_emprise() -> None:
    scores, meta = load_scores()
    rgba = render_score_rgba(scores)
    web, bounds = reproject_to_web_mercator(rgba, meta=meta)
    # bounds = [[bottom, left], [top, right]]
    lat_min, lon_min, lat_max, lon_max = ZONE_BOUNDS
    bottom, left = bounds[0]
    top, right = bounds[1]
    assert lat_min - 2 <= bottom <= lat_max + 2
    assert lat_min - 2 <= top <= lat_max + 2
    assert lon_min - 2 <= left <= lon_max + 2
    assert lon_min - 2 <= right <= lon_max + 2


def test_textes_pages_pas_expressions_interdites() -> None:
    interdits = [
        "probabilité d'inondation",
        "prédiction d'inondation",
        "alerte",
        "zone inondable",
        "temps réel",
    ]
    pages = list((ROOT / "pages").glob("*.py"))
    for page in pages:
        texte = page.read_text(encoding="utf-8").lower()
        for mot in interdits:
            assert mot not in texte, f"{mot} trouvé dans {page.name}"


def test_render_score_params() -> None:
    scores, _ = load_scores()
    valid = ~np.isnan(scores)
    img = render_score_rgba(scores, score_min_visible=0.05, echelle="racine")
    below = valid & (scores < 0.05)
    above = valid & (scores >= 0.05)
    assert bool((img[below, 3] == 0).all())
    assert bool((img[above, 3] == 180).all())
    assert bool((img[np.isnan(scores), 3] == 0).all())
    img0 = render_score_rgba(scores, score_min_visible=0.0, echelle="lineaire")
    assert bool((img0[valid, 3] != 0).all())
    # distinction de couleur entre 0,1 et 0,5
    a = render_score_rgba(np.array([[0.1]], dtype=np.float32), score_min_visible=0.0)
    b = render_score_rgba(np.array([[0.5]], dtype=np.float32), score_min_visible=0.0)
    dist = float(np.sqrt(np.sum((a[0, 0, :3].astype(int) - b[0, 0, :3].astype(int)) ** 2)))
    assert dist > 50


def test_import_raster_sans_modules_bloques() -> None:
    import subprocess
    import sys

    code = (
        "import sys\n"
        "for m in ('streamlit','plotly','src.ui','src.roads'):\n"
        "    sys.modules[m]=None\n"
        "import src.ml.raster\n"
        "print('ok')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert result.returncode == 0, result.stderr


def test_aucun_nom_supprime_ne_subsite() -> None:
    for dossier in (ROOT / "pages", ROOT / "src", ROOT / "tests"):
        for p in dossier.rglob("*.py"):
            if p.resolve() == Path(__file__).resolve():
                continue
            texte = p.read_text(encoding="utf-8")
            for nom in ("reproject_to_3857", "reproject_raster", "reproject_image"):
                assert nom not in texte, f"{nom} subsiste dans {p}"
