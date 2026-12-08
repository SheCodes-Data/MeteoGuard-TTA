# Méthodologie de cartographie de la susceptibilité aux inondations par Machine Learning

## 1. Objectif de l'approche

MeteoGuard-TTA est un système de cartographie de la susceptibilité spatiale aux inondations, fondé sur le Machine Learning. Il exploite un modèle Random Forest et des facteurs géographiques et environnementaux afin d'identifier les zones présentant des niveaux élevés de susceptibilité aux inondations dans la région Tanger-Tétouan-Al Hoceïma.

L'approche vise à produire une représentation spatiale continue de la susceptibilité, ainsi qu'une carte thématique permettant de distinguer différents niveaux de susceptibilité.

## 2. Données utilisées

La démarche repose sur plusieurs catégories de données géographiques et environnementales :

- Les données d'altitude et les modèles numériques de terrain.
- Les données dérivées de la pente.
- Les données hydrographiques et la distance aux cours d'eau.
- Les données d'occupation du sol.
- Les informations historiques relatives aux événements d'inondation et les détections issues de Sentinel-1 utilisées pour construire les labels d'apprentissage.

Les données ont fait l'objet d'une organisation, d'une préparation et de contrôles de compatibilité spatiale avant leur utilisation.

## 3. Variables explicatives

Quatre variables explicatives ont été retenues pour l'entraînement du modèle :

| Variable | Description |
|---|---|
| altitude_m | Altitude du pixel en mètres |
| pente_degres | Inclinaison du terrain en degrés |
| distance_oueds_m | Distance aux cours d'eau en mètres |
| occupation_sol_code | Code de la classe d'occupation du sol |

Ces variables décrivent différentes caractéristiques du territoire susceptibles d'être associées à la répartition spatiale des zones inondées.

## 4. Préparation du dataset

Le dataset de travail contient 1 148 248 observations :

- 1 114 723 observations de classe 0.
- 33 525 observations de classe 1.

La distribution initiale étant fortement déséquilibrée, un échantillonnage a été réalisé pour constituer un dataset d'entraînement équilibré.

L'échantillon final comprend 201 150 observations :

- 33 525 observations positives.
- 167 625 observations négatives.

Les quatre variables explicatives ont été utilisées dans la chaîne de préparation du modèle.

Les labels sont issus du processus de détection Sentinel-1. Ils constituent la référence d'apprentissage du modèle et ne doivent pas être confondus avec un inventaire exhaustif d'observations indépendantes et vérifiées sur le terrain.

## 5. Modèle de Machine Learning

Le modèle retenu est un algorithme Random Forest, dans sa deuxième version (Random Forest V2).

Les principaux paramètres utilisés sont :

| Paramètre | Valeur |
|---|---|
| Nombre d'arbres | 100 |
| max_features | sqrt |
| min_samples_leaf | 3 |
| class_weight | balanced_subsample |
| random_state | 42 |
| n_jobs | -1 |
| Seuil de classification | 0,5 |

Le modèle est intégré dans un pipeline comprenant une étape de préparation des variables et une étape de classification Random Forest.

## 6. Validation spatiale

Une validation croisée spatiale en cinq folds a été mise en œuvre avec GroupKFold.

Les groupes sont constitués à partir de blocs spatiaux définis par les indices des lignes et des colonnes des pixels, avec une taille de bloc de 34 pixels, soit approximativement 1 km à une résolution de 30 mètres.

Cette stratégie vise à limiter le chevauchement spatial direct entre les observations d'entraînement et de validation.

Les performances moyennes obtenues sont :

| Indicateur | Résultat |
|---|---:|
| Précision | 0,2033 |
| Rappel | 0,7055 |
| F1-score | 0,3142 |
| Average Precision | 0,2648 |
| ROC-AUC | 0,9219 |

Ces indicateurs décrivent les performances du modèle par rapport aux labels utilisés dans l'apprentissage et la validation.

## 7. Production des cartes de susceptibilité

Après l'entraînement, le modèle est appliqué aux pixels du territoire disposant des variables explicatives nécessaires.

Cette étape produit deux principaux résultats géographiques :

### 7.1 Carte continue des scores

Chaque pixel valide reçoit un score de sortie compris entre 0 et 1. Cette couche permet de visualiser spatialement les variations du score estimé par le modèle.

Ces scores représentent une sortie du classificateur et ne constituent pas des probabilités calibrées d'occurrence réelle d'une inondation.

### 7.2 Carte de classification

Une seconde couche raster est produite en appliquant un seuil de classification de 0,5 aux scores.

Elle distingue :
- La classe 0 : score inférieur au seuil.
- La classe 1 : score supérieur ou égal au seuil.

Le seuil peut être modifié dans une future interface de visualisation afin d'explorer différents niveaux de classification, sans réentraîner le modèle ni modifier les scores initiaux.

## 8. Interprétation du modèle

L'interprétation du Random Forest V2 est réalisée à l'aide de SHAP (SHapley Additive exPlanations).

Cette méthode permet d'étudier la contribution des variables explicatives aux sorties du modèle et de mieux comprendre les relations apprises.

L'analyse porte notamment sur :
- L'importance globale des variables.
- Le sens de leur contribution aux sorties du modèle.
- Les variations de contribution selon les valeurs des variables.

Les explications SHAP décrivent le comportement du modèle. Elles ne démontrent pas, à elles seules, une relation causale entre une variable et les inondations.

## 9. Résultats cartographiques et exploitation

Les résultats du traitement sont enregistrés sous forme de rasters géoréférencés et peuvent être exploités dans un environnement SIG, notamment QGIS.

Le projet prévoit également une visualisation interactive permettant d'explorer :
- Les scores continus de susceptibilité.
- Les classes obtenues selon différents seuils.
- La distribution spatiale des résultats.
- Les éléments d'interprétation issus de SHAP.

## 10. Portée méthodologique

La méthodologie proposée vise à identifier et cartographier les zones présentant des niveaux élevés de susceptibilité spatiale aux inondations à partir des relations apprises par le modèle entre les labels de détection Sentinel-1 et les caractéristiques géographiques et environnementales.

La validation spatiale évalue le comportement du modèle par rapport à ces labels. En l'absence d'une validation indépendante fondée sur des inventaires exhaustifs et vérifiés d'inondations, les résultats doivent être interprétés comme une cartographie exploratoire de susceptibilité et non comme une prédiction certaine des futurs événements.
