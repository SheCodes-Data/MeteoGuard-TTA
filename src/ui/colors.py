"""Palettes de couleurs des cartes et des statuts de MeteoGuard TTA.



Toutes les couleurs sont centralisées ici (et reprises dans

``.streamlit/config.toml``). ``style.py`` les réimporte pour rester l'unique

point d'entrée historique.

"""



from __future__ import annotations



import numpy as np

from typing import Final



from src.roads.simulator import (

    STATUS_ISOLATED,

    STATUS_LONGER,

    STATUS_UNCHANGED,

    STATUS_UNSERVED,

)

#: Palette de la plateforme (identique à celle de style.py).

PALETTE: Final[dict[str, str]] = {

    "blanc": "#FFFFFF",

    "oxford": "#02122F",

    "storm": "#23354D",

    "steel": "#495B7D",

    "frost": "#8BA3C5",

    "turquoise": "#2EC4B6",

    "moonlight": "#F0ECDD",

    "surface": "#FFFFFF",

    "bordure": "#E5E7EB",

    "ferme": "#A94E45",

    "isole": "#6B2D5C",

    "allonge": "#E67E22",

    "detour": "#4E7F63",

    "route": "#A7B0BD",

}



#: Couleur des villages sur les cartes (contour blanc dans ``map.py``).

#: Le rouge reste réservé aux tronçons fermés et au risque très élevé.

VILLAGE_COLOR: Final[str] = PALETTE["storm"]



#: Points d'inondation : presse et signalement citoyen validé, bien distincts.

PRESS_EVENT_COLOR: Final[str] = PALETTE["ferme"]

CITIZEN_EVENT_COLOR: Final[str] = PALETTE["allonge"]





def rgba(couleur: str, alpha: float) -> str:

    """Convertit une couleur ``#RRGGBB`` de la palette en ``rgba(...)``."""

    valeur = str(couleur).lstrip("#")

    rouge, vert, bleu = (int(valeur[index:index + 2], 16) for index in (0, 2, 4))

    return f"rgba({rouge},{vert},{bleu},{alpha})"



#: Couleur de chaque statut de simulation RoadWatch (clés = statuts du moteur).

STATUS_COLORS: Final[dict[str, str]] = {

    STATUS_LONGER: PALETTE["allonge"],

    STATUS_ISOLATED: PALETTE["isole"],

    STATUS_UNSERVED: PALETTE["steel"],

}



#: Couleur de chaque niveau de susceptibilité FloodMap.

SUSCEPTIBILITY_COLORS: Final[dict[str, str]] = {

    "Faible": "#C9D5E4",

    "Moyen": "#A9BCD4",

    "Élevé": "#5F7EA8",

    "Très élevé": PALETTE["storm"],

}



#: Couleur de chaque classe de RoadRisk Score.

RISK_COLORS: Final[dict[str, str]] = {

    "Faible": "#7FB069",

    "Moyen": "#F2C94C",

    "Élevé": "#E67E22",

    "Très élevé": "#C0392B",

}

#: Couleur de chaque motif de route sensible (Pack 3).

SENSITIVE_ROAD_COLORS: Final[dict[str, str]] = {

    "Crue Sentinel-1 historique": PALETTE["steel"],

    "Croisement d'oued": PALETTE["allonge"],

    "Les deux": PALETTE["isole"],

    "Point sensible": PALETTE["frost"],

}



#: Couleur du filet supérieur d'une carte métrique selon le niveau,

#: réutilisant la palette de risque existante.

NIVEAU_COLORS: Final[dict[str, str]] = {

    "faible": RISK_COLORS["Faible"],

    "moyen": RISK_COLORS["Moyen"],

    "eleve": RISK_COLORS["Élevé"],

    "critique": RISK_COLORS["Très élevé"],

}



#: Alias pour les échelles de niveaux des tuiles / cartes métriques.

TILE_LEVEL_COLORS: Final[dict[str, str]] = NIVEAU_COLORS




#: Palette continue du score ML (numpy), visible sur fond clair et sombre.

SCORE_COLOR_STOPS: Final[np.ndarray] = np.array([0.0, 0.25, 0.5, 0.75, 1.0], dtype=np.float64)

SCORE_COLOR_RGB: Final[np.ndarray] = np.array(

    [

        [255, 245, 200],  # jaune pâle

        [255, 165, 0],     # orange

        [220, 50, 50],     # rouge

        [139, 0, 0],       # rouge foncé

        [75, 0, 130],      # violet foncé

    ],

    dtype=np.float64,

)



#: Couleurs des classes ML (classe 0 discrète, classe 1 contrastée).

CLASS_COLOR_0: Final[tuple[int, int, int]] = (139, 163, 197)

CLASS_COLOR_1: Final[tuple[int, int, int]] = (107, 45, 92)

