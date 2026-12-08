from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from src.database import database as backend
from src.database import reports


def _photo_png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (4, 4), color=(10, 20, 30)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def base_temp(tmp_path, monkeypatch):
    db_dir = tmp_path / "processed"
    db_dir.mkdir()
    photo_dir = tmp_path / "uploads" / "signalements"
    photo_dir.mkdir(parents=True)
    monkeypatch.setattr(backend, "DB_PATH", db_dir / "signalements.db")
    monkeypatch.setattr(backend, "PHOTO_DIR", photo_dir)
    monkeypatch.setattr(backend, "PROJECT_DIR", tmp_path)
    return tmp_path


def test_parcours_signalement(base_temp) -> None:
    photo = _photo_png()
    ref = reports.submit_report(
        "Lieu test",
        "Inondation",
        "Description test",
        lat=35.6,
        lon=-5.5,
        photo_bytes=photo,
        photo_name="photo.png",
    )
    assert ref is not None

    en_attente = reports.list_reports(statut="en attente")
    assert not en_attente.empty
    assert ref in set(en_attente["reference"])

    report_id = int(en_attente.iloc[0]["id"])
    reports.validate_report(report_id, admin="admin")

    confirmes = reports.get_confirmed_closures()
    assert ref in set(confirmes["reference"])

    stats = reports.get_event_stats()
    assert stats["par_statut"]["validé"] >= 1

    # Nouvelle lecture (connexion recréée à chaque appel) : donnée persistée.
    valides = reports.list_reports(statut="validé")
    assert ref in set(valides["reference"])