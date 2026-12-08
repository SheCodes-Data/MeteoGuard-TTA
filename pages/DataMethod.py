"""Données et méthode — sources, démarche et téléchargements."""

from __future__ import annotations

import streamlit as st

from src.roads.graph import ZONE_BOUNDS, load_graph, load_villages
from src.roads.speeds import haversine_km, speeds_table
from src.gis import is_available, load_flood_events, network_geojson, ranking_csv_bytes
from src.ui.colors import PALETTE
from src.ui.style import callout, page_header, panel, section

page_header("Données et méthode", "D'où viennent les données et comment elles sont combinées.")

mode_leger = st.toggle(
    "Mode léger",
    value=bool(st.session_state.get("mode_leger", False)),
    key="mode_leger",
    help="Affiche uniquement les routes principales et masque les calques lourds.",
)
st.caption(
    "Mode léger " + ("activé." if mode_leger else "désactivé.")
)

# --- Périmètre ------------------------------------------------------------
section("Périmètre", "La zone couverte par la plateforme.")
lat_min, lon_min, lat_max, lon_max = ZONE_BOUNDS
largeur_km = haversine_km(
    (lat_min + lat_max) / 2.0, lon_min, (lat_min + lat_max) / 2.0, lon_max
)
hauteur_km = haversine_km(lat_min, (lon_min + lon_max) / 2.0, lat_max, (lon_min + lon_max) / 2.0)
with panel("Zone étudiée"):
    st.markdown(
        "Axe **Tanger Med → Fnideq → M'diq → Martil → Tétouan**, sur une zone "
        f"d'environ {largeur_km:.0f} × {hauteur_km:.0f} km. La plateforme croise "
        "la susceptibilité aux inondations avec l'accessibilité routière pour "
        "quantifier l'impact réel d'un événement."
    )

# --- Sources ---------------------------------------------------------------
section("Sources et leur rôle", "Ce que chaque jeu de données apporte.")
sources = [
    ("DGM", "Météo : observations et prévisions"),
    ("Copernicus ERA5", "Climat historique"),
    ("HCP", "Population"),
    ("Agence du Bassin Hydraulique du Loukkos", "Hydrologie, selon disponibilité"),
    ("NASA GPM IMERG", "Précipitations"),
    ("CHIRPS", "Précipitations"),
    ("SRTM ou Copernicus DEM", "Relief"),
    ("Sentinel-2", "Occupation du sol"),
    ("OpenStreetMap", "Réseau routier"),
    ("Esri Living Atlas", "Données complémentaires, selon licence"),
    ("Géoinformation", "Emprise du corridor TTA (Pack 1)"),
    ("Géoinformation", "Susceptibilité SIG multicritère, 4 classes (Pack 1)"),
    ("Géoinformation", "Susceptibilité Machine learning — modèle final (Pack 1)"),
    ("Géoinformation", "Routes sensibles — table attributaire (Pack 3)"),
    ("Géoinformation", "Routes sensibles — GeoJSON (Pack 3)"),
    ("Presse", "20 événements d'inondation géolocalisés (Pack 1)"),
]
with panel("Sources utilisées"):
    st.dataframe(
        {"Source": [row[0] for row in sources], "Rôle": [row[1] for row in sources]},
        hide_index=True,
        width="stretch",
    )
    st.markdown(
        "- **Photos de signalement** : les métadonnées EXIF (position GPS, "
        "date, appareil) sont supprimées au moment de l'enregistrement. La "
        "position de la photo n'est pas conservée ; la localisation du "
        "signalement est celle que vous indiquez."
    )

# --- Nature des couches ----------------------------------------------------
section(
    "Précisions sur les couches",
    "Ce que signifient les niveaux et le statut de la couche Machine learning.",
)
with panel("Ce que signifient les niveaux"):
    st.markdown(
        "- Les **4 classes** (Faible, Moyen, Élevé, Très élevé) sont calculées par "
        "**quartiles statistiques** sur l'indice de susceptibilité SIG ; ce sont "
        "des classes **relatives** (par exemple « Très élevé » = 25 % les plus "
        "susceptibles du corridor), pas des probabilités calibrées.\n"
        "- « **Modéré** » est accepté comme synonyme de « Moyen » à la lecture des "
        "couches, en ignorant casse et accents ; le libellé affiché reste "
        "« Moyen ». Un niveau inconnu est signalé puis ignoré, sans bloquer la carte.\n"
        "- La couche **Machine learning** vectorielle n'est plus proposée : le "
        "fichier provisoire reprend les géométries du SIG et n'est pas la sortie "
        "du modèle. La sortie réelle du modèle est le **raster de scores** "
        "(data/ml/).\n"
        "- Un village **hors du corridor** n'a pas de niveau de susceptibilité : "
        "l'application affiche « **Hors corridor** », jamais une valeur inventée.\n"
        "- **Sentinel-1** n'est cité comme source possible du modèle ML que si la "
        "Géoinformation le confirme : aucune donnée radar n'est utilisée à ce stade."
    )

