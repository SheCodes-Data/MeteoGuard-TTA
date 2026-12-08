"""Signalement — saisie citoyenne d'un événement d'inondation.

La saisie est validée et enregistrée par ``src.database.reports`` : la base
SQLite du backend (``src.database.database``) reçoit le signalement au statut
« en attente ». Seuls les signalements validés par un administrateur sont
publiés sur la carte ; les autres ne sont jamais montrés publiquement.
"""

from __future__ import annotations

import folium
import streamlit as st

from src.database.database import MAX_PHOTO_SIZE
from src.database.reports import (
    MAX_SIGNALEMENTS_PAR_HEURE,
    MESSAGE_ERREUR_LECTURE,
    MESSAGE_LIMITE_GLOBALE,
    STATUS_COMPLEMENT,
    STATUS_PENDING,
    STATUS_REJECTED,
    STATUS_VALIDATED,
    ajouter_reponse_citoyen,
    get_event_stats,
    get_report_by_reference,
    list_reports,
    nombre_signalements_derniere_heure,
    signalements_lecture_en_erreur,
    submit_report,
)
from src.roads.graph import ZONE_BOUNDS
from src.ui.map import base_tile_layers
from src.ui.style import (
    metric_row,
    page_header,
    panel,
    section,
    show_map,
    status_badge,
)

#: Types proposés au citoyen (libellés d'affichage de l'adaptateur).
TYPES_SIGNALEMENT: tuple[str, ...] = ("Inondation", "Route affectée")

#: Nombre maximal d'envois acceptés par session (limite anti-abus simple).
MAX_ENVOIS_PAR_SESSION: int = 5

#: Niveau de badge associé à chaque statut de suivi.
NIVEAUX_STATUT: dict[str, str] = {
    STATUS_PENDING: "info",
    STATUS_VALIDATED: "ok",
    STATUS_REJECTED: "critique",
    STATUS_COMPLEMENT: "attention",
}

page_header(
    "Signalement",
    "Signalez un point d'inondation observé sur le corridor. "
    "Votre signalement sera examiné avant publication sur la carte.",
)

# État de session : position facultative, compteur d'envois et dernière référence.
if "signalement_lat" not in st.session_state:
    st.session_state["signalement_lat"] = None
if "signalement_lon" not in st.session_state:
    st.session_state["signalement_lon"] = None
if "signalements_envoyes" not in st.session_state:
    st.session_state["signalements_envoyes"] = 0
if "dernier_signalement" not in st.session_state:
    st.session_state["dernier_signalement"] = None
if "suivi_reference" not in st.session_state:
    st.session_state["suivi_reference"] = None

# Un clic sur la carte ou une réinitialisation est appliqué avant de créer les
# champs de coordonnées (un état de widget ne peut plus changer après coup).
if "position_clic" in st.session_state:
    lat_clic, lon_clic = st.session_state.pop("position_clic")
    st.session_state["coord_lat"] = lat_clic
    st.session_state["coord_lon"] = lon_clic
    st.session_state["signalement_lat"] = lat_clic
    st.session_state["signalement_lon"] = lon_clic
if st.session_state.pop("reinitialiser_position", False):
    st.session_state["coord_lat"] = None
    st.session_state["coord_lon"] = None
    st.session_state["signalement_lat"] = None
    st.session_state["signalement_lon"] = None

if "coord_lat" not in st.session_state:
    st.session_state["coord_lat"] = st.session_state["signalement_lat"]
if "coord_lon" not in st.session_state:
    st.session_state["coord_lon"] = st.session_state["signalement_lon"]
if "carte_zoom" not in st.session_state:
    st.session_state["carte_zoom"] = 10
lat_min, lon_min, lat_max, lon_max = ZONE_BOUNDS
centre = ((lat_min + lat_max) / 2.0, (lon_min + lon_max) / 2.0)
if "carte_centre" not in st.session_state:
    st.session_state["carte_centre"] = centre

