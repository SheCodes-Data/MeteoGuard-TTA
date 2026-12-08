# MeteoGuard TTA — état final du backend

Date : 8 décembre 2026.
Périmètre : phases 6 à 12, avec décision 11.3 option C (aucun déplacement de
code).

## 1. Résultats mesurés sur les données réelles

| Élément | Valeur mesurée |
|---|---:|
| Nœuds du graphe | 17 324 |
| Arêtes orientées | 44 213 |
| Scores RoadRisk | 36 721 |
| Arêtes sans score | 7 492 |
| dont hors corridor | 7 486 |
| dont dans le corridor mais hors de toute zone | 6 |
| Lignes du classement des coupures | 17 |
| Lignes du classement des détours | 40 |
| Points sensibles valides | 377 |
| Jointure Géoinformation | 44 213 / 44 213 arêtes, 0 anomalie |

Les 7 492 arêtes sans score ne sont donc **pas toutes** hors corridor :
7 486 le sont, et 6 sont dans le corridor mais hors de toute zone de
susceptibilité. Aucune arête hors corridor n'a de score.

Dans l'interface, une arête sans score est **absente** de la couche RoadRisk :
elle n'est ni dessinée avec 0, ni avec un score inventé. La fonction
`risk_class(float("nan"))` renvoie « Non évalué », mais ce libellé n'est pas
utilisé pour les arêtes normales ; les villages hors corridor peuvent afficher
« hors corridor — niveau de risque non évalué ».

## 2. Performances

Mesures avec le même protocole `tracemalloc` sur le vrai graphe :

| Calcul | Avant | Après |
|---|---:|---:|
| `road_risk_score` | 31,66 s | **7,84 s** |
| `rank_critical_edges` | 56,96 s | **11,54 s** |
| Pic mémoire du classement | 91,6 Mo | **49,8 Mo** |
| Préchauffage à froid | — | **8,4 s** internes, 12 s processus |
| Préchauffage à chaud | — | **1,9 s** internes, 5 s processus |

Le pic mémoire du préchauffage complet sous `tracemalloc` est de 308,7 Mo
(courant 69,1 Mo). Ces valeurs incluent la surcharge du profileur mémoire.

## 3. Optimisations et équivalence

- Risque : `STRtree.query(predicate="intersects")` remplacé par
  `intersects_xy` ; l'ancienne fonction reste disponible comme référence.
- Classement : un seul graphe non orienté et un seul calcul des ponts ;
  réutilisation du cache de rattachement pour les distances.
- Équivalence réelle : 36 721 scores, écart maximal 0,0, aucun score différent.
- Test d'équivalence sur 2 000 arêtes, tolérance `1e-9`.
- Golden backend : passé après optimisation.

## 4. Préchauffage et caches

- `src/warmup.py` contient la logique réutilisable ; le script
  `scripts/prechauffer_cache.py` l'appelle.
- `travel_time` est recalculé de façon déterministe : le GraphML ne contient
  que la clé, pas les valeurs ; le préchauffage couvre 44 213 / 44 213 arêtes.
- Cache corrompu : reconstruit sans erreur, test dédié.

## 5. Signalements et stockage

- Interface `src/database/storage.py` ; SQLite reste la technologie unique.
- Connexion avec clés étrangères et `busy_timeout`.
- Plafond global horaire et réservations atomiques.
- Journal administratif dans `actions_administrateur`.
- Export CSV `export_reports_csv()` en UTF-8 avec BOM.
- Population non fournie : `population_summary` affiche « n.c. » ; aucune
  valeur inventée.

## 6. Contrôles et audits

### 11.2 — part de réseau en risque élevé

Fonction commune `part_du_reseau` dans `src/roads/stats.py`, utilisée par
`part_risque_eleve` et par les scénarios de `ranking.py`. Elle borne la part
entre 0 et 1 et traite un dénominateur nul comme 0.

Tests ajoutés : démonstration et vrai graphe (sauté explicitement si le vrai
graphe n'est pas chargeable).

### 11.4 — exceptions larges, `print`, TODO

Recherche dans `src/` : aucun `print` oublié, aucun `# TODO`.

`except Exception` restants, volontairement larges aux frontières :

- `src/roads/graph.py` : cache pickle illisible, écriture de cache non
  inscriptible, bascule vers le graphe de démonstration.
- `src/database/reports.py` : rattachement optionnel d'un signalement, qui ne
  doit jamais bloquer l'envoi.
- `src/ml/facade.py`, `src/ml/raster.py`, `src/gis/__init__.py` : couches
  optionnelles absentes ou environnement sans interface.
- `src/ui/style.py` : repli de `page_link` hors navigation Streamlit.

Trois exceptions ont été resserrées sans risque : `_in_streamlit`,
`signalements_valides` et `_base_signalements`.

### 11.5 — tests exigeant le vrai graphe

Ils vérifient maintenant `not is_demo` et sautent avec un message clair :

- `tests/test_golden_backend.py::test_golden_backend` ;
- `tests/test_parcours_reel.py::test_parcours_reel` ;
- `tests/test_ranking_desserte.py::test_ponts_exclus_sept_ponts_graphe_reel` ;
- `tests/test_etat_donnees_validation.py::test_etat_reel_livre_non_valide` ;
- `tests/test_phase7_8.py::test_construire_profil_zone_reel` ;
- `tests/test_part_risque_eleve.py::test_part_risque_eleve_vrai_graphe`.

## 7. Dette technique

La décision 11.3 est l'option C : aucun code n'a été déplacé. Le plan de
découpage en 8 lots, ses risques et la raison de son report sont dans
`docs/dette_technique.md`.

## 8. Commandes

```bash
.venv/Scripts/python.exe scripts/check_data.py
.venv/Scripts/python.exe scripts/check_join.py
.venv/Scripts/python.exe scripts/prechauffer_cache.py
.venv/Scripts/python.exe -m pytest -q
```

Dernière suite complète : **304 passed, 0 failed, 0 skipped**, 218,88 s.

## 9. Limites connues

- Population des villages non renseignée : affichage « n.c. ».
- Trois villages ont un rattachement au-delà de 1 km (Allyene, Mallalienne,
  Bni Idder) ; aucun rattachement n'a été modifié.
- La décision sur l'accrochage des destinations n'est pas prise ;
  `noeud_acces` reste inchangé.
- Aucun zip n'a été créé.
