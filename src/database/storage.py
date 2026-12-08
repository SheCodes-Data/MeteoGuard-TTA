"""Interface de stockage des signalements, indépendante de l'UI.

Le backend historique reste SQLite (``src.database.database``) : cette couche
ne change pas de technologie, elle isole seulement les appelants des fonctions
et des chemins globaux du backend. Les tests peuvent remplacer ``DB_PATH`` sur
le module backend ; l'adaptateur lit ce chemin au moment de chaque appel.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator, Protocol


class SignalementStorage(Protocol):
    """Contrat minimal utilisé par l'adaptateur des signalements."""

    def creer_base(self) -> str: ...

    def enregistrer_photo(
        self, contenu_photo: bytes | bytearray | None, nom_original: str
    ) -> str | None: ...

    def ajouter_signalement(
        self,
        type_signalement: str,
        localisation: str,
        description: str,
        latitude: float | None = None,
        longitude: float | None = None,
        photo_path: str | None = None,
        troncon_ref: str | None = None,
    ) -> str: ...

    def lister_signalements_complets(self) -> list[tuple[Any, ...]]: ...

    def traiter_signalement(
        self,
        signalement_id: int,
        administrateur: str,
        action: str,
        commentaire: str | None = None,
    ) -> str: ...

    def afficher_historique(self, signalement_id: int) -> list[tuple[Any, ...]]: ...


class SQLiteSignalementStorage:
    """Adaptateur SQLite : délègue au backend, sans copie de logique."""

    @contextmanager
    def connecter(self) -> Iterator[sqlite3.Connection]:
        """Connexion configurée (clés étrangères, attente sur verrou)."""
        from . import database as backend

        connexion = sqlite3.connect(backend.DB_PATH, timeout=30)
        connexion.execute("PRAGMA foreign_keys = ON")
        connexion.execute("PRAGMA busy_timeout = 30000")
        try:
            yield connexion
        finally:
            connexion.close()

    def creer_base(self) -> str:
        from . import database as backend

        return backend.creer_base()

    def enregistrer_photo(
        self, contenu_photo: bytes | bytearray | None, nom_original: str
    ) -> str | None:
        from . import database as backend

        return backend.enregistrer_photo(contenu_photo, nom_original)

    def ajouter_signalement(
        self,
        type_signalement: str,
        localisation: str,
        description: str,
        latitude: float | None = None,
        longitude: float | None = None,
        photo_path: str | None = None,
        troncon_ref: str | None = None,
    ) -> str:
        from . import database as backend

        return backend.ajouter_signalement(
            type_signalement,
            localisation,
            description,
            latitude=latitude,
            longitude=longitude,
            photo_path=photo_path,
            troncon_ref=troncon_ref,
        )

    def lister_signalements_complets(self) -> list[tuple[Any, ...]]:
        from . import database as backend

        return backend.lister_signalements_complets()

    def traiter_signalement(
        self,
        signalement_id: int,
        administrateur: str,
        action: str,
        commentaire: str | None = None,
    ) -> str:
        from . import database as backend

        return backend.traiter_signalement(
            signalement_id, administrateur, action, commentaire
        )

    def afficher_historique(self, signalement_id: int) -> list[tuple[Any, ...]]:
        from . import database as backend

        return backend.afficher_historique(signalement_id)


_STORAGE: SQLiteSignalementStorage = SQLiteSignalementStorage()


def get_storage() -> SQLiteSignalementStorage:
    """Adaptateur partagé, remplaçable dans un test par monkeypatch."""
    return _STORAGE
