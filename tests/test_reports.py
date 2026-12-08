"""Tests de l'adaptateur des signalements citoyens (``src/database/reports.py``).

Le backend ``src/database/database.py`` appartient à LSI 1 : il n'est jamais
modifié. Chaque test redirige seulement ses chemins de module
(``PROJECT_DIR``, ``DB_PATH``, ``PHOTO_DIR``) vers ``tmp_path``, pour que la
base et les photos soient créées dans un dossier temporaire.
"""

from __future__ import annotations

import io
import sqlite3
from pathlib import Path

import pandas as pd
import pytest
from PIL import Image

from src.database import database as backend
from src.database import reports as db
from src.database.reports import (
    MAX_DESCRIPTION,
    MAX_LIEU,
    MESSAGE_ERREUR_LECTURE,
    STATUS_COMPLEMENT,
    STATUS_PENDING,
    STATUS_REJECTED,
    STATUS_VALIDATED,
    reinitialiser_etat_lecture,
    signalements_lecture_en_erreur,
)
from src.demo.reports import merged_flood_events



def _png_valide() -> bytes:
    """PNG réel (Pillow) : le backend le nettoie et le ré-encode."""
    tampon = io.BytesIO()
    Image.new("RGB", (12, 8), (20, 120, 200)).save(tampon, format="PNG")
    return tampon.getvalue()


#: Photo PNG réelle acceptée par le backend.
PNG_VALIDE = _png_valide()


