# Dette technique — décision 11.3

**Décision retenue : option C — ne déplacer aucun code.**
Le plan de découpage ci-dessous est documenté pour une intervention ultérieure ;
il n'a pas été appliqué. Les modules actuels restent en place, avec leurs
imports et leurs signatures de cache inchangés.

## Pourquoi ne pas découper maintenant

- Le backend est stable et couvert par le golden et la suite rapide ; un
  déplacement de modules ferait porter le risque sur la livraison plutôt que
  sur un gain fonctionnel.
- Les signatures de cache (`RANKING_VERSION`, empreintes du graphe et des
  scores) et les cibles de `monkeypatch` des tests sont sensibles aux chemins
  d'import. Un découpage demande une revue dédiée, pas une fin de chantier.
- Aucun besoin utilisateur immédiat ne justifie ce refactor : les résultats,
  les performances et les interfaces sont déjà vérifiés.
- Le découpage peut être planifié après la livraison, avec des commits courts
  et une vérification du golden après chaque lot.

## Dette observée

- `src/roads/ranking.py` : classement, ponts, cache, détours et scénarios dans
  un même module d'environ 1 600 lignes.
- `src/roads/graph.py` : chargement, cache, graphe de démonstration et
  rattachement des villages dans un même module d'environ 950 lignes.
- `src/database/reports.py` : validation, quota, actions administratives,
  export et lecture dans un même module d'environ 840 lignes.
- Quelques `except Exception` restent volontairement larges aux frontières
  (cache illisible, couche optionnelle absente, repli de démonstration) ; ils
  sont documentés dans le code et ne doivent pas être remplacés par des
  exceptions trop étroites sans connaître tous les modes de panne.

## Plan en 8 lots (non appliqué)

1. **Gel du comportement** : exécuter le golden et la suite rapide, relever les
   imports publics et les cibles de `monkeypatch`.
2. **`src/roads/ranking/cache.py`** : `RANKING_VERSION`, chemins, `_signature`,
   lecture et écriture des caches.
3. **`src/roads/ranking/index.py`** : `_reference_index`, `_candidate_edges`,
   ponts et ponts triviaux.
4. **`src/roads/ranking/critical.py`** : `_rank_all_rows`,
   `rank_critical_edges`, `rank_destination_access`.
5. **`src/roads/ranking/detour.py`** : `rank_detour_edges` et ses constantes.
6. **`src/roads/ranking/scenarios.py`** : modes extrêmes, sélections et
   explications.
7. **`src/roads/graph_loading.py` et `graph_snapping.py`** : chargement/cache
   du graphe d'un côté, rattachement des villages de l'autre.
8. **`src/database/reports_validation.py`, `reports_quota.py`,
   `reports_admin.py`** : validation d'interface, quota/réservations, actions
   et export.

Les modules actuels deviendraient des façades réexportant les noms publics,
afin que l'UI et les tests ne changent pas.

## Risques du découpage

- imports circulaires entre graphe, classement et scénarios ;
- tests qui patchent des noms privés (`_sha256_fichier`, `RANKING_CACHE_PATH`,
  `backend.ajouter_signalement`) ;
- faux changement de résultats si `RANKING_VERSION` ou une signature de cache
  bouge ;
- duplication temporaire des façades et des constantes ;
- confusion entre le cache disque et le cache mémoire pendant la transition.

## Vérification exigée si le plan est appliqué

Après chaque lot : `compileall`, tests ciblés, suite rapide complète, et golden
après tout lot touchant le classement. Comparer les signatures de cache et les
scores avant/après ; ne jamais modifier `data/` pour valider le découpage.
