"""Panneau de calques réutilisable des pages carte (FloodMap, RoadWatch).

Le panneau ne propose que des calques réellement adossés à des données du
projet : chaque calque annonce son nom, sa description, sa source, la date de
modification du fichier lu et, le cas échéant, la mention « provisoire » ou
« démonstration ». Un calque demandé mais sans fichier (ou vide) est désactivé
avec un message explicite, jamais laissé vide en silence.

Aucune couleur n'est écrite ici : le rendu passe par ``src/ui/colors.py`` et
``src/ui/style.py``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Mapping

import pandas as pd
import streamlit as st

from ..gis.loader import (
    CORRIDOR_PATH,
    ML_METHOD,
    ML_PATH,
    ROAD_RISK_PATH,
    SIG_METHOD,
    SIG_PATH,
    susceptibility_path,
)
from ..roads.graph import DATA_DIR, DESTINATIONS, GRAPH_PATH, VILLAGES_PATH, is_demo
from ..roads.ranking import RANKING_CACHE_PATH
from ..demo.reports import merged_flood_events

#: Clés des calques (stables : elles servent de clé de widget et de légende).
ALEA_CLE: tuple[str, str] = ("susceptibilite_sig", "susceptibilite_ml")

#: Fonds de carte proposés et leur couche Folium (définie dans ``map.py``).
#: Conditions d'usage : tuiles OpenStreetMap (ODbL, attribution obligatoire),
#: CartoDB Positron (fonds public CARTO sur données OpenStreetMap) et Esri
#: World Imagery (attribution Esri obligatoire).
FONDS: dict[str, dict[str, str]] = {
    "Neutre": {
        "couche": "Neutre",
        "attribution": "Tiles © Esri — World Light Gray Base",
        "conditions": "Fond gris clair Esri World Light Gray Base, sans clé API (attribution Esri).",
    },
    "OpenStreetMap": {
        "couche": "Plan",
        "attribution": "© OpenStreetMap contributors",
        "conditions": "Données OpenStreetMap sous licence ODbL, attribution obligatoire.",
    },
    "Satellite": {
        "couche": "Photo aérienne",
        "attribution": "Tiles © Esri — Source : Esri, Maxar, Earthstar Geographics",
        "conditions": "Imagerie Esri World Imagery, attribution Esri obligatoire.",
    },
}

#: Message affiché quand un calque n'a pas de données exploitables.
MESSAGE_INDISPONIBLE: str = "Données indisponibles : fichier manquant"


@dataclass(frozen=True)
class Calque:
    """Un calque proposé : métadonnées, disponibilité et état d'affichage."""

    cle: str
    nom: str
    description: str
    source: str
    date: datetime | None = None
    note: str | None = None
    disponible: bool = True
    raison: str | None = None


@dataclass(frozen=True)
class GroupeCalques:
    """Groupe de calques (Aléa, Routes, Repères)."""

    nom: str
    calques: tuple[Calque, ...]


@dataclass(frozen=True)
class SelectionCalques:
    """Choix de l'utilisateur : méthode d'aléa, calques actifs et fond."""

    alea: str | None
    actifs: Mapping[str, bool]
    fond: str
    calques: tuple[Calque, ...] = field(default=())

    def actif(self, cle: str) -> bool:
        """Vrai si le calque demandé est affiché."""
        return bool(self.actifs.get(cle, False))

    @property
    def couche_fond(self) -> str:
        """Nom de la couche Folium du fond choisi."""
        return FONDS[self.fond]["couche"]

    @property
    def attribution_fond(self) -> str:
        """Attribution à rappeler sous la carte et dans les sources."""
        return FONDS[self.fond]["attribution"]


def _date_fichier(chemin: Path | None) -> datetime | None:
    """Date de modification d'un fichier, ou ``None`` s'il est absent."""
    if chemin is None:
        return None
    try:
        return datetime.fromtimestamp(Path(chemin).stat().st_mtime)
    except OSError:
        return None


def _formate_date(valeur: datetime | None) -> str:
    """Date au format français, ou « date inconnue »."""
    return valeur.strftime("%d/%m/%Y") if valeur is not None else "date inconnue"