@pytest.fixture()
def signalements(tmp_path, monkeypatch):
    """Redirige le backend vers ``tmp_path`` et vide le cache de l'adaptateur."""
    monkeypatch.setattr(backend, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(
        backend, "DB_PATH", tmp_path / "data" / "processed" / "signalements.db"
    )
    monkeypatch.setattr(
        backend, "PHOTO_DIR", tmp_path / "data" / "uploads" / "signalements"
    )
    backend.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    backend.PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    yield db


def _ids(db_module) -> dict[str, int]:
    """Table de correspondance référence -> identifiant."""
    reports = db_module.list_reports()
    return {str(row.reference): int(row.id) for row in reports.itertuples(index=False)}


def _ligne(db_module, reference: str) -> pd.Series:
    """Ligne de ``list_reports`` correspondant à une référence."""
    reports = db_module.list_reports()
    return reports.loc[reports["reference"] == reference].iloc[0]


# --------------------------------------------------------------------------- #
# Enregistrement
# --------------------------------------------------------------------------- #


def test_submit_sans_position(signalements) -> None:
    """Un signalement sans coordonnées est accepté (position facultative)."""
    reference = signalements.submit_report("Plage de Fnideq", "Inondation", "Eau")

    assert reference is not None and reference.startswith("SG-")
    ligne = _ligne(signalements, reference)
    assert ligne["statut"] == STATUS_PENDING
    assert ligne["type"] == "Inondation"
    assert pd.isna(ligne["lat"]) and pd.isna(ligne["lon"])
    assert ligne["photo"] == ""


def test_submit_avec_position(signalements) -> None:
    """Les coordonnées fournies sont conservées."""
    reference = signalements.submit_report(
        "Route de Tétouan", "Route affectée", "Chaussée fissurée", lat=35.6123, lon=-5.3344
    )

    ligne = _ligne(signalements, reference)
    assert float(ligne["lat"]) == pytest.approx(35.6123)
    assert float(ligne["lon"]) == pytest.approx(-5.3344)


def test_submit_photo_png_valide(signalements) -> None:
    """Une photo PNG acceptée existe sous ``PHOTO_DIR`` et se retrouve."""
    reference = signalements.submit_report(
        "Plage de Fnideq",
        "Inondation",
        "Eau sur la chaussée",
        photo_bytes=PNG_VALIDE,
        photo_name="crue.png",
    )

    assert reference is not None
    ligne = _ligne(signalements, reference)
    assert ligne["photo"]
    chemin = signalements.photo_absolute_path(ligne["photo"])
    assert chemin is not None
    assert chemin.is_file()
    assert chemin.parent == Path(backend.PHOTO_DIR).resolve()
    with Image.open(chemin) as enregistre:
        assert enregistre.size == (12, 8)
    # Le contenu enregistré est le ré-encodage nettoyé, pas l'original.
    assert chemin.read_bytes() != PNG_VALIDE


@pytest.mark.parametrize(
    ("nom", "contenu", "motif"),
    [
        ("crue.txt", PNG_VALIDE, "format"),
        ("crue.png", b"pas une image", "format"),
        ("crue.png", b"", "vide"),
        ("crue.png", PNG_VALIDE + b"\x00" * backend.MAX_PHOTO_SIZE, "5 mo"),
    ],
    ids=["extension_refusee", "signature_invalide", "photo_vide", "photo_trop_lourde"],
)
def test_submit_photo_invalide(
    signalements, nom: str, contenu: bytes, motif: str
) -> None:
    """Une photo refusée lève ``ValueError`` et ne crée aucun signalement."""
    with pytest.raises(ValueError) as erreur:
        signalements.submit_report(
            "Plage de Fnideq",
            "Inondation",
            "Eau",
            photo_bytes=contenu,
            photo_name=nom,
        )

    assert motif in str(erreur.value).casefold()
    assert signalements.list_reports().empty
    assert not any(Path(backend.PHOTO_DIR).iterdir())


def test_submit_photo_non_ecrite(signalements, monkeypatch) -> None:
    """Sans photo écrite par le backend, aucun signalement n'est créé."""
    monkeypatch.setattr(backend, "enregistrer_photo", lambda *args, **kwargs: None)

    reference = signalements.submit_report(
        "Plage de Fnideq",
        "Inondation",
        "Eau",
        photo_bytes=PNG_VALIDE,
        photo_name="crue.png",
    )

    assert reference is None
    assert signalements.list_reports().empty


def test_submit_photo_erreur_technique(signalements, monkeypatch) -> None:
    """Une panne d'écriture de la photo donne un message générique."""

    def echouer(*args, **kwargs):
        raise RuntimeError("disque plein")

    monkeypatch.setattr(backend, "enregistrer_photo", echouer)

    with pytest.raises(ValueError) as erreur:
        signalements.submit_report(
            "Plage de Fnideq",
            "Inondation",
            "Eau",
            photo_bytes=PNG_VALIDE,
            photo_name="crue.png",
        )

    message = str(erreur.value)
    assert "photo" in message.casefold()
    assert "disque" not in message.casefold()
    assert signalements.list_reports().empty


def test_submit_base_indisponible(signalements, monkeypatch) -> None:
    """Une erreur SQLite à l'enregistrement donne un message générique."""

    def echouer(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(backend, "ajouter_signalement", echouer)

    with pytest.raises(ValueError) as erreur:
        signalements.submit_report("Plage de Fnideq", "Inondation", "Eau")

    message = str(erreur.value)
    assert "enregistré" in message.casefold()
    assert "locked" not in message.casefold()
    assert signalements.list_reports().empty


# --------------------------------------------------------------------------- #
# Validation de l'interface
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("champs", "motif"),
    [
        ({"lieu": "   "}, "lieu"),
        ({"description": ""}, "description"),
        ({"type_evt": "Séisme"}, "type"),
        ({"lat": 35.6}, "coordonnées"),
        ({"lon": -5.3}, "coordonnées"),
        ({"lat": 0.0, "lon": 0.0}, "zone"),
        ({"lieu": "x" * (MAX_LIEU + 1)}, "lieu"),
        ({"description": "x" * (MAX_DESCRIPTION + 1)}, "description"),
    ],
    ids=[
        "lieu_vide",
        "description_vide",
        "type_inconnu",
        "latitude_seule",
        "longitude_seule",
        "hors_zone",
        "lieu_trop_long",
        "description_trop_longue",
    ],
)
def test_validation_interface(signalements, champs: dict, motif: str) -> None:
    """Toute saisie invalide lève ``ValueError`` sans rien enregistrer."""
    valeurs = {
        "lieu": "Plage de Fnideq",
        "type_evt": "Inondation",
        "description": "Eau sur la chaussée",
    }
    valeurs.update(champs)

    with pytest.raises(ValueError) as erreur:
        signalements.submit_report(**valeurs)

    assert motif in str(erreur.value).casefold()
    assert signalements.list_reports().empty


# --------------------------------------------------------------------------- #
# Traitement administratif
# --------------------------------------------------------------------------- #


def test_validate_reject_et_complement(signalements) -> None:
    """Chaque action affiche le statut attendu dans ``list_reports``."""
    references = [
        signalements.submit_report(f"Lieu {rang}", "Inondation", "Description")
        for rang in range(3)
    ]
    ids = _ids(signalements)

    assert signalements.validate_report(ids[references[0]])
    assert signalements.reject_report(ids[references[1]], commentaire="Doublon")
    assert signalements.request_complement(ids[references[2]], "Précisez la rue")

    assert _ligne(signalements, references[0])["statut"] == STATUS_VALIDATED
    assert _ligne(signalements, references[1])["statut"] == STATUS_REJECTED
    ligne_complement = _ligne(signalements, references[2])
    assert ligne_complement["statut"] == STATUS_COMPLEMENT
    # Le message de complément est retrouvé dans list_reports.
    assert ligne_complement["complement"] == "Précisez la rue"
    # Il est aussi visible par le suivi public, sans autre donnée.
    suivi = signalements.get_report_by_reference(references[2])
    assert suivi == {
        "reference": references[2],
        "statut": STATUS_COMPLEMENT,
        "complement": "Précisez la rue",
    }


@pytest.mark.parametrize("message", ["", "   "])
def test_request_complement_message_vide(signalements, message: str) -> None:
    """Un complément sans message lève ``ValueError`` et ne change rien."""
    reference = signalements.submit_report("Lieu", "Inondation", "Description")
    rid = _ids(signalements)[reference]

    with pytest.raises(ValueError):
        signalements.request_complement(rid, message)

    assert _ligne(signalements, reference)["statut"] == STATUS_PENDING


def test_validate_admin_vide(signalements) -> None:
    """Un nom d'administrateur vide lève ``ValueError`` sans changer le statut."""
    reference = signalements.submit_report("Lieu", "Inondation", "Description")
    rid = _ids(signalements)[reference]

    with pytest.raises(ValueError) as erreur:
        signalements.validate_report(rid, admin="  ")

    assert "administrateur" in str(erreur.value).casefold()
    assert _ligne(signalements, reference)["statut"] == STATUS_PENDING
    assert signalements.get_report_history(rid) == []


def test_action_sur_signalement_introuvable(signalements) -> None:
    """Traiter un signalement absent lève ``ValueError`` et n'écrit rien."""
    signalements.submit_report("Lieu", "Inondation", "Description")

    with pytest.raises(ValueError) as erreur:
        signalements.reject_report(9999)

    assert "introuvable" in str(erreur.value).casefold()
    assert signalements.get_event_stats()["par_statut"][STATUS_PENDING] == 1


def test_action_base_indisponible(signalements, monkeypatch) -> None:
    """Une erreur SQLite lors d'une action donne un message générique."""
    reference = signalements.submit_report("Lieu", "Inondation", "Description")
    rid = _ids(signalements)[reference]

    def echouer(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(backend, "traiter_signalement", echouer)

    with pytest.raises(ValueError) as erreur:
        signalements.validate_report(rid)

    message = str(erreur.value)
    assert "action" in message.casefold()
    assert "locked" not in message.casefold()
    assert _ligne(signalements, reference)["statut"] == STATUS_PENDING


# --------------------------------------------------------------------------- #
# Statistiques et publication
# --------------------------------------------------------------------------- #


def test_event_stats_forme_unique_sur_base_vide(signalements) -> None:
    """Les quatre statuts sont toujours présents, même sans signalement."""
    statistiques = signalements.get_event_stats()

    assert statistiques["total"] == 0
    assert statistiques["par_statut"] == {
        STATUS_PENDING: 0,
        STATUS_VALIDATED: 0,
        STATUS_REJECTED: 0,
        STATUS_COMPLEMENT: 0,
    }
    assert statistiques["par_type"] == {}


def test_event_stats_compte_les_quatre_statuts(signalements) -> None:
    """Après traitement, chaque statut et chaque type sont comptés."""
    for rang in range(4):
        signalements.submit_report(f"Lieu {rang}", "Inondation", "Description")
    ids = list(_ids(signalements).values())

    assert signalements.validate_report(ids[0])
    assert signalements.reject_report(ids[1])
    assert signalements.request_complement(ids[2], "Précisions")

    statistiques = signalements.get_event_stats()
    assert statistiques["total"] == 4
    assert statistiques["par_statut"] == {
        STATUS_PENDING: 1,
        STATUS_VALIDATED: 1,
        STATUS_REJECTED: 1,
        STATUS_COMPLEMENT: 1,
    }
    assert statistiques["par_type"] == {"Inondation": 4}


def test_confirmed_closures_et_merged_flood_events(signalements, tmp_path) -> None:
    """Seuls les signalements validés et géolocalisés sont publiés."""
    reference_position = signalements.submit_report(
        "Avec position", "Inondation", "Eau", lat=35.7, lon=-5.3
    )
    reference_sans_position = signalements.submit_report(
        "Sans position", "Inondation", "Eau"
    )
    signalements.submit_report(
        "En attente", "Route affectée", "Gravier", lat=35.8, lon=-5.4
    )
    reference_rejetee = signalements.submit_report(
        "Rejeté", "Route affectée", "Gravier", lat=35.5, lon=-5.5
    )
    ids = _ids(signalements)

    assert signalements.validate_report(ids[reference_position])
    assert signalements.validate_report(ids[reference_sans_position])
    assert signalements.reject_report(ids[reference_rejetee])

    closures = signalements.get_confirmed_closures()
    assert set(closures["lieu"]) == {"Avec position", "Sans position"}
    assert set(closures["statut"]) == {STATUS_VALIDATED}

    evenements = merged_flood_events(flood_path=tmp_path / "flood_absent.csv")
    assert set(evenements["lieu"]) == {"Avec position"}
    source = evenements.loc[evenements["lieu"] == "Avec position", "source"].iloc[0]
    assert source == f"Signalement citoyen {reference_position}"
    assert not set(evenements["lieu"]) & {"Sans position", "En attente", "Rejeté"}


def test_get_report_by_reference_sans_donnees_personnelles(signalements) -> None:
    """Le suivi public ne divulgue ni description, ni coordonnées, ni photo."""
    reference = signalements.submit_report(
        "Plage de Fnideq",
        "Inondation",
        "Description privée",
        lat=35.6,
        lon=-5.3,
        photo_bytes=PNG_VALIDE,
        photo_name="crue.png",
    )

    suivi = signalements.get_report_by_reference(reference)
    assert suivi is not None
    assert set(suivi) == {"reference", "statut", "complement"}
    assert suivi["reference"] == reference
    assert suivi["statut"] == STATUS_PENDING
    assert suivi["complement"] == ""

    assert signalements.get_report_by_reference("SG-INCONNUE") is None
    assert signalements.get_report_by_reference("") is None


# --------------------------------------------------------------------------- #
# Photos
# --------------------------------------------------------------------------- #


def test_photo_absolute_path_refuse_hors_dossier(signalements, tmp_path) -> None:
    """Un chemin hors de ``PHOTO_DIR`` n'est jamais renvoyé, même s'il existe."""
    reference = signalements.submit_report(
        "Plage de Fnideq",
        "Inondation",
        "Eau",
        photo_bytes=PNG_VALIDE,
        photo_name="crue.png",
    )
    relatif = _ligne(signalements, reference)["photo"]

    assert signalements.photo_absolute_path(relatif) is not None

    ailleurs = tmp_path / "ailleurs.png"
    ailleurs.write_bytes(PNG_VALIDE)
    assert signalements.photo_absolute_path("../../etc/passwd") is None
    assert signalements.photo_absolute_path(str(ailleurs)) is None
    assert signalements.photo_absolute_path("") is None
    assert signalements.photo_absolute_path(None) is None


# ---------------------------------------------------------------------------
# Lecture : distinction « aucun signalement » / erreur
# ---------------------------------------------------------------------------


def test_lire_tout_distingue_erreur(signalements, monkeypatch) -> None:
    """Une base illisible est signalée, sans être confondue avec « vide »."""
    import src.database.database as backend_mod

    reinitialiser_etat_lecture()
    monkeypatch.setattr(
        backend_mod,
        "lister_signalements_complets",
        lambda: (_ for _ in ()).throw(sqlite3.Error("corrompu")),
    )

    assert signalements.list_reports().empty
    assert signalements.signalements_lecture_en_erreur() is True
    reinitialiser_etat_lecture()


def test_submit_supprime_photo_si_insertion_echoue(signalements, monkeypatch, tmp_path) -> None:
    """Si l'insertion échoue, la photo fraîchement enregistrée est supprimée."""
    import src.database.database as backend_mod

    # Force l'échec de l'insertion.
    monkeypatch.setattr(
        backend_mod,
        "ajouter_signalement",
        lambda *a, **k: (_ for _ in ()).throw(sqlite3.Error("panne")),
    )

    photo_dir = backend_mod.PHOTO_DIR
    avant = set(photo_dir.rglob("*")) if photo_dir.exists() else set()

    with pytest.raises(ValueError):
        signalements.submit_report(
            "Plage de Fnideq", "Inondation", "Eau", photo_bytes=PNG_VALIDE, photo_name="photo.png"
        )

    apres = set(photo_dir.rglob("*")) if photo_dir.exists() else set()
    # Aucun nouveau fichier photo ne doit rester.
    assert apres == avant or all(not p.is_file() for p in (apres - avant))


# ---------------------------------------------------------------------------
# Réponses citoyennes
# ---------------------------------------------------------------------------


def test_ajouter_reponse_citoyen_ok(signalements) -> None:
    reference = signalements.submit_report("Lieu", "Inondation", "Description")
    rid = _ids(signalements)[reference]
    signalements.request_complement(rid, "Précisez la rue")

    assert signalements.ajouter_reponse_citoyen(reference, "Rue principale, devant l'école") is True

    assert _ligne(signalements, reference)["statut"] == STATUS_PENDING
    assert signalements.derniere_reponse(rid) == "Rue principale, devant l'école"


def test_ajouter_reponse_citoyen_refuse_si_pas_a_completer(signalements) -> None:
    reference = signalements.submit_report("Lieu", "Inondation", "Description")
    rid = _ids(signalements)[reference]

    with pytest.raises(ValueError):
        signalements.ajouter_reponse_citoyen(reference, "Texte")

    assert _ligne(signalements, reference)["statut"] == STATUS_PENDING
    assert signalements.derniere_reponse(rid) == ""


def test_ajouter_reponse_citoyen_refuse_texte_trop_long(signalements) -> None:
    reference = signalements.submit_report("Lieu", "Inondation", "Description")
    rid = _ids(signalements)[reference]
    signalements.request_complement(rid, "Précisions")

    with pytest.raises(ValueError):
        signalements.ajouter_reponse_citoyen(reference, "x" * 1001)

    assert _ligne(signalements, reference)["statut"] == STATUS_COMPLEMENT
    assert signalements.derniere_reponse(rid) == ""


def test_ajouter_reponse_citoyen_refuse_reference_inconnue(signalements) -> None:
    signalements.submit_report("Lieu", "Inondation", "Description")

    with pytest.raises(ValueError):
        signalements.ajouter_reponse_citoyen("SG-INCONNUE", "Texte")


def test_ajouter_reponse_citoyen_conserve_donnees_et_historique(signalements) -> None:
    reference = signalements.submit_report(
        "Lieu secret",
        "Inondation",
        "Description privée",
        lat=35.6,
        lon=-5.3,
        photo_bytes=PNG_VALIDE,
        photo_name="crue.png",
    )
    rid = _ids(signalements)[reference]
    signalements.request_complement(rid, "Précisez")

    avant = _ligne(signalements, reference)
    signalements.ajouter_reponse_citoyen(reference, "Réponse citoyenne")

    apres = _ligne(signalements, reference)
    assert apres["lieu"] == avant["lieu"]
    assert apres["description"] == avant["description"]
    assert apres["lat"] == avant["lat"]
    assert apres["lon"] == avant["lon"]
    assert apres["photo"] == avant["photo"]

    suivi = signalements.get_report_by_reference(reference)
    assert set(suivi) == {"reference", "statut", "complement"}
    assert suivi["statut"] == STATUS_PENDING
    assert "Réponse citoyenne" not in suivi.values()


def test_migration_base_existante_reponses_citoyen(signalements, monkeypatch) -> None:
    import src.database.database as backend_mod

    reference = signalements.submit_report("Lieu", "Inondation", "Description")
    rid = _ids(signalements)[reference]

    # Simule une base créée avant l'ajout de reponses_citoyen.
    connexion = __import__("sqlite3").connect(backend_mod.DB_PATH)
    connexion.execute("DROP TABLE IF EXISTS reponses_citoyen")
    connexion.commit()
    connexion.close()

    signalements._ensure_db()

    connexion = __import__("sqlite3").connect(backend_mod.DB_PATH)
    tables = {
        row[0]
        for row in connexion.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    connexion.close()

    assert "reponses_citoyen" in tables
    assert not signalements.list_reports().empty
    assert _ligne(signalements, reference)["reference"] == reference
