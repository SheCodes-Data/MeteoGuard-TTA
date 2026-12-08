# MeteoGuard TTA — état de départ backend

Date : 8 décembre 2026.

## 1. Sauvegarde

Sauvegarde créée dans :

`C:\Users\hp\.config\freebuff-desktop\local-projects\da90dd10-f7b0-419f-9dc8-441859d975c8\meteoguard_backup_avant_backend`

- fichiers copiés : **233** ;
- taille : **85,6 Mo** ;
- exclusion : `.venv` et `data/osmnx_cache`.

La première tentative de copie a échoué parce que le `.venv` se trouve dans
`meteoguard/` et non à la racine du workspace. La copie finale a été réalisée
juste après le pytest de référence, avant toute modification backend.

## 2. Pytest complet de référence

Commande :

```text
.venv/Scripts/python.exe -m pytest -q
```

Résultat :

```text
273 passed in 216.13s (0:03:36)
```

Durée mesurée par la commande : **218 s** (temps de lancement inclus).

## 3. État des données

Commande :

```text
.venv/Scripts/python.exe scripts/check_data.py
```

Sortie :

```text
MeteoGuard TTA — état des données
==============================================================================
  PRÉSENT  data/graph.graphml  (25.8 Mo)
           Graphe routier OpenStreetMap
           Si absent : graphe de démonstration et bandeau jaune
  PRÉSENT  data/villages.csv  (555 o)
           Villages suivis (nom, lat, lon, population)
           Si absent : aucun village suivi
  PRÉSENT  data/flood_events.csv  (3.7 Ko)
           Points d'inondation documentés
           Si absent : aucun point d'inondation affiché
  PRÉSENT  data/gis/corridor_tta.geojson  (9.3 Ko)
           Emprise du corridor TTA
           Si absent : contour du corridor masqué
  PRÉSENT  data/gis/susceptibilite_sig.geojson  (907.6 Ko)
           Susceptibilité SIG multicritère
           Si absent : zones circulaires de démonstration
  PRÉSENT  data/gis/troncons_risque_jointure.csv  (3.8 Mo)
           Table des routes sensibles (Pack 3)
           Si absent : couche Routes sensibles masquée et scénario Pack 3 absent
  PRÉSENT  data/gis/points_sensibles_routes.geojson  (362.1 Ko)
           GeoJSON des routes sensibles (Pack 3)
           Si absent : couche GeoJSON Pack 3 masquée
  ABSENT   data/gis/susceptibilite_ml.geojson
           Susceptibilité Machine learning finale
           Repli : version provisoire utilisée avec la mention « provisoire », sinon démonstration
  PRÉSENT  data/gis/susceptibilite_ml_provisoire.geojson  (907.7 Ko)
           Susceptibilité Machine learning provisoire
           Rôle : utilisé avec la mention « provisoire »
           Si absent : modèle final si présent, sinon démonstration
  PRÉSENT  data/ml/  (975.2 Ko)
           Rasters du score Machine learning
           Si absent : score raster ML masqué ; la couche de susceptibilité reste disponible
==============================================================================
Aucun fichier n'est obligatoire : l'application démarre toujours avec les
replis indiqués.
==============================================================================
Rattachements à vérifier (distance > seuil) :
  - village « Allyene » : 1278 m — rattachement à vérifier
  - village « Mallalienne » : 1004 m — rattachement à vérifier
  - village « Bni Idder » : 2058 m — rattachement à vérifier
```
