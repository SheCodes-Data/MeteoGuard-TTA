"""Tests de scripts/check_data.py."""

from __future__ import annotations

from pathlib import Path

from scripts.check_data import EtatFichier, main, verifier_donnees


def _etat(etats: list[EtatFichier], chemin: str) -> EtatFichier:
    """Retrouve une ligne par son chemin."""
    return next(etat for etat in etats if etat.chemin == chemin)


def test_verifier_donnees_vide_ne_plante_pas(tmp_path: Path) -> None:
    """Aucun fichier : chaque donnée est absente et son repli est renseigné."""
    etats = verifier_donnees(tmp_path)

    assert {etat.chemin for etat in etats} >= {
        "data/graph.graphml",
        "data/villages.csv",
        "data/flood_events.csv",
        "data/gis/susceptibilite_ml.geojson",
        "data/gis/susceptibilite_ml_provisoire.geojson",
        "data/gis/troncons_risque_jointure.csv",
        "data/gis/points_sensibles_routes.geojson",
        "data/ml/",
    }
    assert all(etat.present is False for etat in etats)
    assert all(etat.taille_octets is None for etat in etats)
    assert all(etat.repli for etat in etats)
    assert "démonstration" in _etat(etats, "data/graph.graphml").repli
    assert "masquée" in _etat(etats, "data/gis/troncons_risque_jointure.csv").repli


def test_verifier_donnees_presentes_et_ml_prioritaire(tmp_path: Path) -> None:
    """Les tailles sont affichées et le modèle ML final supplante le provisoire."""
    gis = tmp_path / "data" / "gis"
    ml = tmp_path / "data" / "ml"
    gis.mkdir(parents=True)
    ml.mkdir(parents=True)
    (tmp_path / "data" / "graph.graphml").write_bytes(b"x" * 2048)
    (gis / "susceptibilite_ml_provisoire.geojson").write_text("{}", encoding="utf-8")
    (gis / "susceptibilite_ml.geojson").write_text("{}{}", encoding="utf-8")
    (ml / "score.tif").write_bytes(b"r" * 1024)

    etats = verifier_donnees(tmp_path)

    graphe = _etat(etats, "data/graph.graphml")
    assert graphe.present is True
    assert graphe.taille_octets == 2048

    final = _etat(etats, "data/gis/susceptibilite_ml.geojson")
    provisoire = _etat(etats, "data/gis/susceptibilite_ml_provisoire.geojson")
    assert final.present is True
    assert "final" in final.usage
    assert "provisoire" in final.repli
    assert provisoire.present is True
    assert "ignoré" in provisoire.usage

    dossier_ml = _etat(etats, "data/ml/")
    assert dossier_ml.present is True
    assert dossier_ml.taille_octets == 1024


def test_verifier_donnees_provisoire_seul(tmp_path: Path) -> None:
    """Sans modèle final, la version provisoire est utilisée et signalée."""
    gis = tmp_path / "data" / "gis"
    gis.mkdir(parents=True)
    (gis / "susceptibilite_ml_provisoire.geojson").write_text("{}", encoding="utf-8")

    etats = verifier_donnees(tmp_path)

    final = _etat(etats, "data/gis/susceptibilite_ml.geojson")
    provisoire = _etat(etats, "data/gis/susceptibilite_ml_provisoire.geojson")
    assert final.present is False
    assert "provisoire" in final.repli
    assert provisoire.present is True
    assert "provisoire" in provisoire.usage


def test_main_affiche_les_replis_sans_erreur(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    """La commande se termine normalement et affiche les fichiers absents."""
    code = main(["--racine", str(tmp_path)])
    sortie = capsys.readouterr().out

    assert code == 0
    assert "ABSENT" in sortie
    assert "data/graph.graphml" in sortie
    assert "Repli" in sortie
