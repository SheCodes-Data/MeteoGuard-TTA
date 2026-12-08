"""Sécurité de l'espace administrateur : comparaison du mot de passe et limitation des essais.

La limitation reste **par session** pour ne pas mélanger les compteurs des
visiteurs, mais un contournement par création de nouvelle session est atténué
par un **délai global progressif et plafonné** : après plusieurs blocages
successifs, quelle que soit la session, un délai s'applique à l'ensemble des
tentatives. Ce délai n'est jamais définitif : il expire toujours.

Limites honnêtes de cette solution :

* Le compteur et le délai global vivent en mémoire du processus Streamlit :
  ils disparaissent au redémarrage du serveur et ne sont pas partagés entre
  plusieurs instances (réplicas).
* L'identifiant de session est généré côté client/navigateur ; il ne prouve
  rien sur l'identité du visiteur. Le délai global compense partiellement ce
  risque, mais ne remplace pas une protection au niveau du reverse proxy.
* Ne **jamais** faire confiance à des en-têtes IP non vérifiés
  (``X-Forwarded-For``, ``X-Real-IP``…) : ils sont trivialement usurpables
  par le client. L'adresse IP réelle n'est fiable que si elle est fournie par
  le reverse proxy de l'hébergeur, dans un en-tête que seul ce proxy peut
  écrire (par exemple ``CF-Connecting-IP`` chez Cloudflare, après avoir bloqué
  l'accès direct au conteneur).
* Mettre la limitation au niveau du **reverse proxy / WAF / CDN**
  (rate limiting par IP réelle, détection de brute force, CAPTCHA) plutôt
  qu'en Python applicatif.
* Compléter par un verrouillage du compte (backoff exponentiel côté serveur
  indexé par un identifiant stable, pas par session) et, idéalement, une
  authentification multifacteur pour l'administration.
* Conserver la comparaison en temps constant (``hmac.compare_digest``) pour
  ne pas fuiter la longueur ni le contenu du mot de passe.

La comparaison du mot de passe reste en temps constant.
"""

from __future__ import annotations

import hmac
import math
import threading
import time
from typing import Any

#: Nombre d'échecs consécutifs avant blocage d'une session.
MAX_ESSAIS = 5
#: Durée de base du blocage d'une session, en secondes.
DUREE_BLOCAGE_S = 60
#: Plafond du délai de blocage d'une session, en secondes.
PLAFOND_BLOCAGE_SESSION_S = 3600

#: Durée de base du délai global, en secondes.
DUREE_BLOCAGE_GLOBALE_S = 60
#: Plafond du délai global, en secondes (jamais définitif).
PLAFOND_BLOCAGE_GLOBAL_S = 60
#: Nombre de blocages de sessions avant activation du délai global.
SEUIL_BLOCAGES_GLOBAUX = 2

#: Durée d'inactivité au-delà de laquelle une entrée de session est purgée.
FENETRE_PURGE_SESSIONS_S = 3600

#: Nombre d'échecs globaux avant activation du délai global.
MAX_ESSAIS_GLOBAUX = MAX_ESSAIS * SEUIL_BLOCAGES_GLOBAUX

_verrou = threading.Lock()
#: État par session : {session_id: {echecs, bloque_jusqua, blocages, derniere_activite}}.
_sessions: dict[str, dict[str, Any]] = {}
#: État global : blocages accumulés et délai global en cours.
_blocage_global: dict[str, Any] = {
    "echecs": 0,
    "blocages": 0,
    "bloque_jusqua": 0.0,
    "derniere_activite": 0.0,
}


def _session_id(session_id: str | None) -> str:
    return "default" if session_id is None else str(session_id)


def _maintenant(now: float | None) -> float:
    return time.monotonic() if now is None else float(now)


def _purger_sessions(maintenant: float | None = None) -> None:
    if maintenant is None:
        maintenant = time.monotonic()
    maintenant = float(maintenant)
    """Purge les entrées de session inactives et expirées (appel sous verrou)."""
    a_supprimer: list[str] = []
    for sid, etat in _sessions.items():
        bloque_jusqua = float(etat.get("bloque_jusqua", 0.0))
        derniere_activite = float(etat.get("derniere_activite", maintenant))
        if bloque_jusqua <= maintenant and maintenant - derniere_activite > FENETRE_PURGE_SESSIONS_S:
            a_supprimer.append(sid)
    for sid in a_supprimer:
        _sessions.pop(sid, None)


