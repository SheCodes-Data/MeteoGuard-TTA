"""Préchauffage des caches MeteoGuard TTA.

Génère les caches disque (``data/graph.pkl``, ``data/road_risk_scores.json``,
``data/ranking_cache.csv``) en une commande, avec affichage des durées. À
lancer une fois avant la démonstration :

    python scripts/prechauffer_cache.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.warmup import prechauffer_caches  # noqa: E402


def main() -> None:
    resultat = prechauffer_caches(progress=print)
    graph = resultat.graph
    print(
        f"  graphe : {graph.number_of_nodes()} nœuds, "
        f"{graph.number_of_edges()} arêtes — {resultat.durees_s['graphe']:.1f} s"
    )
    print(
        f"  {len(resultat.scores)} tronçons évalués — "
        f"{resultat.durees_s['risque']:.1f} s"
    )
    print(
        f"  {len(resultat.ranking)} tronçons classés — "
        f"{resultat.durees_s['classement']:.1f} s"
    )
    print(
        f"  travel_time : {resultat.aretes_avec_travel_time}/"
        f"{resultat.aretes_total} arêtes"
    )
    total = sum(resultat.durees_s.values())
    print(f"Terminé en {total:.1f} s.")


if __name__ == "__main__":
    main()