# Encadré de transparence avant le formulaire.
st.info(
    "**Ce qui est publié et ce qui ne l'est pas**\n\n"
    "- Tout signalement est enregistré au statut « en attente » et examiné par "
    "un administrateur avant toute publication.\n"
    "- Aucune donnée personnelle n'est affichée publiquement : seuls la "
    "référence, le statut, le type, le lieu et la date sont visibles.\n"
    "- La photo n'est publiée qu'après relecture par un modérateur ; les "
    "métadonnées de position (GPS) sont supprimées à l'enregistrement.\n"
    "- Les signalements en attente ne sont jamais affichés sur la carte publique.\n"
    f"- Un plafond global de {MAX_SIGNALEMENTS_PAR_HEURE} signalements par "
    "heure protège la plateforme, même après rechargement de la page."
)

with st.expander("Sources et méthode"):
    st.markdown(
        "- **Base** : SQLite locale (``src/database/database.py``).\n"
        "- **Statuts** : en attente, validé, rejeté, complément demandé.\n"
        "- **Publication** : uniquement les signalements validés par un "
        "administrateur apparaissent sur FloodMap.\n"
        "- **Photo** : les métadonnées EXIF (position GPS, date, appareil) sont "
        "supprimées au moment de l'envoi. La position de la photo n'est pas "
        "conservée ; la localisation du signalement est celle que vous indiquez.\n"
        f"- **Limite** : {MAX_SIGNALEMENTS_PAR_HEURE} signalements maximum par "
        "heure au total, calculée depuis la base ; configurable via "
        "``METEOGUARD_MAX_SIGNALEMENTS_PAR_HEURE``.\n"
        "Un indice est un calcul, pas une consigne officielle."
    )

col_carte, col_formulaire = st.columns([1, 1], gap="large")

with col_carte:
    with panel("Choisir une position sur la carte"):
        lat_pos = st.session_state.get("coord_lat")
        lon_pos = st.session_state.get("coord_lon")
        carte = folium.Map(
            location=st.session_state["carte_centre"],
            zoom_start=st.session_state["carte_zoom"],
            tiles=None,
        )
        base_tile_layers(carte, "Neutre")
        if lat_pos is not None and lon_pos is not None:
            folium.Marker(
                [float(lat_pos), float(lon_pos)],
                tooltip="Position choisie",
                icon=folium.Icon(color="red", icon="map-marker"),
            ).add_to(carte)
        resultat_carte = show_map(
            carte,
            420,
            key="carte_signalement",
            returned_objects=["last_clicked", "zoom", "center"],
        )
        # Mémoriser la vue pour ne pas réinitialiser le zoom ni le centre.
        if resultat_carte:
            zoom = resultat_carte.get("zoom")
            centre_carte = resultat_carte.get("center")
            if zoom is not None:
                st.session_state["carte_zoom"] = zoom
            if centre_carte:
                st.session_state["carte_centre"] = [
                    float(centre_carte.get("lat", st.session_state["carte_centre"][0])),
                    float(centre_carte.get("lng", st.session_state["carte_centre"][1])),
                ]
    st.caption(
        "Cliquez sur la carte pour renseigner la position, ou saisissez les "
        "coordonnées dans le formulaire. La position reste facultative."
    )
    clic = (resultat_carte or {}).get("last_clicked")
    if clic:
        lat_clic = round(float(clic["lat"]), 5)
        lon_clic = round(float(clic["lng"]), 5)
        # ``last_clicked`` est renvoyé à chaque exécution : on ne réagit qu'au
        # clic réellement nouveau pour éviter une boucle de rechargement.
        if st.session_state.get("dernier_clic") != (lat_clic, lon_clic):
            st.session_state["dernier_clic"] = (lat_clic, lon_clic)
            if lat_min <= lat_clic <= lat_max and lon_min <= lon_clic <= lon_max:
                st.session_state["position_clic"] = (lat_clic, lon_clic)
                st.rerun()
            else:
                st.error("Point hors de la zone étudiée : choisissez un point sur la carte.")

    # Position retenue sous la carte, hors de la section repliée.
    if st.session_state.get("coord_lat") is not None and st.session_state.get("coord_lon") is not None:
        st.caption(
            f"Position retenue : {float(st.session_state['coord_lat']):.5f}, "
            f"{float(st.session_state['coord_lon']):.5f}"
        )
        if st.button("Effacer la position", key="effacer_position_carte"):
            st.session_state["reinitialiser_position"] = True
            st.rerun()
    else:
        st.caption("Aucune position choisie : cliquez sur la carte ou saisissez les champs.")

