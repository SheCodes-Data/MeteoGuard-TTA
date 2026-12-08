<<<<<<< HEAD
# MeteoGuard TTA — guide backend

Plateforme en français qui mesure ce qu'une inondation coupe sur l'axe
**Tanger Med → Tétouan** : routes coupées, villages isolés et minutes de détour.
Ce document décrit le backend, les données attendues et les commandes utiles
pour reprendre le projet.

## 1. Structure de `src/`

```text
app.py                  point d'entrée Streamlit et navigation
pages/                  une page Streamlit par onglet (interface uniquement)
src/
├── roads/              moteur routier, sans Streamlit
│   ├── graph.py        chargement GraphML, cache pickle, villages, rattachement
│   ├── speeds.py       vitesses par type de route et temps de trajet
│   ├── travel.py       plus court chemin et fermetures
│   ├── simulator.py    impact d'une fermeture (tableau et indicateurs)
│   ├── detour.py       itinéraire alternatif
│   ├── ranking.py      classement des tronçons critiques et scénarios
│   ├── risk.py         RoadRisk Score et routes sensibles (Pack 3)
│   └── stats.py        résumé du réseau, parts de réseau et temps depuis un village
├── warmup.py           préchauffage réutilisable des caches
├── gis/loader.py       lecture des GeoJSON/CSV de la Géoinformation
├── demo/               données de démonstration (flood.py, model.py, reports.py)
├── ml/                 lecture raster du score ML (rasterio, sans Streamlit)
├── routing/            façade stable pour l'interface
├── database/           signalements SQLite (database.py, reports.py)
│   └── storage.py      interface de stockage (adaptateur SQLite)
└── ui/                 style, cartes Folium, calques, exports
scripts/                build_graph, check_data, check_join, check_graph,
                        bench_engine, demo_engine, export_edges, package
tests/                  tests unitaires et d'intégration du moteur
tests_pages/            exécution réelle des pages Streamlit
data/                   données d'entrée et caches générés
```

Les pages ne contiennent pas de logique métier : elles appellent `src/`.
Le moteur (`src/roads`) ne dépend ni de Streamlit ni de Folium.

## 2. Données attendues et provenance

Aucun fichier n'est obligatoire : l'application démarre toujours avec un repli
explicite (graphe de démonstration, couche masquée, liste vide). Pour connaître
l'état réel de votre copie :

```bash
python scripts/check_data.py
```

| Fichier | Contenu et provenance | Si absent |
|---|---|---|
| `data/graph.graphml` | Réseau routier OpenStreetMap, généré par `scripts/build_graph.py` (OSMnx) | Graphe de démonstration et bandeau jaune |
| `data/villages.csv` | Villages suivis, fournis par la Géoinformation : `nom, lat, lon, population` (`population` facultative) | Aucun village suivi |
| `data/flood_events.csv` | Points d'inondation documentés par la presse : `date, lieu, lat, lon, type, source` (+ `source_url`, `precision` facultatives) | Aucun point affiché |
| `data/gis/corridor_tta.geojson` | Emprise du corridor TTA (Géoinformation) | Contour masqué, tous les tronçons évalués |
| `data/gis/susceptibilite_sig.geojson` | Susceptibilité SIG multicritère, champ `niveau` | Zones circulaires de démonstration |
| `data/gis/susceptibilite_ml.geojson` | Susceptibilité Machine learning **finale** | Version provisoire, sinon démonstration |
| `data/gis/susceptibilite_ml_provisoire.geojson` | Modèle ML provisoire, utilisé seulement sans fichier final et signalé « provisoire » | Démonstration |
| `data/gis/troncons_risque_jointure.csv` | Table des routes sensibles (Pack 3) | Couche « Routes sensibles » et scénario Pack 3 masqués |
| `data/gis/points_sensibles_routes.geojson` | GeoJSON des routes sensibles (Pack 3) | Couche GeoJSON Pack 3 masquée |
| `data/ml/*.tif` | Rasters du score ML (lecture seule) | Score raster masqué |

Les caches `data/ranking_cache.csv`, `data/road_risk_scores.json` et
`data/graph.pkl` ne sont pas livrés dans le dépôt : lancer une fois
`python scripts/prechauffer_cache.py` avant la démonstration. Le préchauffage
mesuré est de 8,4 s à froid et 1,9 s à chaud (hors lancement Python).

## 3. Installation

```bash
python -m venv .venv
# Windows
.venv/Scripts/python.exe -m pip install -r requirements.txt
# Linux / macOS
.venv/bin/python -m pip install -r requirements.txt
```

## 4. Commandes

Remplacer `.venv/Scripts/python.exe` par `.venv/bin/python` sous Linux/macOS.

