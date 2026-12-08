"""Résumés textuels des scénarios (logique pure, sans Streamlit).

Ces fonctions transforment des indicateurs numériques en un triplet
``(niveau, titre, sous_texte)`` directement utilisable par ``result_card``.
Aucune dépendance à Streamlit : elles sont testables hors runtime.
"""

from __future__ import annotations

from typing import Tuple

from src.roads.simulator import destination_phrase


def _pluriel(nombre: int, singulier: str, pluriel: str) -> str:
    """Forme correcte selon le nombre (0 et >1 → pluriel)."""
    return singulier if nombre == 1 else pluriel


def _format_minutes(valeur: object) -> str:
    """Formate un nombre de minutes en entier (arrondi)."""
    try:
        return f"{float(valeur):.0f}"
    except (TypeError, ValueError):
        return str(valeur)


def scenario_summary(indicateurs: dict) -> Tuple[str, str, str]:
    """Résume un scénario RoadWatch à partir de ses indicateurs.

    ``indicateurs`` contient au minimum ``troncons_fermes``,
    ``villages_impactes``, ``villages_allonges``, ``villages_isoles``,
    ``villages_isoles_toutes``, ``trajets_coupes``, ``allongement_max`` et
    ``isoles_par_destination``. Le titre dit de quoi les villages sont isolés :
    coupés d'une seule destination ou de toutes.
    """
    troncons_fermes = int(indicateurs.get("troncons_fermes", 0) or 0)
    villages_impactes = int(indicateurs.get("villages_impactes", 0) or 0)
    villages_allonges = int(indicateurs.get("villages_allonges", 0) or 0)
    villages_isoles = int(
        indicateurs.get(
            "villages_isoles_au_moins_une", indicateurs.get("villages_isoles", 0)
        )
        or 0
    )
    villages_isoles_toutes = int(indicateurs.get("villages_isoles_toutes", 0) or 0)
    trajets_coupes = int(indicateurs.get("trajets_coupes", 0) or 0)
    allongement_max = float(indicateurs.get("allongement_max", 0.0) or 0.0)
    detail = indicateurs.get("isoles_par_destination")
    destinations_touchees = (
        [
            str(destination)
            for destination, nombre in detail.items()
            if int(nombre or 0) > 0
        ]
        if isinstance(detail, dict)
        else []
    )

    if troncons_fermes <= 0:
        return (
            "ok",
            "Aucune fermeture simulée",
            "Cliquez sur un tronçon ou choisissez un axe pour lancer une simulation.",
        )

    if villages_isoles > 0:
        if villages_isoles_toutes > 0:
            titre = (
                f"{villages_isoles_toutes} "
                f"{_pluriel(villages_isoles_toutes, 'village isolé', 'villages isolés')}"
                " de toutes les destinations"
            )
        elif len(destinations_touchees) == 1:
            titre = (
                f"{villages_isoles} "
                f"{_pluriel(villages_isoles, 'village isolé', 'villages isolés')}"
                f" {destination_phrase(destinations_touchees[0])}"
            )
        else:
            titre = (
                f"{villages_isoles} "
                f"{_pluriel(villages_isoles, 'village isolé', 'villages isolés')}"
                " d'au moins une destination"
            )

        morceaux: list[str] = []
        if villages_isoles_toutes > 0:
            morceaux.append(
                f"{villages_isoles} "
                f"{_pluriel(villages_isoles, 'village isolé', 'villages isolés')}"
                " d'au moins une destination"
            )
        morceaux.append(
            f"{trajets_coupes} "
            f"{_pluriel(trajets_coupes, 'trajet coupé', 'trajets coupés')}"
        )
        if villages_allonges > 0:
            morceaux.append(
                f"{villages_allonges} "
                f"{_pluriel(villages_allonges, 'village allongé', 'villages allongés')}"
            )
        if allongement_max > 0:
            morceaux.append(
                f"jusqu'à +{_format_minutes(allongement_max)} min sur les trajets restants"
            )
        return ("critique", titre, " · ".join(morceaux))

    titre = (
        f"{villages_impactes} "
        f"{_pluriel(villages_impactes, 'village impacté', 'villages impactés')}"
        f" · jusqu'à +{_format_minutes(allongement_max)} min"
    )
    sous_texte = "Aucun village isolé : tous les villages restent accessibles."
    return ("attention", titre, sous_texte)


def scenario_reading(indicateurs: dict) -> str:
    """Phrase simple expliquant ce que montre un résultat de simulation.

    Destinée à un lecteur non spécialiste : elle dit si des villages sont
    isolés, seulement allongés, ou si rien ne change.
    """
    fermes = int(indicateurs.get("troncons_fermes", 0) or 0)
    impactes = int(indicateurs.get("villages_impactes", 0) or 0)
    allonges = int(indicateurs.get("villages_allonges", 0) or 0)
    isoles = int(
        indicateurs.get(
            "villages_isoles_au_moins_une", indicateurs.get("villages_isoles", 0)
        )
        or 0
    )
    toutes = int(indicateurs.get("villages_isoles_toutes", 0) or 0)
    allongement_max = float(indicateurs.get("allongement_max", 0.0) or 0.0)

    if fermes <= 0:
        return (
            "Aucun tronçon n'est fermé : la carte et les temps affichés "
            "décrivent le réseau normal."
        )
    if isoles > 0:
        phrase = (
            f"{isoles} {_pluriel(isoles, 'village', 'villages')} n'ont plus "
            "d'itinéraire vers au moins une destination"
        )
        if toutes > 0:
            phrase += (
                f", dont {toutes} {_pluriel(toutes, 'village', 'villages')} "
                "vers toutes les destinations"
            )
        phrase += ". Les autres villages restent accessibles"
        if allonges > 0:
            phrase += (
                f", mais {allonges} {_pluriel(allonges, 'subit', 'subissent')} "
                f"un détour, jusqu'à +{_format_minutes(allongement_max)} min"
            )
        return phrase + "."
    if impactes > 0:
        return (
            "Aucun village n'est isolé : "
            f"{allonges} {_pluriel(allonges, 'village garde', 'villages gardent')} "
            "l'accès mais avec un détour, jusqu'à "
            f"+{_format_minutes(allongement_max)} min."
        )
    return (
        "Aucun village n'est impacté : les itinéraires de référence restent "
        "inchangés."
    )


def flood_summary(
    nb_zones_elevees: int,
    nb_troncons_a_risque: int,
    nb_points: int,
) -> Tuple[str, str, str]:
    """Résume la situation FloodMap (niveau info ou attention selon les comptes)."""
    zones = int(nb_zones_elevees or 0)
    troncons = int(nb_troncons_a_risque or 0)
    points = int(nb_points or 0)

    if zones > 0 or troncons > 0:
        niveau = "attention"
        titre = (
            f"{zones} {_pluriel(zones, 'zone à risque élevé', 'zones à risque élevé')}"
        )
        sous_texte = (
            f"{troncons} {_pluriel(troncons, 'tronçon du réseau est à RoadRisk Score ≥ 50', 'tronçons du réseau sont à RoadRisk Score ≥ 50')}"
            f" · {points} {_pluriel(points, 'point documenté', 'points documentés')}."
        )
    else:
        niveau = "info"
        titre = "Aucune zone à risque élevé"
        sous_texte = (
            f"{troncons} {_pluriel(troncons, 'tronçon du réseau est à RoadRisk Score ≥ 50', 'tronçons du réseau sont à RoadRisk Score ≥ 50')}"
            f" · {points} {_pluriel(points, 'point documenté', 'points documentés')}."
        )
    return (niveau, titre, sous_texte)