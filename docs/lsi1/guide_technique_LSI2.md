# Guide technique d'intégration
## MeteoGuard-TTA — Développement de l'interface Streamlit

### 1. Environnement du projet

Le projet MeteoGuard-TTA utilise Python et un modèle de Machine Learning Random Forest V2.

L'interface Streamlit doit exploiter les fichiers déjà préparés dans le dossier de transmission.

L'application doit fonctionner indépendamment du dossier de développement original.

### 2. Architecture des données

Les fichiers principaux à exploiter sont :

| Fichier | Rôle |
|---|---|
| `score_detection_sentinel1_v2.tif` | Raster des scores continus produits par le modèle |
| `classe_detection_sentinel1_v2.tif` | Classification initiale avec un seuil de 0,50 |
| `variables_explicatives_30m.tif` | Raster multibande des variables explicatives |
| `modele_random_forest_v2.joblib` | Modèle Random Forest V2 entraîné |

Les chemins doivent être construits relativement à la racine de l'application, et non à partir de chemins absolus propres à l'ordinateur du développeur.

### 3. Caractéristiques géospatiales

Les rasters de prédiction possèdent les caractéristiques suivantes :

- Dimensions : 1064 lignes × 1399 colonnes.
- Système de coordonnées : EPSG:32630 (WGS 84 / UTM zone 30N).
- Résolution : 30 mètres.
- Emprise :
  - Gauche : 262680.
  - Droite : 294600.
  - Bas : 3936090.
  - Haut : 3978060.

Les deux rasters de prédiction utilisent la même grille spatiale.

Il faut conserver leur géoréférencement lors de l'affichage et éviter toute déformation spatiale.

Si la bibliothèque cartographique choisie nécessite un autre système de coordonnées, effectuer une reprojection adaptée sans modifier les fichiers sources.

### 4. Raster des scores

Fichier : `score_detection_sentinel1_v2.tif`

Caractéristiques :
- Type : Float32.
- Valeurs valides comprises entre 0 et 1.
- Valeur NoData : -9999.
- Nombre de pixels valides : 862851.
- Nombre de pixels NoData : 625685.
- Score minimum : 0.
- Score maximum : 1.
- Score moyen : environ 0,03569.

Le raster contient les scores calculés par le Random Forest V2.

Ces scores ne doivent pas être présentés comme des probabilités calibrées d'inondation.

### 5. Raster de classification initiale

Fichier : `classe_detection_sentinel1_v2.tif`

Caractéristiques :
- Type : UInt8.
- Classe 0 : score inférieur au seuil de 0,50.
- Classe 1 : score supérieur ou égal au seuil de 0,50.
- Valeur NoData : 255.

Avec le seuil initial de 0,50 :
- Classe 0 : 836728 pixels.
- Classe 1 : 26123 pixels.
- Total des pixels valides : 862851.

La classification initiale a été vérifiée par comparaison avec le raster des scores : aucune différence n'a été détectée.

### 6. Gestion du seuil interactif

Le seuil doit être modifiable depuis l'interface Streamlit.

Le principe de calcul est :

`classe = 1 si score >= seuil, sinon classe = 0`

La classification dynamique doit être recalculée directement à partir du raster des scores.

Il ne faut pas :
- Réentraîner le modèle lors d'un changement de seuil.
- Recalculer les scores du modèle.
- Modifier le raster original des scores.
- Écraser le raster de classification initial.

Le résultat dynamique peut être conservé temporairement en mémoire ou dans un cache adapté.

Les pixels NoData doivent rester exclus de la classification.

### 7. Calcul des statistiques

La résolution étant de 30 mètres par 30 mètres :

- Surface d'un pixel : 900 m².
- Surface d'un pixel : 0,0009 km².

Formule :

`Surface (km²) = Nombre de pixels × 0,0009`

Les statistiques doivent être calculées uniquement sur les pixels valides.

Les pourcentages doivent être calculés par rapport au nombre total de pixels valides.

### 8. Modèle Random Forest V2

Fichier : `modele_random_forest_v2.joblib`

Le modèle est un pipeline Scikit-learn comprenant :
- Une étape de préparation des variables.
- Un traitement numérique des variables continues.
- Un encodage One-Hot de l'occupation du sol.
- Un classificateur Random Forest.

Paramètres principaux :
- Nombre d'arbres : 100.
- `max_features = sqrt`.
- `min_samples_leaf = 3`.
- `class_weight = balanced_subsample`.
- `random_state = 42`.
- `n_jobs = -1`.

Variables d'entrée, dans l'ordre attendu :

1. `altitude_m`
2. `pente_degres`
3. `distance_oueds_m`
4. `occupation_sol_code`

Le modèle a été sauvegardé au format Joblib.

**Important :** pour la première version de l'application, le modèle n'a pas besoin d'être chargé si l'interface utilise uniquement les rasters de résultats pré-calculés. Le chargement du modèle est nécessaire uniquement si une fonctionnalité future réalise de nouvelles prédictions à partir de données compatibles.

### 9. Script de prédiction existant

Le script `predire_corridor.py` a déjà été exécuté pour produire les rasters de scores et de classification.

Il ne doit pas être exécuté automatiquement par Streamlit.

Le script refuse de générer les fichiers de sortie s'ils existent déjà. Il ne constitue donc pas le mécanisme de mise à jour du seuil interactif.

### 10. Bibliothèques et affichage cartographique

Bibliothèques principales du projet :
- Python.
- NumPy.
- Pandas.
- Rasterio.
- Scikit-learn.
- Joblib.
- Matplotlib.
- Streamlit pour l'interface.

LSI2 devra sélectionner et installer les bibliothèques supplémentaires nécessaires à la visualisation cartographique interactive.

Attention à la compatibilité des bibliothèques avec EPSG:32630. L'affichage sur un fond cartographique Web peut nécessiter une reprojection vers EPSG:3857.

Il faut conserver une distinction claire entre les pixels valides et les pixels NoData.

### 11. Recommandations de performance

Les rasters doivent être chargés de manière efficace.

Il est recommandé :
- D'utiliser le mécanisme de cache de Streamlit pour éviter les relectures répétées.
- De calculer la classification en mémoire.
- De ne pas recharger le modèle à chaque interaction.
- D'adapter la résolution d'affichage si nécessaire, sans modifier les données sources.
- De préserver les valeurs originales pour les calculs statistiques.

### 12. Précautions scientifiques

- Le score du modèle n'est pas une probabilité calibrée.
- Le seuil de classification est un paramètre d'exploration.
- La classe 1 ne garantit pas qu'une inondation se produira.
- Les résultats doivent être interprétés comme une cartographie de susceptibilité issue du modèle.
- L'interface ne doit pas présenter les cartes comme un système d'alerte ou de prévision en temps réel.

### 13. Résultat technique attendu

L'application finale doit pouvoir :

1. Charger les rasters fournis.
2. Afficher le score continu.
3. Générer une classification dynamique selon le seuil choisi.
4. Mettre à jour les statistiques.
5. Conserver le géoréférencement et les pixels NoData.
6. Fonctionner sans réentraînement du modèle.

Le code doit être organisé, documenté et accompagné des instructions nécessaires pour lancer l'application.