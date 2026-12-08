# Résultats du modèle de Machine Learning – MeteoGuard-TTA

## 1. Présentation générale

L'approche Machine Learning de MeteoGuard-TTA vise à cartographier la susceptibilité spatiale aux inondations dans la région Tanger-Tétouan-Al Hoceïma.

Le modèle Random Forest V2 exploite quatre variables géographiques et environnementales afin de produire des scores continus et une classification spatiale des zones étudiées.

## 2. Résultats de la validation spatiale

Le modèle a été évalué à l'aide d'une validation croisée spatiale en cinq folds (GroupKFold).

Les performances moyennes obtenues sont les suivantes :

| Indicateur | Résultat |
|---|---:|
| Précision | 0,2033 |
| Rappel | 0,7055 |
| F1-score | 0,3142 |
| Average Precision | 0,2648 |
| ROC-AUC | 0,9219 |

Ces résultats montrent une capacité du modèle à distinguer les observations selon les labels utilisés pour l'apprentissage. Le rappel indique notamment que le modèle identifie une part importante des observations positives.

La précision et le F1-score doivent également être pris en compte, notamment en raison du déséquilibre initial des classes.

Ces performances concernent la reconnaissance des labels issus des détections Sentinel-1 et ne constituent pas une mesure directe de la capacité à prévoir des inondations futures.

## 3. Importance des variables explicatives

L'analyse de l'importance des variables du Random Forest V2 donne les résultats suivants :

| Variable | Importance |
|---|---:|
| Altitude | 46,76 % |
| Pente | 27,61 % |
| Distance aux oueds | 16,68 % |
| Occupation du sol | 8,95 % |

L'altitude représente la variable la plus importante dans le modèle, suivie de la pente et de la distance aux cours d'eau.

Ces valeurs décrivent la contribution relative des variables dans le fonctionnement du Random Forest. Elles ne représentent pas des effets causaux sur les inondations.

## 4. Comparaison du modèle avec et sans pente

Une comparaison a été réalisée afin d'évaluer l'apport de la variable pente.

| Indicateur | Avec pente | Sans pente |
|---|---:|---:|
| Average Precision | 0,2648 | 0,2227 |
| ROC-AUC | 0,9219 | 0,8995 |

L'intégration de la pente améliore les deux indicateurs étudiés. Elle a donc été conservée dans la version finale du modèle.

## 5. Interprétation SHAP

Une analyse SHAP a été réalisée à l'aide de TreeExplainer sur un échantillon équilibré de 2 000 observations, comprenant 1 000 observations de chaque classe.

Les valeurs moyennes absolues de SHAP obtenues sont :

| Variable | Importance SHAP moyenne absolue |
|---|---:|
| Altitude | 0,209752 |
| Pente | 0,130683 |
| Distance aux oueds | 0,070661 |
| Occupation du sol | 0,066293 |

L'altitude et la pente présentent les contributions globales les plus importantes dans les sorties du modèle.

### 5.1 Tendances observées

Les tendances suivantes ont été relevées dans l'échantillon analysé :

- Les faibles altitudes présentent une contribution SHAP moyenne positive de 0,251456, tandis que les altitudes élevées présentent une contribution moyenne négative de -0,235467.
- Les faibles pentes présentent une contribution moyenne positive de 0,149387, tandis que les fortes pentes présentent une contribution moyenne négative de -0,171588.
- Les zones proches des cours d'eau présentent une contribution moyenne positive de 0,028651, tandis que les zones éloignées présentent une contribution moyenne négative de -0,113154.

Ces tendances décrivent les associations apprises par le modèle dans l'échantillon étudié.

### 5.2 Occupation du sol

Les contributions SHAP moyennes observées pour certaines classes d'occupation du sol sont :

| Code de classe | Contribution SHAP moyenne |
|---|---:|
| 10 | -0,080935 |
| 20 | -0,085202 |
| 30 | 0,019146 |
| 40 | 0,045155 |
| 50 | -0,209727 |
| 60 | -0,069998 |
| 80 | 0,273671 |
| 90 | 0,110874 |

Les classes 80 et 90 présentent des contributions positives dans l'échantillon étudié. Leur interprétation doit tenir compte de la nature des classes d'occupation du sol et de leur représentation dans les données de détection.

Les codes d'occupation du sol sont des catégories et ne doivent pas être interprétés comme une échelle numérique continue.

## 6. Résultats cartographiques

Le modèle Random Forest V2 a été appliqué aux variables spatiales afin de produire deux rasters principaux :

- score_detection_sentinel1_v2.tif : raster continu des scores du modèle.
- classe_detection_sentinel1_v2.tif : raster de classification obtenu à partir du seuil de 0,5.

Les deux rasters présentent les caractéristiques suivantes :

| Caractéristique | Valeur |
|---|---|
| Dimensions | 1064 × 1399 pixels |
| Résolution | 30 mètres |
| Système de coordonnées | EPSG:32630 |
| Pixels valides | 862 851 |
| Pixels NoData | 625 685 |

### 6.1 Distribution des scores

Sur les pixels valides, les scores présentent les caractéristiques suivantes :

| Indicateur | Valeur |
|---|---:|
| Minimum | 0 |
| Maximum | 1 |
| Moyenne | 0,0356925 |

La moyenne des scores est une statistique descriptive de la sortie du modèle. Elle ne représente pas une probabilité moyenne réelle d'inondation.

### 6.2 Classification au seuil de 0,5

La classification obtenue est répartie comme suit :

| Classe | Nombre de pixels |
|---|---:|
| Classe 0 | 836 728 |
| Classe 1 | 26 123 |

Un contrôle de cohérence a confirmé que les classes correspondent exactement à l'application du seuil de 0,5 aux scores valides, sans discordance entre les deux rasters.

## 7. Synthèse des résultats

Les résultats montrent que le Random Forest V2 permet de produire une représentation spatiale différenciée des sorties du modèle à partir des caractéristiques géographiques et environnementales du territoire.

L'altitude et la pente jouent un rôle important dans les décisions du modèle. La comparaison expérimentale confirme également l'intérêt de conserver la pente parmi les variables explicatives.

Les cartes continues et classifiées constituent les principaux produits cartographiques de l'approche. Elles permettent d'explorer les zones présentant des scores plus élevés et de comparer les résultats selon le seuil de classification retenu.

## 8. Portée et précautions d'interprétation

Les résultats doivent être interprétés dans le cadre de la méthodologie d'apprentissage adoptée.

Les labels utilisés proviennent des détections Sentinel-1. Les performances mesurent donc la capacité du modèle à reproduire les relations associées à ces labels.

La validation spatiale réduit le risque de séparation aléatoire de pixels spatialement proches, mais elle ne remplace pas une validation indépendante fondée sur des inventaires exhaustifs et vérifiés d'inondations.

Les scores produits ne sont pas des probabilités calibrées d'inondation. La cartographie obtenue constitue une estimation exploratoire de la susceptibilité spatiale et ne doit pas être interprétée comme une prédiction certaine d'événements futurs.
