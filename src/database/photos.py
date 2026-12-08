"""Nettoyage des photos de signalement avant leur enregistrement.

Les photos envoyées par les citoyens peuvent porter des métadonnées EXIF
(position GPS, date, modèle d'appareil) ou des blocs texte PNG. Ce module
ré-encode l'image avec Pillow en supprimant ces métadonnées, tout en gardant
l'orientation visuelle (``ImageOps.exif_transpose``). L'original n'est jamais
écrit sur le disque : seul le contenu renvoyé par :func:`nettoyer_photo` est
enregistré par :func:`src.database.database.enregistrer_photo`.

Le format de sortie est celui de l'image d'entrée (JPEG, PNG ou WebP, les
trois formats acceptés par l'upload) ; aucun profil ICC, bloc texte PNG ni
segment EXIF n'est recopié.
"""

from __future__ import annotations

import io
from typing import Final

from PIL import Image, ImageOps, UnidentifiedImageError

#: Dimension maximale acceptée, en pixels, pour chaque côté de l'image.
MAX_PHOTO_PIXELS: Final[int] = 12_000

#: Message unique, affiché tel quel à l'utilisateur en cas de refus.
MESSAGE_PHOTO_REFUSEE: Final[str] = "Photo illisible ou trop grande."

#: Format Pillow -> extension de fichier enregistrée.
_EXTENSIONS: Final[dict[str, str]] = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp",
}


class _PhotoRefusee(Exception):
    """Erreur interne : la photo ne peut pas être nettoyée."""


def _sans_metadonnees(image: Image.Image) -> Image.Image:
    """Copie l'image dans une image neuve, sans EXIF, ICC ni texte.

    ``Image.frombytes`` crée une image dont le dictionnaire ``info`` est vide :
    aucun bloc tEXt/iTXt/eXIf du PNG d'origine, ni profil ICC, n'est recopié.
    """
    if image.mode == "P":
        image = image.convert("RGBA" if "transparency" in image.info else "RGB")
    elif image.mode not in ("RGB", "RGBA", "L", "LA"):
        image = image.convert("RGB")
    return Image.frombytes(image.mode, image.size, image.tobytes())


def nettoyer_photo(contenu: bytes) -> tuple[bytes, str]:
    """Ré-encode une photo sans métadonnées et renvoie ``(octets, extension)``.

    L'image est ouverte avec Pillow, redressée selon son orientation EXIF puis
    ré-encodée dans son format d'origine (JPEG, PNG ou WebP) sans EXIF, sans
    profil ICC superflu et sans bloc texte PNG. Les dimensions visuelles sont
    conservées.

    Lève ``ValueError`` avec ``MESSAGE_PHOTO_REFUSEE`` si le contenu n'est pas
    une image décodable, si le format n'est pas JPEG/PNG/WebP, ou si un côté
    dépasse ``MAX_PHOTO_PIXELS`` (ou si Pillow lève
    ``DecompressionBombError``). Rien n'est écrit sur le disque ici.
    """
    if not isinstance(contenu, (bytes, bytearray)) or not contenu:
        raise ValueError(MESSAGE_PHOTO_REFUSEE)

    try:
        with Image.open(io.BytesIO(bytes(contenu))) as image:
            format_source = str(image.format or "").upper()
            if format_source not in _EXTENSIONS:
                raise _PhotoRefusee

            largeur, hauteur = image.size
            if largeur > MAX_PHOTO_PIXELS or hauteur > MAX_PHOTO_PIXELS:
                raise _PhotoRefusee

            image.load()
            # Conserve l'orientation visuelle avant de jeter l'EXIF.
            propre = ImageOps.exif_transpose(image)
            propre = _sans_metadonnees(propre)
            if format_source == "JPEG" and propre.mode not in ("RGB", "L"):
                propre = propre.convert("RGB")

            sortie = io.BytesIO()
            options: dict[str, object] = {}
            if format_source == "JPEG":
                options = {"quality": 90, "optimize": True}
            elif format_source == "PNG":
                options = {"optimize": True}
            # Aucun paramètre exif/icc_profile/pnginfo : Pillow n'écrit donc
            # aucune métadonnée de l'image d'origine.
            propre.save(sortie, format=format_source, **options)
            return sortie.getvalue(), _EXTENSIONS[format_source]

    except _PhotoRefusee:
        raise ValueError(MESSAGE_PHOTO_REFUSEE) from None
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        SyntaxError,
        ValueError,
    ) as erreur:
        raise ValueError(MESSAGE_PHOTO_REFUSEE) from erreur