def _etat(session_id: str | None, maintenant: float | None = None) -> dict[str, Any]:
    sid = _session_id(session_id)
    instant = _maintenant(maintenant) if maintenant is not None else time.monotonic()
    with _verrou:
        _purger_sessions(instant)
        if sid not in _sessions:
            _sessions[sid] = {
                "echecs": 0,
                "bloque_jusqua": 0.0,
                "blocages": 0,
                "derniere_activite": instant,
            }
        etat = _sessions[sid]
        etat["derniere_activite"] = instant
        return etat


def verifier_mot_de_passe(saisie: str, attendu: str) -> bool:
    """Compare deux mots de passe en temps constant, accents compris."""
    return hmac.compare_digest(
        str(saisie).encode("utf-8"), str(attendu).encode("utf-8")
    )


def est_bloque(now: float | None = None, session_id: str | None = None) -> int:
    """Secondes restantes avant la fin du blocage (``0`` si l'accès est libre).

    Prend en compte le blocage de la session et le délai global.
    """
    instant = _maintenant(now)
    etat = _etat(session_id, instant)
    with _verrou:
        reste_session = float(etat.get("bloque_jusqua", 0.0)) - instant
        reste_global = float(_blocage_global.get("bloque_jusqua", 0.0)) - instant
        return max(0, math.ceil(max(reste_session, reste_global)))


def enregistrer_echec(
    now: float | None = None, session_id: str | None = None
) -> None:
    """Compte un échec pour la session ; après ``MAX_ESSAIS`` échecs, bloque.

    Un échec reçu pendant un blocage de session ou pendant le délai global
    est ignoré. Le délai de blocage est progressif et plafonné. Les blocages
    répétés activent un délai global, lui aussi progressif et plafonné.
    """
    instant = _maintenant(now)
    etat = _etat(session_id, instant)
    with _verrou:
        if float(etat.get("bloque_jusqua", 0.0)) > instant:
            return
        if float(_blocage_global.get("bloque_jusqua", 0.0)) > instant:
            return

        etat["echecs"] = int(etat.get("echecs", 0)) + 1
        etat["derniere_activite"] = instant

        if etat["echecs"] < MAX_ESSAIS:
            return

        etat["blocages"] = int(etat.get("blocages", 0)) + 1
        duree_session = min(
            PLAFOND_BLOCAGE_SESSION_S,
            DUREE_BLOCAGE_S * int(etat["blocages"]),
        )
        etat["bloque_jusqua"] = instant + duree_session
        etat["echecs"] = 0

        # Délai global progressif après des blocages répétés.
        derniere_activite_globale = float(
            _blocage_global.get("derniere_activite", 0.0)
        )
        if (
            derniere_activite_globale
            and instant - derniere_activite_globale > FENETRE_PURGE_SESSIONS_S
        ):
            _blocage_global["blocages"] = 0

        _blocage_global["blocages"] = int(_blocage_global.get("blocages", 0)) + 1
        _blocage_global["derniere_activite"] = instant
        if int(_blocage_global["blocages"]) >= SEUIL_BLOCAGES_GLOBAUX:
            duree_globale = min(
                PLAFOND_BLOCAGE_GLOBAL_S,
                DUREE_BLOCAGE_GLOBALE_S * int(_blocage_global["blocages"]),
            )
            nouveau_fin = instant + duree_globale
            if nouveau_fin > float(_blocage_global.get("bloque_jusqua", 0.0)):
                _blocage_global["bloque_jusqua"] = nouveau_fin


def enregistrer_succes(session_id: str | None = None) -> None:
    """Remet le compteur d'échecs de la session à zéro."""
    etat = _etat(session_id)
    with _verrou:
        etat["echecs"] = 0
        etat["bloque_jusqua"] = 0.0


def essais_restants(session_id: str | None = None) -> int:
    """Nombre d'échecs encore tolérés avant blocage, pour la session."""
    instant = time.monotonic()
    etat = _etat(session_id, instant)
    with _verrou:
        if float(_blocage_global.get("bloque_jusqua", 0.0)) > instant:
            return 0
        return max(0, MAX_ESSAIS - int(etat.get("echecs", 0)))


def purger_sessions(now: float | None = None) -> None:
    """Purge les anciennes entrées de ``_sessions``."""
    _purger_sessions(_maintenant(now))


# Alias pour les appelants et tests qui utilisent un nom préfixé.
_purger_sessions_publique = purger_sessions
purger_anciennes_sessions = purger_sessions


def reinitialiser(session_id: str | None = None) -> None:
    """Remet l'état à zéro (toutes les sessions si ``session_id`` est None)."""
    with _verrou:
        if session_id is None:
            _sessions.clear()
            _blocage_global["blocages"] = 0
            _blocage_global["bloque_jusqua"] = 0.0
            _blocage_global["derniere_activite"] = 0.0
        else:
            _sessions.pop(_session_id(session_id), None)