# --- Routes sensibles (Pack 3) ---------------------------------------------
section(
    "Routes sensibles (Pack 3)",
    "Colonnes de la table et limites d'interprétation.",
)
with panel("Table `troncons_risque_jointure.csv`"):
    st.markdown(
        "La table associe chaque arête orientée du graphe à ses indicateurs de "
        "terrain. Les clés `(u, v, key)` correspondent exactement aux arêtes du "
        "réseau OSM ; une route à double sens apparaît donc deux fois."
    )
    st.dataframe(
        {
            "Colonne": [
                "u, v, key",
                "name, ref, highway",
                "longueur_m",
                "susc_sig_niveau",
                "dist_oued_m",
                "croise_oued",
                "s1_freq_max",
                "s1_inonde",
                "point_sensible",
                "motif_risque",
            ],
            "Contenu": [
                "Identifiant de l'arête orientée dans le graphe",
                "Nom, référence et type de route OSM",
                "Longueur du tronçon en mètres",
                "Niveau de susceptibilité SIG (non utilisé seul par le Pack 3)",
                "Distance au cours d'eau le plus proche, en mètres",
                "Croisement d'oued (oui/non)",
                "Fréquence maximale des détections Sentinel-1",
                "Crue Sentinel-1 historique (oui/non)",
                "Arête retenue comme route sensible",
                "Motif lisible fourni par la Géoinformation",
            ],
        },
        hide_index=True,
        width="stretch",
    )
    st.markdown(
        "- **Le niveau `susc_sig_niveau` n'est jamais utilisé seul** : 69 % des "
        "arêtes du réseau sont classées « Très élevé », ce qui ne permet pas de "
        "distinguer les routes sensibles. Le score Pack 3 repose d'abord sur "
        "`point_sensible`, puis sur `s1_inonde` ou `croise_oued`."
    )
    st.markdown(
        "- **`s1_inonde` n'est pas une validation indépendante du modèle ML** : "
        "il provient des mêmes détections Sentinel-1 que les labels "
        "d'apprentissage du modèle. Les deux informations ne doivent pas être "
        "présentées comme deux sources indépendantes.\n"
        "- **Les chiffres sont en arêtes orientées** : le fichier réel compte "
        "44 213 lignes et le GeoJSON 377 features, mais une route à double sens "
        "représente un seul tronçon physique. Les compteurs de l'interface "
        "précisent quand ils parlent de tronçons physiques.\n"
        "- **Fichiers optionnels** : sans `data/gis/troncons_risque_jointure.csv`, "
        "la couche, le scénario et les compteurs Pack 3 ne sont pas affichés ; "
        "le reste de la plateforme continue de fonctionner normalement."
    )

# --- Démarche -------------------------------------------------------------
section("Démarche", "De la donnée brute à l'aide à la décision.")
with panel("Schéma de la démarche"):
    st.graphviz_chart(
        f"""
    digraph G {{
        rankdir=LR;
        node [shape=box, style="rounded,filled", fillcolor="{PALETTE['surface']}", color="{PALETTE['steel']}", fontcolor="{PALETTE['oxford']}"];
        edge [color="{PALETTE['steel']}"];
        Donnees [label="Données"];
        Suscept [label="Susceptibilité"];
        Vuln [label="Vulnérabilité\\nroutière"];
        Access [label="Accessibilité"];
        Decision [label="Aide à la\\ndécision"];
            Donnees -> Suscept -> Vuln -> Access -> Decision;
        }}
        """
    )

# --- Vitesses par type de route -------------------------------------------
section(
    "Hypothèses — vitesses par type de route",
    "Temps de trajet estimés, non mesurés sur le terrain.",
)
with panel("Vitesses estimées par type de route"):
    st.caption(
        "Temps de trajet estimés à partir de vitesses par type de route "
        "(valeurs lues depuis speeds.py, non recopiées). Les bretelles "
        "(`*_link`) reprennent 60 % de la vitesse de leur route parente, "
        "bornée entre 30 et 60 km/h."
    )
    st.dataframe(
        {"Type de route": [row[0] for row in speeds_table()],
         "Vitesse (km/h)": [row[1] for row in speeds_table()]},
        hide_index=True,
        width="stretch",
    )

# --- Modèle ML V2 ---------------------------------------------------------
section("Modèle Random Forest V2", "Susceptibilité spatiale issue du modèle.")
with panel("Modèle V2"):
    st.markdown(
        "- Scores continus et classification au seuil 0,50 (voir page "
        "Susceptibilité ML).\n"
        "- Labels d'apprentissage issus de détections Sentinel-1.\n"
        "- Les scores ne sont pas des probabilités calibrées.\n"
        "- Pas de prévision d'événement futur ni de flux en direct."
    )

callout(
    "Résultat de modèle, exploratoire : cartographie de susceptibilité, "
    "pas de prévision.",
    "demonstration",
)

