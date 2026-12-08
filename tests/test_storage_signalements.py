"""Tests de l'interface de stockage et des fonctions d'administration."""

from __future__ import annotations

import io

import pandas as pd
import pytest

from src.database import database as backend
from src.database import reports as db
from src.database.storage import get_storage


def test_storage_delegue_au_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        backend,
        "ajouter_signalement",
        lambda *args, **kwargs: "SG-TEST-000001",
    )

    reference = get_storage().ajouter_signalement(
        "inondation", "Lieu", "Description"
    )

    assert reference == "SG-TEST-000001"


def test_plafond_global_bloque_le_deuxieme_envoi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("METEOGUARD_MAX_SIGNALEMENTS_PAR_HEURE", "1")
    db.submit_report("Lieu 1", "Inondation", "Premier")

    with pytest.raises(ValueError) as erreur:
        db.submit_report("Lieu 2", "Inondation", "Deuxième")

    assert "plafond" in str(erreur.value).casefold()
    assert len(db.list_reports()) == 1


def test_journal_admin_est_conserve() -> None:
    reference = db.submit_report("Lieu", "Inondation", "Description")
    identifiant = int(
        db.list_reports().loc[
            db.list_reports()["reference"] == reference, "id"
        ].iloc[0]
    )

    db.validate_report(identifiant, admin="agent", commentaire="Vérifié")

    historique = db.get_report_history(identifiant)
    assert len(historique) == 1
    assert historique[0]["administrateur"] == "agent"
    assert historique[0]["action"] == "validation"
    assert historique[0]["commentaire"] == "Vérifié"


def test_export_csv_des_signalements() -> None:
    db.submit_report("Plage", "Inondation", "Eau", lat=35.6, lon=-5.3)

    contenu = db.export_reports_csv()

    assert contenu.startswith(b"\xef\xbb\xbf")
    table = pd.read_csv(io.BytesIO(contenu), encoding="utf-8-sig")
    assert list(table.columns) == list(db.REPORT_COLUMNS)
    assert list(table["lieu"]) == ["Plage"]
