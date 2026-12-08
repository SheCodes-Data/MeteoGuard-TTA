# Notes ML — points à confirmer auprès de LSI1

1. Le guide LSI1 inverse lignes et colonnes : les rasters font 1399 x 1064,
   pas 1064 x 1399.
2. Le message présente comme SHAP les pourcentages 46,76 / 27,61 / 16,68 /
   8,95 %, qui sont en réalité l'importance du Random Forest ; le fichier
   SHAP donne des proportions différentes.
3. Les labels viennent de détections Sentinel-1 : les plans d'eau permanents
   ont-ils été exclus des positifs ? Les classes d'occupation du sol 80 et 90
   ont une forte contribution SHAP positive ; les codes ressemblent à ESA
   WorldCover, à confirmer.
4. Le cahier des charges est tronqué après la section 3.5.
5. Les rasters sont en lecture seule dans `data/ml/` ; ne jamais y écrire.

## Plan optionnel — RoadRisk « ML V2 » (10 lignes)

1. Échantillonner le score raster le long de chaque tronçon (point milieu ou moyenne).
2. Reprojeter les tronçons du graphe (EPSG:4326) en EPSG:32630 pour l'échantillonnage.
3. Ajouter une méthode « ML V2 » à `get_road_risk_layer`.
4. Conserver la méthode SIG existante inchangée.
5. Mettre à jour le panneau de calques et les tests de RoadRisk.
6. Risque : la reprojection des tronçons peut décaler les scores.
7. Risque : le classement critique et les tests de détour changent.
8. Risque : la performance de chargement peut baisser.
9. Risque : les tests existants attendent des scores SIG.
10. Attendre l'accord avant implémentation.