# --- Limites --------------------------------------------------------------
section("Limites", "Ce que les données de terrain ne permettent pas de conclure.")
with panel("Limites de lecture"):
    st.markdown(
        "- Les points de précision « ville » sont approximatifs ; la validation "
        "s'appuie surtout sur les points exacts et de quartier.\n"
        "- Ces points servent à interpréter et à contrôler la carte, pas à "
        "entraîner un modèle : le filtre de validation de FloodMap, désactivé "
        "par défaut, ne restreint l'affichage qu'à la demande."
    )

section("Limites connues", "Points à confirmer et limites de l'application.")
with panel("Limites connues"):
    st.markdown(
        "- Population des villages non renseignée dans data/villages.csv "
        "(affichée « n.c. »).\n"
        "- Coordonnées de l'Hôpital de Tétouan à confirmer avec la "
        "Géoinformation.\n"
        "- Numéros d'urgence à vérifier auprès de la Protection civile.\n"
        "- Les ponts desservant uniquement une destination de référence (port "
        "de Tanger Med) sont exclus du classement des tronçons critiques mais "
        "restent simulables.\n"
        "- Le classement et les scores de risque sont mis en cache sur disque ; "
        "les caches sont fournis ; après toute modification de données, relancer python scripts/prechauffer_cache.py (~20 s) ; commande : "
        "python scripts/prechauffer_cache.py.\n"
        "- Quand les données réelles de la Géoinformation ou du ML sont "
        "absentes, l'application affiche des données de démonstration signalées "
        "par un badge."
    )

# --- Retrait d'un signalement ---------------------------------------------
section(
    "Demander le retrait d'un signalement",
    "Procédure de retrait d'un point publié.",
)
with panel("Retrait"):
    st.markdown(
        "**À compléter** — la procédure de demande de retrait d'un signalement "
        "publié n'est pas encore définie. Contactez l'administration pour toute "
        "demande en attendant."
    )

# --- Crédits et licences ---------------------------------------------------
section("Crédits et licences", "Fonds de carte et données réutilisés.")
with panel("Fonds de carte et données"):
    st.markdown(
        "- **OpenStreetMap** — réseau routier et fonds : licence ODbL, "
        "attribution obligatoire.\n"
        "- **Fond « Neutre » (Esri World Light Gray Base)** : fond gris clair sans "
        "clé API ; attribution Esri (licence à confirmer).\n"
        "- **Fond « Plan » (OpenStreetMap)** : tuiles OSM, licence ODbL.\n"
        "- **Fond « Relief » (OpenTopoMap)** : © OpenTopoMap, licence CC-BY-SA "
        "(à confirmer).\n"
        "- **Fond « Satellite » (Esri World Imagery)** : Tiles © Esri — licence à "
        "confirmer.\n"
        "- **Géoinformation** — emprise du corridor, susceptibilité SIG et ML : "
        "données fournies (Pack 1) ; licence à confirmer.\n"
        "- **Esri Living Atlas** : données complémentaires, licence à confirmer."
    )

# --- Téléchargements ------------------------------------------------------
section("Téléchargements", "Données utilisées par la plateforme, en CSV et GeoJSON.")
graph = load_graph(warn=False)
villages = load_villages()
evenements = load_flood_events()

fictif = (
    not evenements.empty
    and evenements["source"].astype(str).str.lower().str.contains("fictif").any()
)
if fictif:
    callout(
        "Points d'inondation de démonstration : à remplacer par les événements "
        "réels de la presse",
        "demonstration",
    )

with panel("Fichiers disponibles"):
    if fictif:
        st.caption(
            "Les points d'inondation fournis sont des exemples fictifs "
            "(source « Exemple fictif (à remplacer) ») tant qu'ils ne sont pas "
            "remplacés par de vrais événements géolocalisés à partir de la presse."
        )
    else:
        st.caption(
            f"{len(evenements)} points d'inondation réels, géolocalisés à partir "
            "de la presse ; la source de chaque point est citée sur la carte."
        )
    if is_available():
        st.caption(
            "Susceptibilité : polygones fournis par la Géoinformation "
            "(un niveau par emprise), conservés en géométrie complète pour les "
            "calculs et simplifiés pour l'affichage."
        )
    col_csv, col_geojson = st.columns(2)
    with col_csv:
        st.download_button(
            "Villages (CSV)",
            data=villages.to_csv(index=False).encode("utf-8-sig"),
            file_name="villages.csv",
            mime="text/csv",
            width="stretch",
        )
        st.download_button(
            "Points d'inondation (CSV)",
            data=evenements.to_csv(index=False).encode("utf-8-sig"),
            file_name="flood_events.csv",
            mime="text/csv",
            width="stretch",
        )
    with col_geojson:
        st.download_button(
            "Classement critique (CSV)",
            data=ranking_csv_bytes(),
            file_name="ranking_cache.csv",
            mime="text/csv",
            width="stretch",
        )
        st.download_button(
            "Réseau (GeoJSON)",
            data=network_geojson(graph),
            file_name="network.geojson",
            mime="application/geo+json",
            width="stretch",
        )