with col_formulaire:
    with panel("Décrire l'incident"):
        type_evt = st.selectbox("Type d'incident", list(TYPES_SIGNALEMENT))
        lieu = st.text_input(
            "Localisation",
            max_chars=120,
            placeholder="Ex. Martil — avenue Hassan II",
        )
        description = st.text_area(
            "Description",
            max_chars=1000,
            height=120,
            placeholder="Ce que vous observez : eau sur la chaussée, route coupée…",
        )

        with st.expander("Coordonnées (facultatif)", expanded=False):
            st.number_input(
                "Latitude",
                min_value=float(lat_min),
                max_value=float(lat_max),
                step=0.0001,
                format="%.5f",
                key="coord_lat",
                placeholder="35,84900",
            )
            st.number_input(
                "Longitude",
                min_value=float(lon_min),
                max_value=float(lon_max),
                step=0.0001,
                format="%.5f",
                key="coord_lon",
                placeholder="-5,35700",
            )
            if (
                st.session_state.get("coord_lat") is not None
                and st.session_state.get("coord_lon") is not None
            ):
                st.caption(
                    f"Position retenue : {float(st.session_state['coord_lat']):.5f}, "
                    f"{float(st.session_state['coord_lon']):.5f}"
                )
            else:
                st.caption("Aucune position choisie : cliquez sur la carte ou saisissez les champs.")

        photo = st.file_uploader(
            "Photo (facultative)",
            type=["jpg", "jpeg", "png", "webp"],
            help="5 Mo maximum. Ne photographiez pas de personnes ni de plaques "
            "d'immatriculation.",
        )
        if photo is not None:
            st.image(photo, caption="Aperçu de la photo", width=280)

        envoyer = st.button(
            "Envoyer le signalement",
            type="primary",
            width="stretch",
            key="btn_envoyer_signalement",
        )

    if envoyer:
        if st.session_state["signalements_envoyes"] >= MAX_ENVOIS_PAR_SESSION:
            st.error(
                f"Limite de {MAX_ENVOIS_PAR_SESSION} signalements par session "
                "atteinte. Rechargez la page plus tard pour en envoyer un autre."
            )
        elif nombre_signalements_derniere_heure() >= MAX_SIGNALEMENTS_PAR_HEURE:
            st.error(
                MESSAGE_LIMITE_GLOBALE.format(MAX_SIGNALEMENTS_PAR_HEURE)
            )
            st.info(
                "Cette limite globale s'applique à l'ensemble des signalements "
                "enregistrés dans la base au cours de la dernière heure, même "
                "après rechargement de la page."
            )
        elif photo is not None and photo.size > MAX_PHOTO_SIZE:
            st.error("La photo dépasse la taille maximale de 5 Mo.")
        else:
            try:
                reference = submit_report(
                    lieu,
                    type_evt,
                    description,
                    lat=st.session_state.get("coord_lat"),
                    lon=st.session_state.get("coord_lon"),
                    photo_bytes=photo.getvalue() if photo is not None else None,
                    photo_name=photo.name if photo is not None else None,
                )
            except ValueError as erreur:
                st.error(str(erreur))
            else:
                if reference is None:
                    # Photo refusée sans écriture : rien n'a été enregistré.
                    st.error(
                        "Le signalement n'a pas pu être enregistré. "
                        "Vérifiez les champs et la photo."
                    )
                else:
                    st.session_state["signalements_envoyes"] += 1
                    st.session_state["dernier_signalement"] = reference
                    st.session_state["reinitialiser_position"] = True
                    st.rerun()

    if st.session_state["dernier_signalement"]:
        st.success(
            f"Signalement enregistré. Votre référence : "
            f"{st.session_state['dernier_signalement']} — conservez-la pour "
            "suivre son traitement."
        )

    st.caption("Ne photographiez pas de personnes ni de plaques d'immatriculation.")

    with panel("Suivre un signalement"):
        reference_suivi = st.text_input(
            "Référence du signalement", placeholder="SG-AAAAMMJJ-XXXXXX"
        )
        rechercher = st.button("Rechercher", key="btn_rechercher_signalement")
        if rechercher:
            valeur = str(reference_suivi).strip()
            if not valeur:
                st.warning("Saisissez la référence indiquée lors de l'envoi.")
                st.session_state["suivi_reference"] = None
            else:
                suivi = get_report_by_reference(valeur)
                if suivi is None:
                    st.error("Aucun signalement ne correspond à cette référence.")
                    st.session_state["suivi_reference"] = None
                else:
                    st.session_state["suivi_reference"] = valeur

        suivi_ref = st.session_state.get("suivi_reference")
        if suivi_ref:
            suivi = get_report_by_reference(suivi_ref)
            if suivi is None:
                st.session_state["suivi_reference"] = None
            else:
                status_badge(
                    str(suivi["statut"]),
                    NIVEAUX_STATUT.get(str(suivi["statut"]), "info"),
                )
                if suivi["statut"] == STATUS_COMPLEMENT:
                    if suivi["complement"]:
                        st.text(
                            "Message de l'administrateur : "
                            + str(suivi["complement"])
                        )
                    reponse = st.text_area(
                        "Votre réponse",
                        max_chars=1000,
                        height=100,
                        placeholder="Précisions demandées par l'administrateur…",
                        key="reponse_citoyen",
                    )
                    envoyer_reponse = st.button(
                        "Envoyer la réponse",
                        key="btn_reponse_citoyen",
                    )
                    if envoyer_reponse:
                        try:
                            ajouter_reponse_citoyen(suivi_ref, reponse)
                        except ValueError as erreur:
                            st.error(str(erreur))
                        else:
                            st.success("Votre réponse a été enregistrée. Merci.")

