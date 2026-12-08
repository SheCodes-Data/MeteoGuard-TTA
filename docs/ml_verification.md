# Vérification des données ML — Phase 0

## Fichiers vérifiés

- `data/ml/score_detection_sentinel1_v2.tif`
- `data/ml/classe_detection_sentinel1_v2.tif`

## Caractéristiques communes

- Dimensions : **1399 lignes × 1064 colonnes**.
- Système de coordonnées : **EPSG:32630** (WGS 84 / UTM zone 30N).
- Résolution : **30 m**.
- Emprise : gauche 262680, droite 294600, bas 3936090, haut 3978060.
- Les deux rasters partagent la même grille spatiale.

> **Erreur du guide technique LSI1** : le `guide_technique_LSI2.md` indique « 1064 lignes × 1399 colonnes ». L'emprise le prouve : (294600 − 262680) / 30 = 1064 colonnes et (3978060 − 3936090) / 30 = 1399 lignes. Les dimensions correctes sont donc **1399 lignes × 1064 colonnes**.

## Raster des scores (`score_detection_sentinel1_v2.tif`)

- Type : Float32.
- Valeur NoData : −9999.
- Pixels valides : 862 851.
- Pixels NoData : 625 685.
- Minimum : 0.
- Maximum : 1.
- Moyenne : 0,0356925.
- Pixels valides valant exactement 0 : 607 938.
- Pixels valides valant exactement 1,0 : 5.

## Raster de classes (`classe_detection_sentinel1_v2.tif`)

- Type : UInt8.
- Valeur NoData : 255.
- Classe 0 : 836 728 pixels.
- Classe 1 : 26 123 pixels.
- Total des pixels valides : 862 851.
- Recalcul `score >= 0,5` : coïncide pixel par pixel avec le raster de classes.

## Nombre de pixels de classe 1 selon le seuil

| Seuil | Pixels de classe 1 |
|---|---:|
| 0,05 | 72 500 |
| 0,10 | 57 459 |
| 0,20 | 45 030 |
| 0,30 | 37 799 |
| 0,50 | 26 123 |
| 0,70 | 15 176 |
| 0,90 | 7 041 |
| 1,00 | 5 |

## Conclusion

Tous les points de contrôle concordent avec les valeurs attendues. Aucune divergence détectée. La phase 0 est validée.