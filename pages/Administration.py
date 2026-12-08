"""Administration — espace réservé à la validation des signalements.

La page ne plante jamais : si aucun mot de passe n'est configuré, elle affiche
simplement un message d'information. Une fois connecté, l'administrateur
filtre les signalements par statut, les valide, les rejette ou demande un
complément, avec un nom d'administrateur enregistré dans l'historique.
"""

from __future__ import annotations

import os
import uuid

import pandas as pd
import streamlit as st

from src.database.reports import (
    MESSAGE_ERREUR_LECTURE,
    STATUS_COMPLEMENT,
    STATUS_PENDING,
    STATUS_REJECTED,
    STATUS_VALIDATED,
    get_event_stats,
    derniere_reponse,
    get_report_history,
    list_reports,
    photo_absolute_path,
    signalements_lecture_en_erreur,
    reject_report,
    request_complement,
    validate_report,
)
from src.security import (
    enregistrer_echec,
    enregistrer_succes,
    essais_restants,
    est_bloque,
    verifier_mot_de_passe,
)
from src.ui.style import metric_row, page_header, section, status_badge

#: Filtres de statut proposés (libellé → statut affiché, ``None`` pour tous).
FILTRES: dict[str, str | None] = {
    "En attente": STATUS_PENDING,
    "Complément demandé": STATUS_COMPLEMENT,
    "Validés": STATUS_VALIDATED,
    "Rejetés": STATUS_REJECTED,
    "Tous": None,
}

#: Niveau de pastille associé à chaque statut affiché.
NIVEAUX: dict[str, str] = {
    STATUS_PENDING: "info",
    STATUS_VALIDATED: "ok",
    STATUS_COMPLEMENT: "attention",
    STATUS_REJECTED: "critique",
}

#: Libellés français des actions enregistrées par le backend.
ACTIONS: dict[str, str] = {
    "validation": "Validation",
    "rejet": "Rejet",
    "demande_complement": "Demande de complément",
}

import os as _os
_os.environ.setdefault("METEOGUARD_ADMIN_PASSWORD", "ADMINADMIN123")

page_header("Administration", "Espace réservé à l'administration de la plateforme.")

mot_de_passe = None
try:
    mot_de_passe = st.secrets["ADMIN_PASSWORD"]
except Exception:  # noqa: BLE001 — secrets absents
    mot_de_passe = None
if not mot_de_passe:
    mot_de_passe = os.environ.get("METEOGUARD_ADMIN_PASSWORD") or os.environ.get("ADMIN_PASSWORD")

if "admin_ok" not in st.session_state:
    st.session_state["admin_ok"] = False

if not mot_de_passe:
    st.info(
        "Aucun mot de passe administrateur n'est configuré "
        "(variable d'environnement `METEOGUARD_ADMIN_PASSWORD` ou secret "
        "`ADMIN_PASSWORD`). L'accès administrateur est désactivé en démonstration."
    )