def _fichier_rempli(chemin: Path | None) -> bool:
    """Vrai si le fichier existe et n'est pas vide."""
    if chemin is None:
        return False
    try:
        return Path(chemin).is_file() and Path(chemin).stat().st_size > 0
    except OSError:
        return False


def signalements_valides() -> pd.DataFrame:
    """Signalements citoyens validés (base des signalements), ou tableau vide.

    La lecture est tolérante : une base absente ou illisible renvoie un tableau
    vide, et le panneau signale alors que la couche est indisponible.
    """
    try:
        from ..database.reports import list_reports

        return list_reports("validé")
    except (ImportError, OSError, RuntimeError, ValueError):
        # Base absente ou illisible : aucun calque, jamais d'erreur de page.
        return pd.DataFrame()


def _evenements_demo(evenements: pd.DataFrame | None) -> bool:
    """Vrai si des points d'inondation de démonstration sont présents."""
    if evenements is None or evenements.empty or "source" not in evenements.columns:
        return False
    return bool(
        evenements["source"].astype(str).str.lower().str.contains("fictif").any()
    )


def etat_calques(
    graph: object,
    *,
    fermeture_nom: str | None = None,
    fermeture_nombre: int = 0,
) -> list[GroupeCalques]:
    """État des calques disponibles, avec leur source et leur date.

    ``fermeture_nom`` résume les fermetures en cours de la simulation
    RoadWatch ; sans fermeture, ce calque n'est pas proposé.
    """
    classeur = getattr(graph, "graph", {}) or {}
    graphe_charge = bool(getattr(graph, "number_of_nodes", lambda: 0)())
    demo = is_demo(graph)

    sig = susceptibility_path(SIG_METHOD)
    ml = susceptibility_path(ML_METHOD)
    # Le fichier provisoire (même géométrie que le SIG) n'est plus proposé
    # comme couche « Machine learning » : la sortie réelle du modèle est le
    # raster de scores (data/ml/). Le fichier est conservé, mais ignoré.
    ml_effectif = ml
    ml_provisoire = False

    alea: list[Calque] = [
        Calque(
            cle=ALEA_CLE[0],
            nom="Susceptibilité SIG",
            description="Niveaux d'exposition à l'inondation du modèle SIG multicritère.",
            source=f"data/gis/{SIG_PATH.name}",
            date=_date_fichier(sig),
            disponible=bool(sig is not None and _fichier_rempli(sig)),
            raison=None if sig is not None else "fichier manquant",
        ),
        Calque(
            cle=ALEA_CLE[1],
            nom="Susceptibilité ML",
            description=(
                "Niveaux du modèle Machine learning. La sortie réelle du modèle "
                "est le raster de scores (data/ml/)."
            ),
            source=f"data/gis/{ml_effectif.name if ml_effectif else 'susceptibilite_ml.geojson'}",
            date=_date_fichier(ml_effectif),
            note=None,
            disponible=bool(ml_effectif is not None and _fichier_rempli(ml_effectif)),
            raison=None if ml_effectif is not None else "fichier manquant",
        ),
    ]

    route_risk_dispo = graphe_charge and bool(sig is not None or ml is not None)

    routes: list[Calque] = [
        Calque(
            cle="reseau",
            nom="Réseau routier",
            description="Tronçons OpenStreetMap du corridor, une ligne par route.",
            source="data/graph.graphml",
            date=_date_fichier(GRAPH_PATH),
            note="démonstration" if demo else None,
            disponible=graphe_charge,
            raison=None if graphe_charge else "graphe absent",
        ),
        Calque(
            cle="roadrisk",
            nom="Risque routier (RoadRisk)",
            description="Score 0-100 par tronçon, calculé sur la couche de susceptibilité.",
            source=f"Calcul src/roads/risk.py sur data/gis/{SIG_PATH.name}",
            date=_date_fichier(sig),
            note="calculé",
            disponible=route_risk_dispo,
            raison=None if route_risk_dispo else "couche de susceptibilité absente",
        ),
        Calque(
            cle="routes_sensibles",
            nom="Routes sensibles (Pack 3)",
            description=(
                "Tronçons qui croisent un oued ou ont été touchés par une crue "
                "Sentinel-1, colorés selon le motif."
            ),
            source=f"data/gis/{ROAD_RISK_PATH.name}",
            date=_date_fichier(ROAD_RISK_PATH),
            note="Pack 3",
            disponible=graphe_charge and _fichier_rempli(ROAD_RISK_PATH),
            raison=(
                None
                if graphe_charge and _fichier_rempli(ROAD_RISK_PATH)
                else "fichier des routes sensibles absent"
            ),
        ),
        Calque(
            cle="critiques",
            nom="Tronçons critiques",
            description="Tronçons dont la fermeture allonge le plus les trajets de référence.",
            source=(
                f"data/{RANKING_CACHE_PATH.name}"
                if _fichier_rempli(RANKING_CACHE_PATH)
                else "Classement calculé à la demande (src/roads/ranking.py)"
            ),
            date=_date_fichier(RANKING_CACHE_PATH),
            note="calculé",
            disponible=graphe_charge,
            raison=None if graphe_charge else "graphe absent",
        ),
        Calque(
            cle="fermeture",
            nom="Scénario de fermeture en cours",
            description=(
                fermeture_nom
                or "Tronçons fermés dans la simulation RoadWatch."
            ),
            source="Simulation RoadWatch (session en cours)",
            date=None,
            disponible=fermeture_nombre > 0,
            raison=(
                None
                if fermeture_nombre > 0
                else "aucune fermeture en cours : aucun tronçon à afficher"
            ),
        ),
    ]

    evenements = merged_flood_events()
    evenements_dispo = evenements is not None and not evenements.empty
    signalements = signalements_valides()
    signalements_dispo = not signalements.empty

    repere: list[Calque] = [
        Calque(
            cle="villages",
            nom="Villages suivis",
            description="Villages et douars du corridor, avec leurs coordonnées.",
            source="data/villages.csv",
            date=_date_fichier(VILLAGES_PATH),
            disponible=_fichier_rempli(VILLAGES_PATH),
            raison=None if _fichier_rempli(VILLAGES_PATH) else "fichier manquant",
        ),
        Calque(
            cle="evenements",
            nom="Événements d'inondation",
            description="Points documentés par la presse, avec leur source.",
            source="data/flood_events.csv",
            date=_date_fichier(DATA_DIR / "flood_events.csv"),
            note="démonstration" if _evenements_demo(evenements) else None,
            disponible=evenements_dispo,
            raison=None if evenements_dispo else "fichier vide ou manquant",
        ),
        Calque(
            cle="signalements",
            nom="Signalements validés",
            description="Signalements citoyens contrôlés par l'administration.",
            source="data/processed/signalements.db",
            date=_date_fichier(_base_signalements()),
            disponible=signalements_dispo,
            raison=(
                None
                if signalements_dispo
                else "aucun signalement validé dans la base"
            ),
        ),
        Calque(
            cle="equipements",
            nom="Équipements (hôpital)",
            description="Destinations de référence : Tétouan, port de Tanger Med, hôpital.",
            source="src/roads/graph.py — DESTINATIONS",
            date=None,
            note="constante du code",
            disponible="Hôpital de Tétouan" in DESTINATIONS,
            raison=None if "Hôpital de Tétouan" in DESTINATIONS else "équipement absent",
        ),
    ]

    # ``classeur`` évite un avertissement d'inutilisation tout en documentant
    # l'usage futur des métadonnées du graphe.
    del classeur

    return [
        GroupeCalques("Aléa", tuple(alea)),
        GroupeCalques("Routes", tuple(routes)),
        GroupeCalques("Repères", tuple(repere)),
    ]


