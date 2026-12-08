"""Vue 3D de la Vue d'ensemble — MapLibre GL JS + tuiles OpenFreeMap.

Gratuit et sans clé API : le fond vient du style public « liberty » d'OpenFreeMap
(bâtiments extrudés en relief) et MapLibre GL JS est chargé depuis un CDN.
Tous les GeoJSON du projet sont déjà en WGS84 (CRS84) : ils sont injectés tels
quels dans la page, sans reprojection.

Ce module ne dépend ni de Streamlit ni de Folium pour construire la page
(``construire_html_3d``) ; ``afficher_carte_3d`` n'est qu'une fine enveloppe
autour de ``streamlit.components.v1.html``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

import pandas as pd

#: Style vectoriel public d'OpenFreeMap (aucune clé API).
STYLE_URL: Final[str] = "https://tiles.openfreemap.org/styles/liberty"
#: MapLibre GL JS, version figée (CDN public, aucune clé).
MAPLIBRE_JS: Final[str] = "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js"
MAPLIBRE_CSS: Final[str] = "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css"

#: Centre de repli (Tétouan / Martil) si aucune donnée n'est lisible.
CENTRE_DEFAUT: Final[tuple[float, float]] = (-5.368, 35.578)
INCLINAISON_3D: Final[int] = 55
ORIENTATION_3D: Final[int] = -20
#: Décimales conservées sur les coordonnées (~1 m) pour alléger la page.
DECIMALES: Final[int] = 5

#: Fichiers optionnels : absents, la couche correspondante est simplement omise.
FICHIER_ROUTES: Final[str] = "points_sensibles_routes.geojson"
FICHIER_OUEDS: Final[str] = "oueds_corridor.geojson"
FICHIER_EQUIPEMENTS: Final[str] = "equipements.geojson"
FICHIER_CORRIDOR: Final[str] = "corridor_tta.geojson"
FICHIER_SUSCEPTIBILITE: Final[str] = "susceptibilite_sig.geojson"


def _arrondir(coordonnees: Any) -> Any:
    """Arrondit récursivement les coordonnées d'une géométrie GeoJSON."""
    if isinstance(coordonnees, (list, tuple)):
        if coordonnees and isinstance(coordonnees[0], (int, float)):
            return [round(float(valeur), DECIMALES) for valeur in coordonnees[:2]]
        return [_arrondir(element) for element in coordonnees]
    return coordonnees


def lire_geojson(chemin: Path, *, proprietes: tuple[str, ...] | None = None) -> dict | None:
    """Lit un GeoJSON WGS84 et le renvoie allégé, ou ``None`` s'il est inutilisable.

    ``proprietes`` limite les attributs conservés (None = tous).
    """
    try:
        if not chemin.is_file():
            return None
        brut = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(brut, dict) or not isinstance(brut.get("features"), list):
        return None
    entites: list[dict] = []
    for entite in brut["features"]:
        if not isinstance(entite, dict):
            continue
        geometrie = entite.get("geometry")
        if not isinstance(geometrie, dict) or "coordinates" not in geometrie:
            continue
        attributs = entite.get("properties") or {}
        if proprietes is not None:
            attributs = {cle: attributs.get(cle) for cle in proprietes if cle in attributs}
        entites.append(
            {
                "type": "Feature",
                "properties": attributs,
                "geometry": {
                    "type": geometrie.get("type"),
                    "coordinates": _arrondir(geometrie["coordinates"]),
                },
            }
        )
    if not entites:
        return None
    return {"type": "FeatureCollection", "features": entites}


def _points(table: pd.DataFrame | None, colonnes: tuple[str, ...]) -> dict | None:
    """Convertit un tableau (lat, lon, …) en GeoJSON de points WGS84."""
    if table is None or table.empty or not {"lat", "lon"} <= set(table.columns):
        return None
    entites: list[dict] = []
    for ligne in table.to_dict("records"):
        try:
            lat, lon = float(ligne["lat"]), float(ligne["lon"])
        except (TypeError, ValueError):
            continue
        if lat != lat or lon != lon:  # NaN
            continue
        attributs = {
            cle: ("" if ligne.get(cle) is None or ligne.get(cle) != ligne.get(cle) else str(ligne.get(cle)))
            for cle in colonnes
        }
        entites.append(
            {
                "type": "Feature",
                "properties": attributs,
                "geometry": {"type": "Point", "coordinates": [round(lon, DECIMALES), round(lat, DECIMALES)]},
            }
        )
    return {"type": "FeatureCollection", "features": entites} if entites else None


def _emprise(*collections: dict | None) -> list[list[float]] | None:
    """Emprise [[ouest, sud], [est, nord]] de plusieurs FeatureCollection."""
    xs: list[float] = []
    ys: list[float] = []

    def parcourir(c: Any) -> None:
        if isinstance(c, list) and c:
            if isinstance(c[0], (int, float)):
                xs.append(c[0])
                ys.append(c[1])
            else:
                for element in c:
                    parcourir(element)

    for collection in collections:
        if collection:
            for entite in collection["features"]:
                parcourir(entite["geometry"]["coordinates"])
    if not xs:
        return None
    return [[min(xs), min(ys)], [max(xs), max(ys)]]


