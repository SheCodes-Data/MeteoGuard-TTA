"""Tests de la limitation d'essais et de la comparaison du mot de passe."""

from __future__ import annotations

import time

import pytest

from src import security


@pytest.fixture(autouse=True)
def _etat_propre():
    security.reinitialiser()
    yield
    security.reinitialiser()


def test_mot_de_passe_accentue_ne_leve_pas_d_exception() -> None:
    assert security.verifier_mot_de_passe("Mdp-éàç-2025", "Mdp-éàç-2025") is True
    assert security.verifier_mot_de_passe("Mdp-eac-2025", "Mdp-éàç-2025") is False
    assert security.verifier_mot_de_passe("é", "e") is False


def test_mot_de_passe_ascii() -> None:
    assert security.verifier_mot_de_passe("secret", "secret") is True
    assert security.verifier_mot_de_passe("secret", "autre") is False


def test_quatre_echecs_ne_bloquent_pas() -> None:
    maintenant = time.monotonic()
    for _ in range(security.MAX_ESSAIS - 1):
        security.enregistrer_echec(now=maintenant)
    assert security.est_bloque(now=maintenant) == 0
    assert security.essais_restants() == 1


def test_cinq_echecs_bloquent_puis_liberent_apres_60_s() -> None:
    for _ in range(security.MAX_ESSAIS):
        security.enregistrer_echec(now=100.0)
    assert security.est_bloque(now=100.0) == security.DUREE_BLOCAGE_S
    assert 0 < security.est_bloque(now=130.0) <= 30
    assert security.est_bloque(now=100.0 + security.DUREE_BLOCAGE_S) == 0
    assert security.essais_restants() == security.MAX_ESSAIS


def test_echec_pendant_blocage_ignore() -> None:
    for _ in range(security.MAX_ESSAIS):
        security.enregistrer_echec(now=100.0)
    security.enregistrer_echec(now=110.0)  # ignoré : ne prolonge pas le blocage
    assert security.est_bloque(now=160.0) == 0


def test_succes_remet_le_compteur_a_zero() -> None:
    for _ in range(security.MAX_ESSAIS - 1):
        security.enregistrer_echec(now=100.0)
    security.enregistrer_succes()
    assert security.essais_restants() == security.MAX_ESSAIS
    security.enregistrer_echec(now=101.0)
    assert security.est_bloque(now=101.0) == 0


def test_sessions_independantes() -> None:
    """Les échecs d'une session n'affectent pas les autres."""
    for _ in range(security.MAX_ESSAIS):
        security.enregistrer_echec(now=100.0, session_id="alice")
    assert security.est_bloque(now=100.0, session_id="alice") > 0
    assert security.est_bloque(now=100.0, session_id="bob") == 0
    assert security.essais_restants(session_id="bob") == security.MAX_ESSAIS


def test_delai_progressif() -> None:
    """Le délai de blocage augmente à chaque nouveau blocage."""
    # Premier blocage.
    for _ in range(security.MAX_ESSAIS):
        security.enregistrer_echec(now=100.0, session_id="s")
    premier = security.est_bloque(now=100.0, session_id="s")
    assert premier == security.DUREE_BLOCAGE_S
    # Attendre la libération.
    liberation = 100.0 + security.DUREE_BLOCAGE_S
    # Deuxième blocage après libération.
    for _ in range(security.MAX_ESSAIS):
        security.enregistrer_echec(now=liberation, session_id="s")
    second = security.est_bloque(now=liberation, session_id="s")
    assert second > premier


def test_attaques_repetees_plafonnent_le_delai_global_a_60s() -> None:
    """Des attaques répétées déclenchent le délai global, plafonné à 60 s.

    La limite par session reste intacte (plafond 3600 s) ; seul le délai
    global est plafonné à 60 s pour ne jamais bloquer l'administrateur
    jusqu'à une heure.
    """
    # Deux sessions distinctes bloquées successivement.
    for session in ("attaquant-1", "attaquant-2"):
        for _ in range(security.MAX_ESSAIS):
            security.enregistrer_echec(now=100.0, session_id=session)

    # Le délai global est actif et ne dépasse jamais 60 s.
    assert security.est_bloque(now=100.0) <= security.PLAFOND_BLOCAGE_GLOBAL_S
    assert security.est_bloque(now=100.0) == 60
    # Il expire après 60 s.
    assert security.est_bloque(now=100.0 + security.PLAFOND_BLOCAGE_GLOBAL_S) == 0
    # La limite par session reste intacte.
    assert security.PLAFOND_BLOCAGE_SESSION_S == 3600
    assert security.DUREE_BLOCAGE_S == 60