def _base_signalements() -> Path | None:
    """Chemin de la base des signalements, ou ``None`` si le module est absent."""
    try:
        from ..database import database as backend

        return Path(backend.DB_PATH)
    except (AttributeError, ImportError, OSError, TypeError):
        # Module ou chemin de base non configuré.
        return None


def _ligne_meta(calque: Calque) -> str:
    """Ligne de métadonnées : description, source, date et mention éventuelle."""
    morceaux = [
        calque.description,
        f"Source : {calque.source}",
        f"Mise à jour : {_formate_date(calque.date)}",
    ]
    if calque.note:
        morceaux.append(calque.note)
    return " · ".join(morceaux)


def _afficher_meta(calque: Calque) -> None:
    """Affiche les métadonnées d'un calque, ou son indisponibilité."""
    if calque.disponible:
        st.caption(_ligne_meta(calque))
        return
    st.caption(f"⚠️ {MESSAGE_INDISPONIBLE} ({calque.raison}).")


def _libelle_alea(calque: Calque) -> str:
    """Libellé court d'une option d'aléa, mention comprise."""
    return calque.nom


def panneau_calques(
    graph: object,
    *,
    cle_prefixe: str,
    alea_defaut: str | None = None,
    fermeture_nom: str | None = None,
    fermeture_nombre: int = 0,
    defauts: Mapping[str, bool] | None = None,
    cle_alea: str | None = None,
    titre: str = "Calques et fond de carte",
) -> SelectionCalques:
    """Panneau repliable « Afficher / masquer » et état des données.

    Renvoie la sélection courante : méthode d'aléa (au plus une), calques
    actifs et fond de carte. Le panneau est un ``st.popover`` : replié, il
    laisse toute la place à la carte, y compris sur téléphone.
    """
    groupes = etat_calques(
        graph, fermeture_nom=fermeture_nom, fermeture_nombre=fermeture_nombre
    )
    alea_par_cle = {calque.cle: calque for calque in groupes[0].calques}
    defauts = dict(defauts or {})
    actifs: dict[str, bool] = {}
    cle_alea = cle_alea or f"{cle_prefixe}_alea"

    with st.popover(titre):
        # --- Aléa : une seule méthode à la fois -------------------------
        st.markdown("**Aléa**")
        options_alea: list[str] = ["Aucune"]
        for cle, calque in alea_par_cle.items():
            if calque.disponible:
                options_alea.append(calque.nom)
        if len(options_alea) == 1:
            st.caption(f"⚠️ {MESSAGE_INDISPONIBLE} (couches de susceptibilité).")
            choix_alea = "Aucune"
        else:
            defaut = "Aucune"
            if alea_defaut == SIG_METHOD:
                defaut = alea_par_cle[ALEA_CLE[0]].nom
            elif alea_defaut == ML_METHOD:
                defaut = alea_par_cle[ALEA_CLE[1]].nom
            choix_alea = st.segmented_control(
                "Méthode de susceptibilité",
                options_alea,
                default=defaut,
                key=cle_alea,
                help="Une seule méthode d'aléa peut être affichée à la fois.",
            ) or defaut
        for calque in alea_par_cle.values():
            _afficher_meta(calque)

        # --- Routes ------------------------------------------------------
        st.markdown("**Routes**")
        for calque in groupes[1].calques:
            actifs[calque.cle] = st.checkbox(
                calque.nom,
                value=bool(defauts.get(calque.cle, True)) and calque.disponible,
                key=f"{cle_prefixe}_{calque.cle}",
                disabled=not calque.disponible,
            )
            _afficher_meta(calque)

        # --- Repères -----------------------------------------------------
        st.markdown("**Repères**")
        for calque in groupes[2].calques:
            actifs[calque.cle] = st.checkbox(
                calque.nom,
                value=bool(defauts.get(calque.cle, True)) and calque.disponible,
                key=f"{cle_prefixe}_{calque.cle}",
                disabled=not calque.disponible,
            )
            _afficher_meta(calque)

        # --- Fond de carte ----------------------------------------------
        st.markdown("**Fond de carte**")
        noms_fonds = list(FONDS)
        fond = st.radio(
            "Fond",
            noms_fonds,
            index=0,
            key=f"{cle_prefixe}_fond",
            label_visibility="collapsed",
        ) or noms_fonds[0]
        for nom, config in FONDS.items():
            st.caption(f"{nom} : {config['attribution']} — {config['conditions']}")

    alea: str | None = None
    if choix_alea == alea_par_cle[ALEA_CLE[1]].nom:
        alea = ML_METHOD
    elif choix_alea == alea_par_cle[ALEA_CLE[0]].nom:
        alea = SIG_METHOD

    return SelectionCalques(
        alea=alea,
        actifs=actifs,
        fond=str(fond),
        calques=tuple(calque for groupe in groupes for calque in groupe.calques),
    )


def credits_fonds() -> str:
    """Crédits de tous les fonds de carte, pour la section Sources."""
    return " · ".join(
        f"{nom} : {config['attribution']}" for nom, config in FONDS.items()
    )
