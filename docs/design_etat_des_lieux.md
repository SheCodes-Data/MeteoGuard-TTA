# État des lieux — interface MeteoGuard TTA

Document établi avant la refonte d'interface inspirée de la *conception* d'un site
de cartographie d'inondation (carte au centre, panneau de calques, honnêteté sur
les sources, fiche « ma zone »). Aucun texte, logo, image ni code du site de
référence n'est repris : MeteoGuard conserve son identité (palette
`src/ui/style.py`) et son périmètre, le corridor Tétouan–Tanger–Fnideq.

## Sauvegarde

Copie complète du projet (hors `.venv` et `data/osmnx_cache`) réalisée dans
`meteoguard_backup_avant_inspiration/`, à la racine du workspace.

## Tests au départ

`python -m pytest -q` : **170 tests réussis** (résultat de référence avant
refonte, identique à la dernière livraison).

## Pages existantes (`pages/*.py`)

| Page | Ce qu'elle affiche aujourd'hui |
| --- | --- |
| `Overview.py` — « Vue d'ensemble » | Tableau de bord : titre, 6 tuiles de chiffres clés, carte Folium 520 px, top 5 des tronçons critiques, camembert du RoadRisk, derniers points d'inondation, scénario phare et liens internes. |
| `FloodMap.py` — « FloodMap » | Carte 720 px des zones de susceptibilité et des scores RoadRisk, filtres (source, couches, niveaux, types de route, précision), synthèse, répartition par classe et fiche de zone compacte. |
| `Zone.py` — « Fiche de zone » | Fiche détaillée d'un village : risque routier, temps vers Tétouan et le port, tronçons proches, événements documentés dans un rayon de 15 km, niveau de susceptibilité. |
| `RoadWatch.py` — « RoadWatch » | Simulateur : fermeture d'un axe ou scénario extrême, tableau avant/après des villages (statut, minutes de détour), carte des fermetures et du détour, export. |
| `ModelInsights.py` — « Model Insights » | Comparaison de la méthode SIG multicritère et de la couche ML provisoire (accord, écarts, métriques). |
| `Signalement.py` — « Signalement » | Formulaire citoyen (localisation, type, description, photo) enregistré dans la base SQLite des signalements, avec référence `SG-…`. |
| `Administration.py` — « Administration » | Validation des signalements en attente (valider, rejeter, demander une précision) derrière un mot de passe. |
| `DataMethod.py` — « Données et méthode » | Sources, démarche, limites, distinction démonstration / provisoire / validé et téléchargements. |

`pages/_template.py` n'est pas déclarée dans `app.py` : c'est un gabarit.

## Constats de conception

1. La page d'accueil est un tableau de bord dense : la carte y est un bloc parmi
   d'autres (520 px), alors qu'elle devrait porter la lecture du corridor.
2. Les couches de la carte sont réparties entre des contrôles multiples ; il
   n'existe pas de panneau de calques unique et lisible sur téléphone.
3. L'état des données (démonstration / provisoire / validé) est présent mais
   dispersé entre le bandeau global, les pastilles et les encadrés : il doit
   devenir visible dès l'accueil.
4. Les numéros d'urgence et les consignes de sécurité sont absents de l'interface.
5. La fiche « ma zone » existe (`Zone.py`, `src/ui/zone.py`) et sert déjà de
   fiche compacte dans FloodMap : elle reste la brique à relier depuis la carte.
