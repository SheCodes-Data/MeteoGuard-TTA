"""Résolution des chemins de données surchargeables.

Les valeurs par défaut restent celles du projet. Une variable
d'environnement permet aux tests ou à un déploiement de rediriger un cache,
une base ou un dossier d'upload sans modifier le code.
"""

from __future__ import annotations

import os
from pathlib import Path


def chemin_env(nom: str, defaut: Path) -> Path:
    """Renvoie le chemin de la variable ``nom``, sinon ``defaut``."""
    valeur = os.environ.get(nom, "").strip()
    return Path(valeur).expanduser() if valeur else defaut
