"""Tests automatiques des pages Streamlit (sans navigateur).

Exécuter avec le vrai Streamlit installé :

    .venv/Scripts/python.exe -m pytest tests_pages/ -q
    # ou
    .venv/bin/python -m pytest tests_pages/ -q

Ces tests ne tournent pas avec ``tests/conftest.py`` (qui remplace Streamlit
par un faux module) : ils vivent donc dans ``tests_pages/`` avec un conftest
vide.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted(
    p for p in (ROOT / "pages").glob("*.py") if p.name != "_template.py"
)


def _set_temp_reports(monkeypatch, tmp_path) -> None:
    """Redirige la base et les photos du backend vers ``tmp_path``.

    Le backend ``src.database.database`` n'est pas modifié : seuls ses chemins
    de module sont remplacés, pour que la base et les photos soient créées dans
    un dossier temporaire.
    """
    import src.database.database as backend

    monkeypatch.setattr(backend, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(
        backend, "DB_PATH", tmp_path / "data" / "processed" / "signalements.db"
    )
    monkeypatch.setattr(
        backend, "PHOTO_DIR", tmp_path / "data" / "uploads" / "signalements"
    )
    backend.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    backend.PHOTO_DIR.mkdir(parents=True, exist_ok=True)


def _par_libelle(elements, libelle: str):
    """Premier widget dont le libellé correspond, sinon erreur explicite."""
    for element in elements:
        if getattr(element, "label", None) == libelle:
            return element
    raise AssertionError(f"Widget introuvable : {libelle}")


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_page_runs(page: Path, monkeypatch, tmp_path) -> None:
    """Chaque page doit s'exécuter sans exception."""
    _set_temp_reports(monkeypatch, tmp_path)
    at = AppTest.from_file(str(page))
    # RoadWatch calcule le classement critique et les scores RoadRisk,
    # ce qui peut dépasser la minute sur une machine modeste.
    timeout = 300 if page.name in ("RoadWatch.py", "FloodMap.py") else 60
    at.run(timeout=timeout)
    assert not at.exception, at.exception


def test_overview_sans_villages(monkeypatch, tmp_path) -> None:
    """La Vue d'ensemble s'exécute même sans aucun village suivi."""
    import src.roads.graph as roads_graph

    monkeypatch.setattr(
        roads_graph,
        "load_villages",
        lambda *args, **kwargs: pd.DataFrame(
            columns=["nom", "lat", "lon", "population"]
        ),
    )
    at = AppTest.from_file(str(ROOT / "pages" / "Overview.py"))
    at.run(timeout=60)
    assert not at.exception, at.exception

    textes = " ".join(str(getattr(element, "value", element)) for element in at.markdown)
    assert "MeteoGuard TTA" in textes
    # La citation longue et le texte de périmètre ont quitté la page.
    assert "mg-quote" not in textes
    assert "Périmètre" not in textes


