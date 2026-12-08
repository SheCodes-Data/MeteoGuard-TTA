# Limites scientifiques et précautions d'interprétation – MeteoGuard-TTA

## 1. Nature des données d'apprentissage

Le modèle Random Forest V2 a été entraîné à partir de labels issus de détections Sentinel-1.

Ces labels constituent une référence d'apprentissage permettant au modèle d'identifier des relations entre les variables géographiques et environnementales et les observations utilisées.

Ils ne représentent pas un inventaire exhaustif de toutes les inondations réellement survenues dans la région.

## 2. Disponibilité des observations historiques

Les données historiques d'inondation disponibles présentent des limites de couverture spatiale, temporelle et thématique.

Certaines sources fournissent des informations contextuelles ou des données modélisées, mais ne constituent pas des observations indépendantes directement utilisables pour valider le modèle.

En conséquence, les résultats doivent être interprétés en tenant compte de la disponibilité et de la qualité des références historiques.

## 3. Validation du modèle

Une validation croisée spatiale en cinq folds a été utilisée afin de limiter la proximité spatiale entre les groupes d'apprentissage et de validation.

Cette méthode constitue une précaution importante pour l'évaluation spatiale. Toutefois, elle ne garantit pas l'absence totale d'autocorrélation spatiale résiduelle.

Elle ne remplace pas une validation indépendante fondée sur des événements historiques documentés et vérifiés.

## 4. Interprétation des scores

Le raster continu représente les scores produits par le modèle Random Forest.

Ces scores varient entre 0 et 1, mais ils ne sont pas calibrés comme des probabilités réelles d'inondation.

Un score élevé indique une sortie élevée du modèle relativement aux caractéristiques apprises. Il ne signifie pas qu'une inondation se produira avec cette probabilité.

## 5. Choix du seuil de classification

La carte classifiée actuelle utilise un seuil de 0,5.

Ce seuil permet de distinguer deux classes à partir des scores continus. Il constitue un paramètre de classification et non une frontière physique universelle entre les zones inondables et non inondables.

Dans une future interface interactive, l'utilisateur pourra modifier ce seuil afin d'explorer différentes classifications, sans modifier les scores calculés par le modèle.

## 6. Limites des variables explicatives

Le modèle utilise quatre variables :

- altitude ;
- pente ;
- distance aux cours d'eau ;
- occupation du sol.

Ces facteurs décrivent certaines caractéristiques géographiques et environnementales du territoire. Ils ne couvrent cependant pas tous les mécanismes hydrologiques et météorologiques susceptibles d'intervenir dans les inondations.

L'absence de variables supplémentaires, notamment de données pluviométriques événementielles et de caractéristiques hydrologiques détaillées, limite la représentation de certains phénomènes.

## 7. Interprétation des résultats SHAP

L'analyse SHAP permet d'expliquer la contribution des variables aux sorties du modèle.

Elle décrit le comportement appris par le Random Forest sur les observations analysées. Elle ne démontre pas de relation causale entre une variable et la survenue d'une inondation.

Les résultats concernant l'occupation du sol doivent également tenir compte de la nature catégorielle des codes utilisés.

## 8. Portée de la cartographie

MeteoGuard-TTA vise à produire une cartographie de la susceptibilité spatiale aux inondations dans la région Tanger-Tétouan-Al Hoceïma.

Les cartes doivent être considérées comme des résultats de modélisation destinés à l'exploration et à l'analyse territoriale.

Elles ne constituent pas un système opérationnel d'alerte en temps réel et ne prédisent pas la date ou l'intensité d'un événement futur.

## 9. Perspectives d'amélioration

Les pistes d'amélioration comprennent :

- l'intégration de nouveaux inventaires historiques géolocalisés et vérifiés ;
- l'amélioration de la couverture des observations de référence ;
- l'intégration de données pluviométriques et hydrologiques adaptées ;
- la réalisation d'une validation indépendante sur des événements documentés ;
- l'étude de la calibration des scores ;
- l'analyse de la sensibilité des cartes à différents seuils de classification.

Ces améliorations pourront renforcer progressivement la fiabilité et la portée scientifique du système.