```bash
# État des données et replis, avec contrôle de jointure
.venv/Scripts/python.exe scripts/check_data.py

# Contrôle détaillé de la jointure Géoinformation
.venv/Scripts/python.exe scripts/check_join.py

# Construire le graphe réel depuis OpenStreetMap (optionnel)
.venv/Scripts/python.exe scripts/build_graph.py

# Diagnostic du graphe chargé
.venv/Scripts/python.exe scripts/check_graph.py

# Mesures du moteur, écrites dans data/bench_results.txt avec la date
.venv/Scripts/python.exe scripts/bench_engine.py

# Tests unitaires et d'intégration
.venv/Scripts/python.exe -m pytest -q

# Exécution réelle des pages Streamlit (plus lent)
.venv/Scripts/python.exe -m pytest tests_pages -q

# Créer dist/meteoguard.zip sans caches, secrets ni données locales
.venv/Scripts/python.exe scripts/package.py

# Préchauffer les caches avant la démonstration
.venv/Scripts/python.exe scripts/prechauffer_cache.py

# Lancer l'application
.venv/Scripts/python.exe -m streamlit run app.py
```

Le ZIP produit contient un dossier racine `meteoguard/`. Il exclut
`data/processed`, `data/uploads`, `data/ranking_cache.csv`,
`data/bench_results.txt`, `.venv`, `__pycache__`, `*.db`, les photos de
signalement et les exports locaux.

## 4bis. Mot de passe administrateur

Pour accéder à l'onglet Administration, définir la variable d'environnement
`METEOGUARD_ADMIN_PASSWORD` dans la même fenêtre avant de lancer Streamlit :

```powershell
# PowerShell
$env:METEOGUARD_ADMIN_PASSWORD="votre_mot_de_passe"
```

```cmd
# cmd
set METEOGUARD_ADMIN_PASSWORD=votre_mot_de_passe
```

```bash
# puis
python -m streamlit run app.py
```

Alternative : créer `.streamlit/secrets.toml` avec :

```toml
ADMIN_PASSWORD = "..."
```

## 5. Comportement et robustesse

- **Graphe absent ou illisible** : graphe de démonstration, bandeau
  d'avertissement, aucune trace Python à l'écran.
- **GeoJSON ou CSV invalide** : avertissement, couche vide ou masquée ; les
  autres couches restent utilisables.
- **Graphe sans `travel_time`** : les temps sont recalculés automatiquement
  (`ensure_travel_times`) avant tout Dijkstra.
- **Village hors graphe ou destination injoignable** : le trajet est marqué
  « Non desservi » ou « Isolé de cette destination », sans exception.
- **Classement critique** : mis en cache dans `data/ranking_cache.csv`. La
  signature inclut la version de l'algorithme, le SHA-256 du GraphML, les
  villages, les destinations et les vitesses. Un cache dont la signature
  diffère n'est jamais relu ; le premier calcul affiche un spinner « Calcul du
  classement des tronçons critiques… ».
- **Couche ML** : `susceptibilite_ml.geojson` est prioritaire ; en son absence
  seulement, `susceptibilite_ml_provisoire.geojson` est utilisé avec la mention
  « provisoire ».

## 5bis. Limites connues

- Population des villages non renseignée dans data/villages.csv (affichée « n.c. »).
- Coordonnées de l'Hôpital de Tétouan à confirmer avec la Géoinformation.
- Numéros d'urgence à vérifier auprès de la Protection civile.
- Les ponts desservant uniquement une destination de référence (port de Tanger Med) sont exclus du classement des tronçons critiques mais restent simulables.
- Les caches ne sont pas livrés : lancer `python scripts/prechauffer_cache.py` avant la démonstration (8,4 s à froid, 1,9 s à chaud mesurés).
- Quand les données réelles de la Géoinformation ou du ML sont absentes, l'application affiche des données de démonstration signalées par un badge.
- Décision 11.3 : aucun découpage de code n'a été appliqué ; voir `docs/dette_technique.md`.
- État final mesuré : `docs/backend_etat_final.md`.

## 6. Tests de référence

```text
pytest -q                 tests du moteur, des données et du packaging
pytest tests_pages -q     exécution des pages dans un vrai runtime Streamlit
```

Les tests ne créent ni ne modifient les données réelles. Les fixtures Pack 3
sont dans `tests/data/`.
=======
# MeteoGuard-TTA
Plateforme d'intelligence territoriale : susceptibilité aux inondations, impact sur le réseau routier et signalements citoyens sur l'axe Tanger Med – Tétouan.
>>>>>>> 187d94439b17556a55b9d6975cc98bc9dff907d3
