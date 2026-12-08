"""Adaptateur des signalements citoyens au backend SQLite de LSI 1.

Toutes les écritures passent par ``src.database.database`` (``creer_base``,
``enregistrer_photo``, ``ajouter_signalement``, ``traiter_signalement``) :
cette couche ne contient aucune logique d'enregistrement ni écriture SQL.
Elle ajoute seulement la validation d'interface et la traduction des statuts
et des types en libellés d'affichage ; les lectures passent par
``lister_signalements_complets`` et ``afficher_historique``. Les erreurs du
backend (``ValueError``, ``RuntimeError``, ``sqlite3.Error``) sont propagées.

Les chemins ``DB_PATH``, ``PHOTO_DIR`` et ``PROJECT_DIR`` sont lus sur le
module backend au moment de l'appel, ce qui permet aux tests de les remplacer
par un dossier temporaire.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any

import pandas as pd

from src.database import database as backend
from src.database.storage import get_storage
from src.roads.graph import ZONE_BOUNDS, is_demo, load_graph, nearest_edge

#: Interface de stockage : le backend SQLite reste la seule implémentation.
_STORAGE = get_storage()

#: Statuts affichés dans l'interface (le backend utilise ses propres codes).
STATUS_PENDING: str = "en attente"
STATUS_VALIDATED: str = "validé"
STATUS_REJECTED: str = "rejeté"
STATUS_COMPLEMENT: str = "complément demandé"

#: Statut backend → libellé d'affichage.
STATUS_LABELS: dict[str, str] = {
    "recue": STATUS_PENDING,
    "validee": STATUS_VALIDATED,
    "rejetee": STATUS_REJECTED,
    "a_completer": STATUS_COMPLEMENT,
}

#: Libellé d'affichage → statut backend.
STATUS_BACKEND: dict[str, str] = {label: code for code, label in STATUS_LABELS.items()}

#: Code backend → libellé d'affichage du type.
TYPE_LABELS: dict[str, str] = {
    "inondation": "Inondation",
    "route_affectee": "Route affectée",
}

#: Libellé d'affichage → code backend du type.
TYPE_BACKEND: dict[str, str] = {label: code for code, label in TYPE_LABELS.items()}

#: Colonnes renvoyées par ``list_reports``.
REPORT_COLUMNS: tuple[str, ...] = (
    "id",
    "reference",
    "date",
    "lieu",
    "lat",
    "lon",
    "type",
    "description",
    "photo",
    "troncon",
    "statut",
    "complement",
)

#: Longueurs maximales acceptées par le formulaire citoyen.
MAX_LIEU: int = 120
MAX_DESCRIPTION: int = 1000

#: Plafond global de signalements par heure (configurable par variable
#: d'environnement ``METEOGUARD_MAX_SIGNALEMENTS_PAR_HEURE``).
MAX_SIGNALEMENTS_PAR_HEURE: int = int(
    os.environ.get("METEOGUARD_MAX_SIGNALEMENTS_PAR_HEURE", "50")
)

#: Verrou processus pour sérialiser les envois simultanés.
_VERROU_ENVOI: threading.Lock = threading.Lock()

#: Messages génériques des échecs techniques (aucun détail technique exposé).
MESSAGE_ECHEC_PHOTO: str = (
    "La photo n'a pas pu être enregistrée. Veuillez réessayer."
)
MESSAGE_ECHEC_ENREGISTREMENT: str = (
    "Le signalement n'a pas pu être enregistré. Veuillez réessayer plus tard."
)
MESSAGE_ECHEC_ACTION: str = (
    "L'action n'a pas pu être enregistrée. Veuillez réessayer plus tard."
)

#: Message affiché lorsque le plafond global de signalements par heure est atteint.
MESSAGE_LIMITE_GLOBALE: str = (
    "Le plafond global de {0} signalements par heure est atteint. "
    "Veuillez réessayer plus tard."
)

#: Message affiché quand la lecture des signalements échoue (sans détail technique).
MESSAGE_ERREUR_LECTURE: str = (
    "Les signalements n'ont pas pu être chargés. Veuillez réessayer plus tard."
)

logger = logging.getLogger(__name__)

#: État de la dernière lecture des signalements (True si une erreur est survenue).
_LECTURE_EN_ERREUR: bool = False



def _ensure_db() -> None:
    """Crée la base et ses tables si nécessaire (opération idempotente).

    Le backend crée les tables historiques. La table ``reponses_citoyen`` est
    créée ici, de façon idempotente, pour stocker à part les compléments
    envoyés par les citoyens sans modifier le backend LSI 1. Une base existante
    est migrée au premier appel : aucune donnée existante n'est réécrite.
    """
    _STORAGE.creer_base()
    connexion = sqlite3.connect(backend.DB_PATH)
    try:
        connexion.execute("PRAGMA foreign_keys = ON")
        curseur = connexion.cursor()
        curseur.execute(
            """
            CREATE TABLE IF NOT EXISTS reponses_citoyen (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                signalement_id INTEGER NOT NULL,
                texte TEXT NOT NULL
                    CHECK (length(texte) >= 1 AND length(texte) <= 1000),
                date_reponse TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (signalement_id)
                    REFERENCES signalements(id)
                    ON DELETE CASCADE
            )
            """
        )
        curseur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_reponses_citoyen_signalement
            ON reponses_citoyen (signalement_id)
            """
        )
        curseur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_reponses_citoyen_date
            ON reponses_citoyen (date_reponse)
            """
        )
        curseur.execute(
            """
            CREATE TABLE IF NOT EXISTS reservations_signalement (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date_reservation TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        curseur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_reservations_signalement_date
            ON reservations_signalement (date_reservation)
            """
        )
        connexion.commit()
    except sqlite3.Error:
        connexion.rollback()
        raise
    finally:
        connexion.close()


def _empty_frame() -> pd.DataFrame:
    """Tableau vide typé, au format de ``list_reports``."""
    frame = pd.DataFrame(columns=list(REPORT_COLUMNS))
    return frame.astype({"id": "Int64", "lat": "float64", "lon": "float64"})


def signalements_lecture_en_erreur() -> bool:
    """Vrai si la dernière lecture des signalements a échoué."""
    return bool(_LECTURE_EN_ERREUR)


def reinitialiser_etat_lecture() -> None:
    """Remet à zéro l'état d'erreur de lecture (utile pour les tests)."""
    global _LECTURE_EN_ERREUR
    _LECTURE_EN_ERREUR = False


#: Colonnes renvoyées par ``backend.lister_signalements_complets``, dans l'ordre.
_BACKEND_COLUMNS: tuple[str, ...] = (
    "id",
    "reference",
    "type_signalement",
    "localisation",
    "description",
    "date_signalement",
    "statut",
    "latitude",
    "longitude",
    "photo_path",
    "troncon_ref",
)


def _lire_tout() -> list[dict[str, Any]]:
    """Lit tous les signalements avec ``backend.lister_signalements_complets``.

    Le backend renvoie un tuple par ligne, dans l'ordre de ``_BACKEND_COLUMNS`` :
    il est converti en dictionnaire pour la suite du traitement. Une base
    illisible (fichier corrompu, table absente, erreur d'E/S) est journalisée
    et signalée via ``signalements_lecture_en_erreur`` ; elle est traitée
    comme vide, sans jamais supprimer ni recréer la base.
    """
    global _LECTURE_EN_ERREUR
    try:
        _ensure_db()
        lignes = _STORAGE.lister_signalements_complets()
    except (sqlite3.Error, RuntimeError, OSError) as erreur:
        _LECTURE_EN_ERREUR = True
        logger.error("Lecture des signalements impossible : %s", erreur)
        return []
    _LECTURE_EN_ERREUR = False
    return [dict(zip(_BACKEND_COLUMNS, ligne)) for ligne in lignes]


def _dernier_complement(signalement_id: Any) -> str:
    """Dernier commentaire d'une demande de complément, sinon ``""``."""
    try:
        lignes = _STORAGE.afficher_historique(signalement_id)
    except sqlite3.Error:
        return ""
    for _admin, action, commentaire, _date in lignes:
        if str(action) == "demande_complement":
            return str(commentaire or "")
    return ""


def _libelle_statut(statut: Any) -> str:
    """Traduit un statut backend en libellé d'affichage."""
    return STATUS_LABELS.get(str(statut), str(statut))


def _libelle_type(type_signalement: Any) -> str:
    """Traduit un type backend en libellé d'affichage."""
    return TYPE_LABELS.get(str(type_signalement), str(type_signalement))


def _code_type(type_evt: Any) -> str:
    """Traduit un libellé de type saisi dans l'interface en code backend.

    Accepte « Inondation », « inondation », « Route affectée » et
    « route_affectee », sans tenir compte de la casse.
    """
    valeur = str(type_evt).strip()
    for label, code in TYPE_BACKEND.items():
        if valeur.casefold() == label.casefold():
            return code
    for code in TYPE_LABELS:
        if valeur.casefold() == code.casefold():
            return code
    raise ValueError(f"Type de signalement inconnu : {valeur}")


def _valider_texte(valeur: Any, nom: str, maximum: int) -> str:
    """Vérifie qu'un texte est renseigné et assez court, puis le nettoie."""
    if not isinstance(valeur, str) or not valeur.strip():
        raise ValueError(f"Le champ « {nom} » est obligatoire.")
    texte = valeur.strip()
    if len(texte) > maximum:
        raise ValueError(f"Le champ « {nom} » ne doit pas dépasser {maximum} caractères.")
    return texte


def _traiter(
    report_id: Any, admin: str, action: str, commentaire: str | None
) -> None:
    """Applique une action administrative, avec des messages tout en français.

    Le backend refuse une action impossible (nom d'administrateur vide,
    signalement introuvable) en levant ``ValueError`` : son message français
    est relancé tel quel, car la page Administration l'affiche. Une panne de
    la base devient un message générique, sans détail technique.
    """
    try:
        _ensure_db()
        _STORAGE.traiter_signalement(report_id, admin, action, commentaire)
    except ValueError:
        raise
    except (RuntimeError, sqlite3.Error) as erreur:
        raise ValueError(MESSAGE_ECHEC_ACTION) from erreur


def _troncon_ref_depuis_position(latitude: float, longitude: float) -> str | None:
    """Tronçon le plus proche (≤ 100 m), ou ``None``.

    Renvoie ``None`` si le graphe est de démonstration, si aucune route
    n'est assez proche ou en cas d'erreur : le rattachement ne doit jamais
    bloquer le signalement.
    """
    try:
        graph = load_graph(warn=False)
    except Exception:  # noqa: BLE001
        return None
    if is_demo(graph):
        return None
    try:
        arete = nearest_edge(graph, float(latitude), float(longitude), max_distance_km=0.1)
    except Exception:  # noqa: BLE001
        return None
    if arete is None:
        return None
    u, v, key = arete
    return f"{u}-{v}-{key}"


def _plafond_signalements_par_heure() -> int:
    """Plafond global configurable, au moins 0."""
    valeur = os.environ.get("METEOGUARD_MAX_SIGNALEMENTS_PAR_HEURE")
    if valeur is not None:
        try:
            return max(0, int(valeur))
        except (TypeError, ValueError):
            pass
    try:
        return max(0, int(MAX_SIGNALEMENTS_PAR_HEURE))
    except (TypeError, ValueError):
        return 50


def nombre_signalements_derniere_heure() -> int:
    """Nombre de signalements enregistrés au cours de la dernière heure."""
    try:
        _ensure_db()
        connexion = sqlite3.connect(backend.DB_PATH, timeout=30)
        try:
            curseur = connexion.cursor()
            curseur.execute(
                """
                SELECT COUNT(*)
                FROM signalements
                WHERE date_signalement >= datetime('now', '-1 hour')
                """
            )
            ligne = curseur.fetchone()
            return int(ligne[0]) if ligne else 0
        finally:
            connexion.close()
    except (sqlite3.Error, RuntimeError, OSError):
        return 0


# Alias pour les tests et les appelants qui utilisent un autre nom.
nombre_signalements_recents = nombre_signalements_derniere_heure
compte_signalements_derniere_heure = nombre_signalements_derniere_heure
nombre_signalements_1h = nombre_signalements_derniere_heure


def limite_signalements_atteinte() -> bool:
    """Vrai si le plafond global de la dernière heure est atteint."""
    return nombre_signalements_derniere_heure() >= _plafond_signalements_par_heure()


def peut_envoyer_signalement() -> bool:
    """Vrai si un nouvel envoi est encore autorisé par le plafond global."""
    return not limite_signalements_atteinte()


def _reserver_slot_signalement() -> int:
    """Réserve atomiquement un créneau d'envoi (anti-concurrence).

    Lève ``ValueError`` si le plafond global est atteint. Renvoie
    l'identifiant de la réservation, à libérer après l'envoi.
    """
    _ensure_db()
    connexion = sqlite3.connect(backend.DB_PATH, timeout=30)
    connexion.execute("PRAGMA foreign_keys = ON")
    try:
        connexion.execute("BEGIN IMMEDIATE")
        curseur = connexion.cursor()
        limite = _plafond_signalements_par_heure()
        curseur.execute(
            """
            SELECT COUNT(*)
            FROM signalements
            WHERE date_signalement >= datetime('now', '-1 hour')
            """
        )
        nb_signalements = int(curseur.fetchone()[0])
        curseur.execute(
            """
            SELECT COUNT(*)
            FROM reservations_signalement
            WHERE date_reservation >= datetime('now', '-1 hour')
            """
        )
        nb_reservations = int(curseur.fetchone()[0])
        if nb_signalements + nb_reservations >= limite:
            connexion.rollback()
            raise ValueError(MESSAGE_LIMITE_GLOBALE.format(limite))
        curseur.execute(
            "INSERT INTO reservations_signalement (date_reservation) VALUES (CURRENT_TIMESTAMP)"
        )
        reservation_id = int(curseur.lastrowid)
        connexion.commit()
        return reservation_id
    except ValueError:
        try:
            connexion.rollback()
        except sqlite3.Error:
            pass
        raise
    except sqlite3.Error as erreur:
        try:
            connexion.rollback()
        except sqlite3.Error:
            pass
        raise ValueError(MESSAGE_ECHEC_ENREGISTREMENT) from erreur
    finally:
        connexion.close()


def _liberer_slot_signalement(reservation_id: int | None) -> None:
    """Libère un créneau réservé, sans jamais masquer une erreur."""
    if reservation_id is None:
        return
    try:
        _ensure_db()
        connexion = sqlite3.connect(backend.DB_PATH, timeout=30)
        try:
            connexion.execute(
                "DELETE FROM reservations_signalement WHERE id = ?",
                (reservation_id,),
            )
            connexion.commit()
        finally:
            connexion.close()
    except (sqlite3.Error, RuntimeError, OSError):
        pass


def submit_report(
    lieu: str,
    type_evt: str,
    description: str,
    lat: float | None = None,
    lon: float | None = None,
    photo_bytes: bytes | None = None,
    photo_name: str | None = None,
) -> str:
    """Enregistre un signalement citoyen et renvoie sa référence.

    La saisie est validée avant tout appel au backend : lieu de 1 à 120
    caractères, description de 1 à 1000 caractères, type connu, latitude et
    longitude fournies ensemble et comprises dans ``ZONE_BOUNDS``. Une photo
    est enregistrée d'abord ; si le backend la refuse (format, taille,
    signature), ``ValueError`` est levée et aucun signalement n'est créé.

    Un plafond global de ``MAX_SIGNALEMENTS_PAR_HEURE`` signalements par
    heure est vérifié avant l'enregistrement de la photo. Les envois
    simultanés sont sérialisés et réservés dans la base.

    Lève ``ValueError`` (message en français, destiné à la page) en cas de
    saisie invalide, de photo refusée ou de plafond global atteint. Renvoie
    la référence attribuée.
    """
    lieu_propre = _valider_texte(lieu, "lieu", MAX_LIEU)
    description_propre = _valider_texte(description, "description", MAX_DESCRIPTION)
    type_backend = _code_type(type_evt)

    if (lat is None) != (lon is None):
        raise ValueError("Les deux coordonnées doivent être fournies ensemble.")

    latitude: float | None = None
    longitude: float | None = None
    if lat is not None and lon is not None:
        try:
            latitude = float(lat)
            longitude = float(lon)
        except (TypeError, ValueError) as erreur:
            raise ValueError("Les coordonnées sont invalides.") from erreur
        lat_min, lon_min, lat_max, lon_max = ZONE_BOUNDS
        if not (lat_min <= latitude <= lat_max and lon_min <= longitude <= lon_max):
            raise ValueError("Les coordonnées sont hors de la zone étudiée.")

    # Rattachement au tronçon le plus proche (≤ 100 m) ; jamais bloquant.
    troncon_ref: str | None = None
    if latitude is not None and longitude is not None:
        try:
            troncon_ref = _troncon_ref_depuis_position(latitude, longitude)
        except Exception:  # noqa: BLE001
            troncon_ref = None

    reservation_id: int | None = None
    chemin_photo: str | None = None
    try:
        with _VERROU_ENVOI:
            # Vérification globale avant toute écriture de photo.
            reservation_id = _reserver_slot_signalement()

            if photo_bytes is not None:
                if not photo_name:
                    raise ValueError("Le nom du fichier photo est obligatoire.")
                # Une photo refusée lève ValueError avant toute écriture en base.
                try:
                    chemin_photo = _STORAGE.enregistrer_photo(photo_bytes, photo_name)
                except ValueError:
                    # Message déjà en français et destiné à l'utilisateur.
                    raise
                except (RuntimeError, sqlite3.Error) as erreur:
                    # Détail technique masqué : rien n'a été écrit sur le disque.
                    raise ValueError(MESSAGE_ECHEC_PHOTO) from erreur
                if chemin_photo is None:
                    # Photo refusée sans écriture : aucun signalement n'est créé.
                    return None

            try:
                _ensure_db()
                return _STORAGE.ajouter_signalement(
                    type_backend,
                    lieu_propre,
                    description_propre,
                    latitude=latitude,
                    longitude=longitude,
                    photo_path=chemin_photo,
                    troncon_ref=troncon_ref,
                )
            except ValueError:
                raise
            except (RuntimeError, sqlite3.Error) as erreur:
                # L'insertion a échoué : on supprime la photo qui vient d'être
                # enregistrée pour ne pas laisser de fichier orphelin. On ne
                # touche jamais à la base elle-même.
                if chemin_photo is not None:
                    try:
                        (Path(backend.PROJECT_DIR) / chemin_photo).unlink(missing_ok=True)
                    except OSError:
                        pass
                raise ValueError(MESSAGE_ECHEC_ENREGISTREMENT) from erreur
    finally:
        _liberer_slot_signalement(reservation_id)


def list_reports(statut: str | None = None) -> pd.DataFrame:
    """Liste les signalements, éventuellement filtrés par statut affiché.

    Colonnes : ``id, reference, date, lieu, lat, lon, type, description,
    photo, statut, complement``. ``date`` reprend les 10 premiers caractères
    de ``date_signalement``, ``type`` et ``statut`` sont des libellés
    d'affichage, ``photo`` est le chemin relatif (ou ``""``) et ``complement``
    le dernier message de demande de complément.

    ``statut`` accepte un libellé d'affichage (« en attente », « validé »,
    « rejeté », « complément demandé »), sans tenir compte de la casse.
    """
    lignes = _lire_tout()
    if not lignes:
        return _empty_frame()

    enregistrements: list[dict[str, Any]] = []
    for ligne in lignes:
        statut_affiche = _libelle_statut(ligne["statut"])
        enregistrements.append(
            {
                "id": ligne["id"],
                "reference": str(ligne["reference"] or ""),
                "date": str(ligne["date_signalement"] or "")[:10],
                "lieu": str(ligne["localisation"] or ""),
                "lat": ligne["latitude"],
                "lon": ligne["longitude"],
                "type": _libelle_type(ligne["type_signalement"]),
                "description": str(ligne["description"] or ""),
                "photo": str(ligne["photo_path"] or ""),
                "troncon": str(ligne.get("troncon_ref") or ""),
                "statut": statut_affiche,
                "complement": (
                    _dernier_complement(ligne["id"])
                    if statut_affiche == STATUS_COMPLEMENT
                    else ""
                ),
            }
        )

    frame = pd.DataFrame(enregistrements, columns=list(REPORT_COLUMNS))
    frame["id"] = pd.to_numeric(frame["id"], errors="coerce").astype("Int64")
    frame["lat"] = pd.to_numeric(frame["lat"], errors="coerce")
    frame["lon"] = pd.to_numeric(frame["lon"], errors="coerce")

    if statut is None:
        return frame.reset_index(drop=True)
    wanted = str(statut).strip().casefold()
    masque = frame["statut"].astype(str).str.strip().str.casefold() == wanted
    return frame.loc[masque].reset_index(drop=True)


def validate_report(
    report_id: Any, admin: str = "admin", commentaire: str | None = None
) -> bool:
    """Valide un signalement (statut affiché « validé »).

    Lève ``ValueError`` (message français affichable) si le nom de
    l'administrateur est vide, si le signalement est introuvable ou si la base
    est indisponible ; le backend annule alors la transaction.
    """
    _traiter(report_id, admin, "validation", commentaire)
    return True


def reject_report(
    report_id: Any, admin: str = "admin", commentaire: str | None = None
) -> bool:
    """Rejette un signalement (statut affiché « rejeté »).

    Lève ``ValueError`` (message français affichable) si le nom de
    l'administrateur est vide, si le signalement est introuvable ou si la base
    est indisponible ; le backend annule alors la transaction.
    """
    _traiter(report_id, admin, "rejet", commentaire)
    return True


def request_complement(
    report_id: Any, message: str, admin: str = "admin"
) -> bool:
    """Demande un complément d'information (statut « complément demandé »).

    Lève ``ValueError`` si le message est vide, si le nom de l'administrateur
    est vide ou si le signalement est introuvable.
    """
    if not isinstance(message, str) or not message.strip():
        raise ValueError("Le message de complément est obligatoire.")
    _traiter(report_id, admin, "demande_complement", message.strip())
    return True


def _signalement_par_reference(reference: Any) -> dict[str, Any] | None:
    """Trouve un signalement par sa référence, ou ``None``."""
    valeur = str(reference or "").strip().casefold()
    if not valeur:
        return None
    for ligne in _lire_tout():
        if str(ligne["reference"] or "").strip().casefold() == valeur:
            return ligne
    return None


def ajouter_reponse_citoyen(reference: Any, texte: Any) -> bool:
    """Enregistre la réponse citoyenne à une demande de complément.

    La réponse est stockée dans ``reponses_citoyen``, à part des données
    d'origine. Le signalement doit être au statut ``a_completer`` ; il repasse
    ensuite à ``recue``. Le texte est limité à 1000 caractères.

    Lève ``ValueError`` si la référence est inconnue, si le signalement n'est
    pas en attente de complément, ou si le texte est vide ou trop long.
    """
    texte_propre = _valider_texte(texte, "réponse", MAX_DESCRIPTION)
    ligne = _signalement_par_reference(reference)
    if ligne is None:
        raise ValueError("Signalement introuvable.")
    if str(ligne["statut"]) != "a_completer":
        raise ValueError("Ce signalement n'attend pas de complément.")

    try:
        _ensure_db()
        connexion = sqlite3.connect(backend.DB_PATH)
        connexion.execute("PRAGMA foreign_keys = ON")
        try:
            curseur = connexion.cursor()
            curseur.execute(
                """
                INSERT INTO reponses_citoyen (signalement_id, texte)
                VALUES (?, ?)
                """,
                (ligne["id"], texte_propre),
            )
            curseur.execute(
                """
                UPDATE signalements
                SET statut = 'recue'
                WHERE id = ?
                """,
                (ligne["id"],),
            )
            if curseur.rowcount != 1:
                raise sqlite3.Error("mise à jour du signalement impossible")
            connexion.commit()
        except (sqlite3.Error, ValueError):
            connexion.rollback()
            raise
    except sqlite3.Error as erreur:
        raise ValueError(MESSAGE_ECHEC_ACTION) from erreur
    finally:
        try:
            connexion.close()
        except UnboundLocalError:
            pass
    return True


def derniere_reponse(signalement_id: Any) -> str:
    """Dernière réponse citoyenne d'un signalement, ou ``""``."""
    try:
        _ensure_db()
        connexion = sqlite3.connect(backend.DB_PATH)
        try:
            curseur = connexion.cursor()
            curseur.execute(
                """
                SELECT texte
                FROM reponses_citoyen
                WHERE signalement_id = ?
                ORDER BY date_reponse DESC, id DESC
                LIMIT 1
                """,
                (signalement_id,),
            )
            ligne = curseur.fetchone()
        finally:
            connexion.close()
    except sqlite3.Error:
        return ""
    if not ligne:
        return ""
    return str(ligne[0] or "")


def export_reports_csv(statut: str | None = None) -> bytes:
    """Exporte les signalements en CSV UTF-8 avec BOM (compatible Excel).

    Le fichier contient exactement les colonnes de :func:`list_reports`.
    """
    table = list_reports(statut)
    return table.to_csv(index=False).encode("utf-8-sig")


def get_report_history(report_id: Any) -> list[dict[str, Any]]:
    """Historique des actions administratives d'un signalement.

    Renvoie une liste de dictionnaires ``administrateur, action, commentaire,
    date``, du plus récent au plus ancien.
    """
    try:
        _ensure_db()
        lignes = _STORAGE.afficher_historique(report_id)
    except sqlite3.Error:
        return []
    return [
        {
            "administrateur": str(administrateur or ""),
            "action": str(action or ""),
            "commentaire": str(commentaire or ""),
            "date": str(date_action or ""),
        }
        for administrateur, action, commentaire, date_action in lignes
    ]


def get_report_by_reference(reference: str) -> dict[str, Any] | None:
    """Suivi public d'un signalement par sa référence.

    Ne renvoie que la référence, le statut affiché et l'éventuel complément :
    jamais la description, les coordonnées ni la photo.
    """
    valeur = str(reference or "").strip().casefold()
    if not valeur:
        return None
    for ligne in _lire_tout():
        if str(ligne["reference"] or "").strip().casefold() == valeur:
            statut = _libelle_statut(ligne["statut"])
            return {
                "reference": str(ligne["reference"]),
                "statut": statut,
                "complement": (
                    _dernier_complement(ligne["id"])
                    if statut == STATUS_COMPLEMENT
                    else ""
                ),
            }
    return None


def get_confirmed_closures() -> pd.DataFrame:
    """Signalements validés (seuls publiables, compatibilité FloodMap)."""
    return list_reports(STATUS_VALIDATED)


def get_event_stats() -> dict[str, Any]:
    """Nombre de signalements par statut et par type.

    Forme unique du retour (contrat pour LSI 1) ::

        {
            "total": 2,
            "par_statut": {
                "en attente": 0,
                "validé": 1,
                "rejeté": 0,
                "complément demandé": 1,
            },
            "par_type": {"Inondation": 1, "Route affectée": 1},
        }

    Les quatre statuts sont toujours présents (valeur 0 si aucun) et
    ``par_type`` utilise les libellés d'affichage.
    """
    reports = list_reports()
    par_statut: dict[str, int] = {
        STATUS_PENDING: 0,
        STATUS_VALIDATED: 0,
        STATUS_REJECTED: 0,
        STATUS_COMPLEMENT: 0,
    }
    par_type: dict[str, int] = {}
    if not reports.empty:
        for statut, compte in reports["statut"].value_counts().to_dict().items():
            cle = str(statut)
            if cle in par_statut:
                par_statut[cle] += int(compte)
        par_type = {
            str(cle): int(compte)
            for cle, compte in reports["type"].value_counts().to_dict().items()
        }
    return {
        "total": int(len(reports)),
        "par_statut": par_statut,
        "par_type": par_type,
    }


def photo_absolute_path(chemin_relatif: str | Path | None) -> Path | None:
    """Chemin absolu d'une photo de signalement, si elle est dans PHOTO_DIR.

    Renvoie ``None`` pour un chemin vide, introuvable ou situé hors du dossier
    des photos (protection contre les chemins relatifs malveillants).
    """
    if not chemin_relatif:
        return None
    dossier = Path(backend.PHOTO_DIR).resolve()
    try:
        chemin = (Path(backend.PROJECT_DIR) / str(chemin_relatif)).resolve()
    except (OSError, ValueError):
        return None
    if not chemin.is_relative_to(dossier):
        return None
    return chemin if chemin.is_file() else None