def test_administration_sans_mot_de_passe(monkeypatch, tmp_path) -> None:
    """Sans mot de passe configuré : message d'information, pas d'erreur."""
    _set_temp_reports(monkeypatch, tmp_path)
    monkeypatch.delenv("METEOGUARD_ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    at = AppTest.from_file(str(ROOT / "pages" / "Administration.py"))
    at.run(timeout=60)
    assert not at.exception, at.exception
    textes = " ".join(str(getattr(e, "value", e)) for e in at.info)
    assert "Aucun mot de passe" in textes


def test_administration_avec_mot_de_passe(monkeypatch, tmp_path) -> None:
    """Avec METEOGUARD_ADMIN_PASSWORD défini : la page s'exécute sans erreur."""
    _set_temp_reports(monkeypatch, tmp_path)
    monkeypatch.setenv("METEOGUARD_ADMIN_PASSWORD", "secret")
    at = AppTest.from_file(str(ROOT / "pages" / "Administration.py"))
    at.run(timeout=60)
    assert not at.exception, at.exception


def test_signalement_soumission_formulaire(monkeypatch, tmp_path) -> None:
    """Le formulaire enregistre le signalement et affiche sa référence."""
    _set_temp_reports(monkeypatch, tmp_path)
    import src.database.reports as reports

    at = AppTest.from_file(str(ROOT / "pages" / "Signalement.py"))
    at.run(timeout=60)
    assert not at.exception, at.exception

    _par_libelle(at.text_input, "Localisation").set_value("Plage de Fnideq")
    _par_libelle(at.text_area, "Description").set_value("Eau sur la chaussée")
    _par_libelle(at.button, "Envoyer le signalement").click()
    at.run(timeout=60)

    assert not at.exception, at.exception
    reference = str(at.session_state["dernier_signalement"])
    assert reference.startswith("SG-")
    succes = " ".join(str(element.value) for element in at.success)
    assert reference in succes

    enregistres = reports.list_reports()
    assert len(enregistres) == 1
    assert enregistres.iloc[0]["lieu"] == "Plage de Fnideq"
    assert enregistres.iloc[0]["statut"] == "en attente"


def test_signalement_suivi_complement(monkeypatch, tmp_path) -> None:
    """Suivi par référence : demande de complément et réponse citoyenne."""
    _set_temp_reports(monkeypatch, tmp_path)
    import src.database.reports as reports

    reference = reports.submit_report("Pont de Fnideq", "Inondation", "Eau sur la route")
    rid = int(reports.list_reports().iloc[0]["id"])
    reports.request_complement(rid, "Précisez l'emplacement exact")

    at = AppTest.from_file(str(ROOT / "pages" / "Signalement.py"))
    at.run(timeout=60)
    assert not at.exception, at.exception

    _par_libelle(at.text_input, "Référence du signalement").set_value(reference)
    _par_libelle(at.button, "Rechercher").click()
    at.run(timeout=60)
    assert not at.exception, at.exception

    textes = " ".join(str(getattr(e, "value", e)) for e in at.text)
    assert "Message de l'administrateur" in textes
    assert "Précisez l'emplacement exact" in textes

    _par_libelle(at.text_area, "Votre réponse").set_value("Devant l'école, côté mer")
    _par_libelle(at.button, "Envoyer la réponse").click()
    at.run(timeout=60)
    assert not at.exception, at.exception

    succes = " ".join(str(element.value) for element in at.success)
    assert "enregistrée" in succes

    suivi = reports.get_report_by_reference(reference)
    assert suivi is not None
    assert suivi["statut"] == "en attente"

    # Aucune photo, coordonnée ni description n'est exposée lors du suivi.
    assert not at.image


def test_administration_signalement_en_attente(monkeypatch, tmp_path) -> None:
    """Connecté, l'administrateur voit la fiche en attente et ses trois actions."""
    _set_temp_reports(monkeypatch, tmp_path)
    monkeypatch.setenv("METEOGUARD_ADMIN_PASSWORD", "secret")
    import src.database.reports as reports

    reference = reports.submit_report(
        "Pont de Fnideq", "Inondation", "Eau sur la route"
    )

    at = AppTest.from_file(str(ROOT / "pages" / "Administration.py"))
    at.run(timeout=60)
    assert not at.exception, at.exception
    at.session_state["admin_ok"] = True
    at.run(timeout=60)

    assert not at.exception, at.exception
    rid = int(reports.list_reports().iloc[0]["id"])
    cles = {getattr(bouton, "key", None) for bouton in at.button}
    assert {f"valider_{rid}", f"rejeter_{rid}", f"demander_{rid}"} <= cles

    textes = " ".join(str(element.value) for element in at.text)
    assert "Pont de Fnideq" in textes
    assert reference in " ".join(str(element.value) for element in at.markdown)


def test_roadwatch_conserve_ses_cles(monkeypatch, tmp_path) -> None:
    """RoadWatch s'exécute et conserve les clés de widgets existantes."""
    _set_temp_reports(monkeypatch, tmp_path)
    at = AppTest.from_file(str(ROOT / "pages" / "RoadWatch.py"))
    at.run(timeout=300)
    assert not at.exception, at.exception
    attendues = {
        "axe_fermeture",
        "btn_fermer_axe",
        "closed_edges",
        "destination_arrivee",
        "scenario_extreme",
        "village_depart",
    }
    assert attendues <= set(at.session_state.keys())
    assert isinstance(at.session_state["closed_edges"], list)
    assert at.selectbox(key="scenario_extreme").value == "Aucun"


def test_floodmap_conserve_sa_cle_de_source(monkeypatch, tmp_path) -> None:
    """FloodMap s'exécute et garde la clé du choix de source."""
    _set_temp_reports(monkeypatch, tmp_path)
    at = AppTest.from_file(str(ROOT / "pages" / "FloodMap.py"))
    at.run(timeout=60)
    assert not at.exception, at.exception
    assert "source_susceptibilite" in set(at.session_state.keys())
    source = at.segmented_control(key="source_susceptibilite")
    assert source is not None


def test_comprendre_contenu(monkeypatch, tmp_path) -> None:
    """La page Comprendre s'exécute et mentionne le lexique."""
    _set_temp_reports(monkeypatch, tmp_path)
    at = AppTest.from_file(str(ROOT / "pages" / "Comprendre.py"))
    at.run(timeout=60)
    assert not at.exception, at.exception
    textes = " ".join(str(getattr(e, "value", e)) for e in at.markdown)
    assert "Lexique" in textes or "lexique" in textes.lower()


def test_floodmap_couches_remplacees_par_la_carte(monkeypatch, tmp_path) -> None:
    """Les anciens toggles de couches et le radio de fond ont disparu."""
    _set_temp_reports(monkeypatch, tmp_path)
    at = AppTest.from_file(str(ROOT / "pages" / "FloodMap.py"))
    at.run(timeout=60)
    assert not at.exception, at.exception
    cles = set(at.session_state.keys())
    retires = {
        "couche_susceptibilite",
        "couche_risk",
        "couche_villages",
        "couche_events",
        "fond_carte_floodmap",
        "fond_carte_roadwatch",
    }
    assert not (retires & cles)
