# Transmission technique — MeteoGuard-TTA
## Pack destiné à l'équipe LSI2 pour le développement Streamlit

### 1. Objet de cette transmission

Ce dossier rassemble les documents, données et résultats nécessaires au développement de l'interface web interactive de MeteoGuard-TTA avec Streamlit.

Le projet vise à réaliser un système de cartographie de la susceptibilité spatiale aux inondations dans la région Tanger-Tétouan-Al Hoceïma, fondé sur un modèle de Machine Learning Random Forest.

Le modèle V2 a déjà été entraîné et les rasters de prédiction ont déjà été générés.

Le travail de LSI2 porte principalement sur l'intégration, la visualisation cartographique et l'interactivité de l'application.

### 2. Organisation du dossier

- `01_Documentation/` : cahier des charges, guide technique, méthodologie, résultats et limites scientifiques.
- `02_Donnees_ML/` : modèle Random Forest V2 et rasters géospatiaux.
- `03_Scripts/` : scripts Python documentant la préparation, l'entraînement, l'évaluation et la prédiction.
- `04_Interpretabilite/` : graphiques et résultats SHAP.
- `05_Environnement/` : dépendances de l'environnement ML existant.
  
### 3. Fichiers essentiels pour la première version de l'interface

Pour afficher les résultats et permettre la modification interactive du seuil, les fichiers prioritaires sont :

- `02_Donnees_ML/score_detection_sentinel1_v2.tif`
- `02_Donnees_ML/classe_detection_sentinel1_v2.tif`

Le raster des scores constitue la source de la classification dynamique.

Le fichier `variables_explicatives_30m.tif` et le modèle `modele_random_forest_v2.joblib` sont également transmis pour documenter et permettre d'éventuelles extensions techniques.

### 4. Consigne fondamentale concernant le seuil

L'utilisateur doit pouvoir modifier le seuil de classification depuis l'interface.

Cette modification doit uniquement recalculer la classe de chaque pixel à partir du raster de scores existant.

Elle ne doit pas déclencher un nouvel entraînement ni une nouvelle prédiction du Random Forest.

Le raster original des scores et la classification initiale doivent rester inchangés.

### 5. Précautions scientifiques

- Les scores sont des sorties du modèle, non des probabilités calibrées d'inondation.
- La classe 1 ne signifie pas qu'une inondation va nécessairement se produire.
- Les pixels NoData doivent être préservés et exclus des statistiques.
- Les résultats doivent être présentés comme une cartographie de susceptibilité spatiale issue du modèle.

### 6. Environnement et lancement

Le fichier `05_Environnement/requirements_ML.txt` décrit les dépendances de l'environnement ML existant.

Il ne constitue pas encore la liste complète des dépendances de l'application Streamlit.

LSI2 devra définir les bibliothèques supplémentaires nécessaires à l'interface et à la cartographie, puis fournir un fichier de dépendances complet ainsi que les instructions d'installation et de lancement.

### 7. Livrable final attendu

Une application Streamlit fonctionnelle, avec :
- Une présentation du projet.
- Une carte des scores continus.
- Une carte de classification interactive.
- Un curseur de modification du seuil.
- Des statistiques dynamiques.
- Une section méthodologique et explicative.

L'application doit exploiter les données fournies sans altérer les fichiers sources.
### 8. Référence cartographique QGIS

Le dossier `06_Reference_QGIS/` contient le projet QGIS existant et sa mise en page PDF, accompagnés des deux rasters utilisés.

Ces éléments sont fournis comme référence visuelle et géospatiale pour comprendre la représentation cartographique déjà réalisée.

**Ils ne constituent pas une dépendance de l'application Streamlit.**

L'application Streamlit doit exploiter directement les fichiers GeoTIFF transmis dans `02_Donnees_ML/`, sans nécessiter QGIS pour son fonctionnement.

Le projet QGIS doit être considéré comme un support de consultation et non comme le moteur de visualisation de la future interface.