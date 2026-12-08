"""Comprendre et se préparer — fiches et lexique.

Contenu général à faire valider par la Protection civile. Aucun chiffre ni
procédure n'est inventé : les fiches restent prudentes et génériques.
"""

from __future__ import annotations

import streamlit as st

from src.ui.situation import NUMEROS_URGENCE
from src.ui.style import badge, callout, page_header, panel, section

page_header(
    "Comprendre et se préparer",
    "Fiches générales sur la lecture de la carte et la préparation aux inondations.",
)

callout(
    "Contenu général à faire valider par la Protection civile. Ces fiches ne "
    "remplacent pas les consignes officielles.",
    "info",
    titre="Avertissement",
)

FICHES: list[tuple[str, str]] = [
    (
        "Lire la carte de susceptibilité",
        "La carte montre des zones plus ou moins susceptibles à l'inondation, "
        "calculées à partir de données existantes. Les classes sont relatives au "
        "corridor : elles comparent les zones entre elles, elles ne donnent pas "
        "une probabilité calibrée pour un lieu précis. Vérifiez toujours "
        "les sources et la date des données avant de conclure.",
    ),
    (
        "Avant une inondation",
        "Repérez les zones à risque sur la carte, les routes d'accès et les "
        "points de repère. Conservez les coordonnées utiles et un moyen de "
        "communication. Prévoyez où vous pourriez vous mettre à l'abri si une "
        "consigne est émise par les autorités.",
    ),
    (
        "Pendant une inondation",
        "Suivez les consignes des autorités et de la Protection civile. Évitez "
        "les zones inondées et les passages d'eau, même peu profonds. Ne vous "
        "engagez pas sur une route dont l'état est incertain. Gardez le calme "
        "et aidez les personnes vulnérables si cela est possible sans danger.",
    ),
    (
        "Après une inondation",
        "Attendez l'autorisation des autorités avant de regagner un lieu touché. "
        "Signalez les dégâts et les routes coupées via la page Signalement. "
        "Méfiez-vous des infrastructures endommagées et des eaux stagnantes.",
    ),
    (
        "Préparer un kit d'urgence de 72 heures",
        "Prévoyez de quoi tenir quelques jours en autonomie : eau, "
        "alimentation non périssable, médicaments, lampe, radio, documents "
        "importants et chargeur. Adaptez le kit à votre foyer et vérifiez-le "
        "régulièrement. Les quantités précises sont à définir avec les autorités.",
    ),
    (
        "Reconnaître et signaler une route coupée",
        "Une route coupée se reconnaît à l'eau sur la chaussée, aux débris ou à "
        "l'impossibilité de passer. Ne tentez pas le passage. Utilisez la page "
        "Signalement pour décrire ce que vous observez, avec une position et, "
        "si possible, une photo. Le signalement sera examiné avant publication.",
    ),
]

for titre, texte in FICHES:
    with panel(titre):
        st.markdown(texte)
        st.caption("Contenu général à faire valider par la Protection civile.")

section("Lexique", "Termes utilisés dans la plateforme.")
lexique = [
    ("Aléa", "Phénomène naturel pouvant causer des dommages (ici, l'inondation)."),
    ("Susceptibilité", "Degré d'exposition d'une zone à l'aléa, selon les données disponibles."),
    ("Crue", "Montée temporaire du niveau d'un cours d'eau."),
    ("Tronçon critique", "Segment de route dont la fermeture perturbe le plus les trajets de référence."),
    ("Détour", "Itinéraire alternatif proposé lorsqu'un tronçon est fermé."),
    ("Isolement", "Situation où un village n'a plus d'itinéraire vers une destination."),
    ("Scénario", "Simulation d'une fermeture de route pour en mesurer l'impact."),
    ("Indicateur", "Valeur calculée à partir des données, à lire avec ses limites."),
    ("Corridor", "Zone géographique étudiée (Tétouan–Tanger–Fnideq)."),
]
with panel("Termes"):
    for terme, definition in lexique:
        st.markdown(f"**{terme}** — {definition}")

section("Numéros d'urgence", "À vérifier auprès de la Protection civile.")
with panel("Urgences"):
    for libelle, numero in NUMEROS_URGENCE:
        st.markdown(f"- {libelle} : **{numero}**")
    st.caption("Numéros à vérifier auprès de la Protection civile.")

st.markdown("---")
badge("Non vérifié")
st.caption("Contenu général, non validé par les autorités locales.")