# --- Signalements publiés --------------------------------------------------
section(
    "Signalements publiés",
    "Seuls les signalements validés par un administrateur apparaissent ici.",
)

statistiques = get_event_stats()
if signalements_lecture_en_erreur():
    st.warning(MESSAGE_ERREUR_LECTURE)
metric_row(
    [
        ("Signalements reçus", statistiques["total"], "Tous statuts confondus"),
        (
            "Validés",
            statistiques["par_statut"].get(STATUS_VALIDATED, 0),
            "Publiés ci-dessous et sur FloodMap",
        ),
        (
            "En attente",
            statistiques["par_statut"].get(STATUS_PENDING, 0),
            "En cours d'examen, non publiés",
        ),
    ]
)

valides = list_reports(STATUS_VALIDATED)
if signalements_lecture_en_erreur():
    st.warning(MESSAGE_ERREUR_LECTURE)
if valides.empty:
    st.caption("Aucun signalement validé pour l'instant.")
else:
    for ligne in valides.tail(6).itertuples(index=False):
        with st.container(border=True):
            entete, badge = st.columns([4, 1])
            entete.markdown(f"**{ligne.lieu}** — {ligne.type}")
            with badge:
                status_badge("Validé par un modérateur", "ok")
            st.caption(f"Signalé le {ligne.date}")
    st.page_link(
        "pages/FloodMap.py",
        label="Voir ces points sur FloodMap",
        icon=":material/map:",
    )

st.markdown("---")
from src.ui.style import link_card

link_card(
    "Demander le retrait d'un signalement",
    "Procédure de retrait d'un signalement publié",
    "pages/DataMethod.py",
    "description",
    key="lien_retrait_signalement",
)
st.caption(
    "La procédure de retrait est décrite dans la section correspondante de la "
    "page Données et méthode."
)
