# Cahier des charges fonctionnel
## Interface de visualisation Streamlit — MeteoGuard-TTA

### 1. Présentation du projet

MeteoGuard-TTA est un système de cartographie de la susceptibilité spatiale aux inondations, fondé sur le Machine Learning.

Il exploite un modèle Random Forest et des facteurs géographiques et environnementaux afin d'identifier les zones présentant des niveaux élevés de susceptibilité aux inondations dans la région Tanger-Tétouan-Al Hoceïma.

Le modèle Random Forest V2 et les résultats de prédiction ont déjà été produits. Le travail demandé à LSI2 consiste principalement à développer une interface web interactive avec Streamlit pour visualiser et explorer ces résultats.

### 2. Objectif de l'interface

Développer une interface claire, moderne, intuitive et responsive permettant à l'utilisateur de consulter les résultats du modèle et d'explorer différentes classifications des zones selon un seuil choisi.

L'interface doit valoriser les résultats existants sans relancer l'entraînement ni recalculer les prédictions du modèle à chaque interaction.

### 3. Fonctionnalités attendues

#### 3.1. Tableau de bord

Présenter :
- Le nom et une courte description de MeteoGuard-TTA.
- La région d'étude : Tanger-Tétouan-Al Hoceïma.
- La méthode utilisée : Machine Learning — Random Forest.
- Les principales informations sur les données et le modèle.

#### 3.2. Carte du score continu

Afficher une carte représentant les scores produits par le modèle Random Forest.

Exigences :
- Utiliser le raster `score_detection_sentinel1_v2.tif`.
- Représenter les scores avec une échelle de couleurs progressive.
- Afficher une légende indiquant les valeurs de 0 à 1.
- Distinguer clairement les pixels sans données.
- Ajouter une courte explication indiquant que le score est une sortie du modèle et qu'il n'est pas calibré comme une probabilité réelle d'inondation.

#### 3.3. Carte de classification interactive

Afficher une carte divisant les pixels valides en deux classes selon un seuil.

Règle de classification :

- Classe 1 : score supérieur ou égal au seuil choisi.
- Classe 0 : score inférieur au seuil choisi.

Le seuil initial doit être fixé à 0,50, conformément à la classification actuelle.

La carte doit se mettre à jour automatiquement lorsque l'utilisateur modifie le seuil.

#### 3.4. Curseur de modification du seuil

Ajouter un curseur interactif permettant de choisir un seuil compris entre 0 et 1.

Configuration proposée :
- Valeur minimale : 0.
- Valeur maximale : 1.
- Pas : 0,05.
- Valeur initiale : 0,50.

Exemples de seuils à tester : 0,30 ; 0,50 ; 0,70.

**Important :** modifier le seuil ne doit pas relancer le Random Forest ni modifier les scores enregistrés. Seule la classification des pixels doit être recalculée à partir du raster de scores existant.

#### 3.5. Statistiques dynamiques

Afficher des statistiques qui s'actualisent en fonction du seuil sélectionné :

- Nombre de pixels de classe 0.
- Nombre de pixels de classe 1.
- Pourcentage