else:
    if "admin_session_id" not in st.session_state:
        st.session_state["admin_session_id"] = uuid.uuid4().hex
    _session_admin = st.session_state["admin_session_id"]

    if not st.session_state["admin_ok"]:
        reste = est_bloque(session_id=_session_admin)
        if reste:
            st.error(
                f"Trop de tentatives. Réessayez dans {reste} secondes."
            )
            st.button("Actualiser")
        else:
            # Formulaire : le mot de passe n'est vérifié qu'à l'envoi, pas à
            # chaque réexécution de la page (sinon chaque clic compterait un échec).
            with st.form("connexion_admin", clear_on_submit=True):
                saisie = st.text_input("Mot de passe", type="password")
                envoye = st.form_submit_button("Se connecter")
            if envoye:
                if saisie and verifier_mot_de_passe(saisie, mot_de_passe):
                    enregistrer_succes(session_id=_session_admin)
                    st.session_state["admin_ok"] = True
                    st.rerun()
                else:
                    enregistrer_echec(session_id=_session_admin)
                    if est_bloque(session_id=_session_admin):
                        st.rerun()
                    st.error(
                        "Mot de passe incorrect. "
                        f"Essais restants avant blocage : {essais_restants(session_id=_session_admin)}."
                    )
            else:
                st.warning("Saisissez le mot de passe pour continuer.")
    else:
        st.success("Accès administrateur accordé.")

        if "admin_nom" not in st.session_state:
            st.session_state["admin_nom"] = "admin"
        st.text_input("Nom de l'administrateur", key="admin_nom", max_chars=60)
        nom_admin = str(st.session_state["admin_nom"]).strip()
        nom_valide = 1 <= len(nom_admin) <= 60
        if not nom_valide:
            st.error("Le nom de l'administrateur doit contenir entre 1 et 60 caractères.")

        statistiques = get_event_stats()
        if signalements_lecture_en_erreur():
            st.warning(MESSAGE_ERREUR_LECTURE)
        section(
            "Tableau de bord",
            "Signalements par statut, mis à jour à chaque action.",
        )
        metric_row(
            [
                (
                    "Reçues",
                    statistiques["par_statut"].get(STATUS_PENDING, 0),
                    "En attente d'examen",
                ),
                (
                    "Validées",
                    statistiques["par_statut"].get(STATUS_VALIDATED, 0),
                    "Publiées sur la carte",
                ),
                (
                    "Rejetées",
                    statistiques["par_statut"].get(STATUS_REJECTED, 0),
                    "Non publiées",
                ),
                (
                    "À compléter",
                    statistiques["par_statut"].get(STATUS_COMPLEMENT, 0),
                    "En attente du citoyen",
                ),
                ("Total", statistiques["total"], "Tous statuts confondus"),
            ]
        )

        filtre = st.segmented_control(
            "Statut",
            options=list(FILTRES),
            default="En attente",
            key="filtre_statut",
        )
        libelle_filtre = filtre if filtre in FILTRES else "En attente"
        statut_filtre = FILTRES[libelle_filtre]

        reports = list_reports(statut_filtre) if statut_filtre else list_reports()
        if signalements_lecture_en_erreur():
            st.warning(MESSAGE_ERREUR_LECTURE)
        section(
            f"Signalements — {libelle_filtre.lower()}",
            "Examiner, valider, rejeter ou demander un complément.",
        )
        if reports.empty:
            st.caption("Aucun signalement pour ce filtre.")
        else:
            for _, row in reports.iterrows():
                rid = int(row["id"])
                statut = str(row["statut"])
                with st.container(border=True):
                    entete, pastille = st.columns([3, 1])
                    entete.markdown(f"**{row['reference']}** — {row['date']}")
                    with pastille:
                        status_badge(statut, NIVEAUX.get(statut, "info"))

                    # Type, lieu et description sont saisis par le citoyen :
                    # affichage brut, sans interprétation Markdown.
                    fiche, photo_col = st.columns([2, 1])
                    with fiche:
                        st.text(f"{row['type']} — {row['lieu']}")
                        if pd.notna(row["lat"]) and pd.notna(row["lon"]):
                            st.caption(
                                f"Coordonnées : {float(row['lat']):.5f}, "
                                f"{float(row['lon']):.5f}"
                            )
                        else:
                            st.caption("Coordonnées : sans position")
                        if str(row.get("troncon", "") or "").strip():
                            st.caption(f"Tronçon : {row['troncon']}")
                        st.text(str(row["description"]))
                        reponse_citoyenne = derniere_reponse(rid)
                        if reponse_citoyenne:
                            st.caption(f"Réponse du citoyen : {reponse_citoyenne}")
                    with photo_col:
                        chemin_photo = photo_absolute_path(row["photo"])
                        if chemin_photo is None:
                            st.caption("Aucune photo")
                        else:
                            st.image(str(chemin_photo), width="stretch")

                    commentaire = st.text_input(
                        "Commentaire (facultatif)", key=f"commentaire_{rid}"
                    )
                    message_complement = st.text_input(
                        "Message de complément (obligatoire pour cette action)",
                        key=f"complement_{rid}",
                        placeholder="Ce qu'il faut préciser ou compléter…",
                    )

                    col_valider, col_rejeter, col_complement = st.columns(3)
                    if col_valider.button(
                        "Valider",
                        type="primary",
                        width="stretch",
                        key=f"valider_{rid}",
                    ):
                        if not nom_valide:
                            st.error(
                                "Le nom de l'administrateur doit contenir entre "
                                "1 et 60 caractères."
                            )
                        else:
                            try:
                                validate_report(
                                    rid,
                                    admin=nom_admin,
                                    commentaire=str(commentaire).strip() or None,
                                )
                            except ValueError as erreur:
                                st.error(str(erreur))
                            else:
                                st.rerun()

                    if col_rejeter.button(
                        "Rejeter", width="stretch", key=f"rejeter_{rid}"
                    ):
                        if not nom_valide:
                            st.error(
                                "Le nom de l'administrateur doit contenir entre "
                                "1 et 60 caractères."
                            )
                        else:
                            try:
                                reject_report(
                                    rid,
                                    admin=nom_admin,
                                    commentaire=str(commentaire).strip() or None,
                                )
                            except ValueError as erreur:
                                st.error(str(erreur))
                            else:
                                st.rerun()

                    if col_complement.button(
                        "Demander un complément",
                        width="stretch",
                        key=f"demander_{rid}",
                    ):
                        if not nom_valide:
                            st.error(
                                "Le nom de l'administrateur doit contenir entre "
                                "1 et 60 caractères."
                            )
                        else:
                            try:
                                request_complement(
                                    rid, str(message_complement), admin=nom_admin
                                )
                            except ValueError as erreur:
                                st.warning(str(erreur))
                            else:
                                st.rerun()

                    with st.expander("Historique"):
                        historique = get_report_history(rid)
                        if not historique:
                            st.caption("Aucune action enregistrée.")
                        else:
                            for entree in historique:
                                action = ACTIONS.get(
                                    entree["action"], str(entree["action"])
                                )
                                ligne = (
                                    f"{entree['date']} — {entree['administrateur']} "
                                    f"— {action}"
                                )
                                if entree["commentaire"]:
                                    ligne = f"{ligne} : {entree['commentaire']}"
                                st.text(ligne)

        if st.button("Déconnexion", width="stretch"):
            st.session_state["admin_ok"] = False
            st.rerun()