def charger_donnees_3d(
    *,
    villages: pd.DataFrame | None = None,
    evenements: pd.DataFrame | None = None,
    repertoire: Path | None = None,
) -> dict[str, dict | None]:
    """Rassemble les couches de la vue 3D (``None`` quand un fichier manque)."""
    if repertoire is None:
        from src.gis.loader import DATA_GIS_DIR  # import tardif : module léger

        repertoire = DATA_GIS_DIR
    dossier = Path(repertoire)
    return {
        "routes": lire_geojson(
            dossier / FICHIER_ROUTES,
            proprietes=("name", "highway", "motif_risque", "s1_inonde", "croise_oued", "susc_sig_niveau"),
        ),
        "oueds": lire_geojson(dossier / FICHIER_OUEDS),
        "equipements": lire_geojson(dossier / FICHIER_EQUIPEMENTS),
        "corridor": lire_geojson(dossier / FICHIER_CORRIDOR, proprietes=()),
        "susceptibilite": lire_geojson(dossier / FICHIER_SUSCEPTIBILITE, proprietes=("niveau",)),
        "villages": _points(villages, ("nom",)),
        "evenements": _points(evenements, ("lieu", "date")),
    }


_MODELE: Final[str] = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="__CSS__">
<style>
  html, body { margin:0; height:100%; font-family: system-ui, sans-serif; }
  #map { position:absolute; inset:0; }
  .barre { position:absolute; top:10px; left:10px; z-index:2; display:flex; gap:6px;
           background:#fff; border:1px solid #E5E7EB; border-radius:10px; padding:4px;
           box-shadow:0 1px 4px rgba(2,18,47,.18); }
  .barre button { border:0; background:transparent; color:#23354D; font-weight:600;
                  padding:6px 14px; border-radius:7px; cursor:pointer; font-size:13px; }
  .barre button.actif { background:#23354D; color:#fff; }
  .legende { position:absolute; bottom:22px; left:10px; z-index:2; background:#fff;
             border:1px solid #E5E7EB; border-radius:10px; padding:8px 10px; font-size:12px;
             color:#02122F; box-shadow:0 1px 4px rgba(2,18,47,.18); line-height:1.6; }
  .legende i { display:inline-block; width:18px; height:4px; margin-right:6px; vertical-align:middle; }
  .legende .pt { width:9px; height:9px; border-radius:50%; }
  .message { position:absolute; inset:0; z-index:3; display:none; align-items:center;
             justify-content:center; text-align:center; padding:24px; background:#F8F9FB;
             color:#23354D; font-size:14px; }
</style></head>
<body>
<div id="map"></div>
<div class="barre" role="group" aria-label="Mode d'affichage">
  <button id="b2d" type="button">2D</button>
  <button id="b3d" type="button" class="actif">3D</button>
</div>
<div class="legende">
  <div><i style="background:#d73027"></i>Route sensible — crue Sentinel-1</div>
  <div><i style="background:#fc8d59"></i>Route sensible — croisement d'oued</div>
  <div><i style="background:#1f78b4"></i>Oued</div>
  <div><i class="pt" style="background:#23354D"></i>Villages suivis</div>
  <div><i class="pt" style="background:#d73027"></i>Points d'inondation</div>
</div>
<div class="message" id="message">La carte 3D n'a pas pu être chargée (connexion requise pour
les tuiles OpenFreeMap et MapLibre). Utilisez la carte 2D ci-dessus.</div>
<script src="__JS__"></script>
<script>
const DONNEES = __DONNEES__;
const STYLE = "__STYLE__";
const INCLINAISON = __INCLINAISON__, ORIENTATION = __ORIENTATION__;
const EMPRISE = __EMPRISE__, CENTRE = __CENTRE__;

if (typeof maplibregl === "undefined") {
  document.getElementById("message").style.display = "flex";
} else {
  const map = new maplibregl.Map({
    container: "map", style: STYLE, center: CENTRE, zoom: 10.5,
    pitch: INCLINAISON, bearing: ORIENTATION, antialias: true, attributionControl: true
  });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
  map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-right");
  map.on("error", () => {});

  function ajouter(id, donnees) {
    if (donnees) map.addSource(id, { type: "geojson", data: donnees });
    return !!donnees;
  }

  map.on("load", () => {
    if (EMPRISE) map.fitBounds(EMPRISE, { padding: 50, pitch: INCLINAISON, bearing: ORIENTATION, duration: 0, maxZoom: 14 });

    if (ajouter("susceptibilite", DONNEES.susceptibilite)) {
      map.addLayer({ id: "susceptibilite-fill", type: "fill", source: "susceptibilite",
        paint: { "fill-opacity": 0.22, "fill-color": ["match", ["get", "niveau"],
          "Très élevé", "#23354D", "Élevé", "#5F7EA8", "Moyen", "#A9BCD4", "#C9D5E4"] } });
    }
    if (ajouter("corridor", DONNEES.corridor)) {
      map.addLayer({ id: "corridor-ligne", type: "line", source: "corridor",
        paint: { "line-color": "#23354D", "line-width": 1.5, "line-dasharray": [3, 2] } });
    }
    if (ajouter("oueds", DONNEES.oueds)) {
      map.addLayer({ id: "oueds-ligne", type: "line", source: "oueds",
        paint: { "line-color": "#1f78b4", "line-width": 2.2 } });
    }
    if (ajouter("routes", DONNEES.routes)) {
      map.addLayer({ id: "routes-sensibles-layer", type: "line", source: "routes",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": ["case", ["==", ["get", "s1_inonde"], true], "#d73027", "#fc8d59"],
                 "line-width": ["interpolate", ["linear"], ["zoom"], 9, 2, 14, 4.5] } });
      const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
      map.on("mousemove", "routes-sensibles-layer", (e) => {
        map.getCanvas().style.cursor = "pointer";
        const p = e.features[0].properties;
        const div = document.createElement("div");
        const t = document.createElement("strong"); t.textContent = p.name || "Route sans nom";
        div.appendChild(t);
        if (p.motif_risque) { div.appendChild(document.createElement("br")); div.appendChild(document.createTextNode(p.motif_risque)); }
        popup.setLngLat(e.lngLat).setDOMContent(div).addTo(map);
      });
      map.on("mouseleave", "routes-sensibles-layer", () => { map.getCanvas().style.cursor = ""; popup.remove(); });
    }
    if (ajouter("equipements", DONNEES.equipements)) {
      map.addLayer({ id: "equipements-points", type: "circle", source: "equipements",
        paint: { "circle-radius": 5, "circle-color": "#2EC4B6", "circle-stroke-color": "#fff", "circle-stroke-width": 1.5 } });
    }
    if (ajouter("evenements", DONNEES.evenements)) {
      map.addLayer({ id: "evenements-points", type: "circle", source: "evenements",
        paint: { "circle-radius": 6, "circle-color": "#d73027", "circle-stroke-color": "#fff", "circle-stroke-width": 1.5 } });
    }
    if (ajouter("villages", DONNEES.villages)) {
      map.addLayer({ id: "villages-points", type: "circle", source: "villages",
        paint: { "circle-radius": 7, "circle-color": "#23354D", "circle-stroke-color": "#fff", "circle-stroke-width": 2 } });
      map.addLayer({ id: "villages-noms", type: "symbol", source: "villages",
        layout: { "text-field": ["get", "nom"], "text-offset": [0, 1.2], "text-size": 12,
                  "text-font": ["Noto Sans Bold"] },
        paint: { "text-color": "#02122F", "text-halo-color": "#fff", "text-halo-width": 1.5 } });
    }
  });

  const b2d = document.getElementById("b2d"), b3d = document.getElementById("b3d");
  function regler(mode3d) {
    b3d.classList.toggle("actif", mode3d);
    b2d.classList.toggle("actif", !mode3d);
    map.easeTo({ pitch: mode3d ? INCLINAISON : 0, bearing: mode3d ? ORIENTATION : 0, duration: 600 });
  }
  b2d.addEventListener("click", () => regler(false));
  b3d.addEventListener("click", () => regler(true));
}
</script></body></html>
"""


def construire_html_3d(donnees: dict[str, dict | None]) -> str:
    """Construit la page autonome MapLibre (chaîne HTML)."""
    emprise = _emprise(donnees.get("routes"), donnees.get("oueds"), donnees.get("corridor"))
    if emprise is not None:
        centre = [(emprise[0][0] + emprise[1][0]) / 2, (emprise[0][1] + emprise[1][1]) / 2]
    else:
        centre = list(CENTRE_DEFAUT)
    charge = json.dumps(donnees, ensure_ascii=False, separators=(",", ":"))
    # Une chaîne JSON ne doit jamais pouvoir fermer la balise <script>.
    charge = charge.replace("</", "<\\/")
    page = _MODELE
    for cle, valeur in (
        ("__CSS__", MAPLIBRE_CSS),
        ("__JS__", MAPLIBRE_JS),
        ("__STYLE__", STYLE_URL),
        ("__INCLINAISON__", str(INCLINAISON_3D)),
        ("__ORIENTATION__", str(ORIENTATION_3D)),
        ("__EMPRISE__", json.dumps(emprise)),
        ("__CENTRE__", json.dumps(centre)),
        ("__DONNEES__", charge),
    ):
        page = page.replace(cle, valeur)
    return page


def afficher_carte_3d(html: str, hauteur: int = 560) -> None:
    """Affiche la page MapLibre dans la page Streamlit."""
    import streamlit.components.v1 as components

    components.html(html, height=hauteur, scrolling=False)
