"""Tests du nettoyage des photos de signalement (``src/database/photos.py``).

Aucune vraie photo : les images sont générées par les tests avec Pillow.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin

from src.database import database as backend
from src.database.photos import MAX_PHOTO_PIXELS, nettoyer_photo

#: Marqueur unique placé dans les métadonnées de l'original.
SENTINELLE = "SENTINELLE-EXIF-GPS"


def _jpeg_avec_exif() -> bytes:
    """JPEG réel portant un EXIF avec GPS et une description reconnaissable."""
    image = Image.new("RGB", (60, 40), (200, 30, 40))
    exif = Image.Exif()
    exif[0x010E] = SENTINELLE  # ImageDescription
    exif[0x0112] = 1  # Orientation normale
    exif[0x8825] = {1: "N", 2: (35.0, 34.0, 0.0), 3: "W", 4: (5.0, 21.0, 0.0)}
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", exif=exif)
    return tampon.getvalue()


def _png_avec_texte() -> bytes:
    """PNG réel portant un bloc texte tEXt."""
    image = Image.new("RGB", (60, 40), (10, 200, 120))
    infos = PngImagePlugin.PngInfo()
    infos.add_text("Commentaire", SENTINELLE)
    tampon = io.BytesIO()
    image.save(tampon, format="PNG", pnginfo=infos)
    return tampon.getvalue()


@pytest.fixture()
def dossier_photos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirige l'enregistrement des photos vers un dossier temporaire."""
    dossier = tmp_path / "data" / "uploads" / "signalements"
    dossier.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(backend, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(backend, "PHOTO_DIR", dossier)
    return dossier


# --------------------------------------------------------------------------- #
# Nettoyage
# --------------------------------------------------------------------------- #


def test_jpeg_exif_gps_supprime() -> None:
    original = _jpeg_avec_exif()
    assert SENTINELLE.encode() in original
    assert dict(Image.open(io.BytesIO(original)).getexif())

    nettoye, extension = nettoyer_photo(original)

    assert extension == "jpg"
    assert nettoye != original
    exif = Image.open(io.BytesIO(nettoye)).getexif()
    assert dict(exif) == {}
    assert 0x8825 not in exif  # aucune balise GPS
    assert SENTINELLE.encode() not in nettoye


def test_png_bloc_texte_supprime() -> None:
    original = _png_avec_texte()
    with Image.open(io.BytesIO(original)) as image:
        assert "Commentaire" in image.info

    nettoye, extension = nettoyer_photo(original)

    assert extension == "png"
    with Image.open(io.BytesIO(nettoye)) as image:
        assert "Commentaire" not in image.info
        assert SENTINELLE.encode() not in nettoye
    assert SENTINELLE.encode() not in nettoye


def test_dimensions_conservees() -> None:
    nettoye, _ = nettoyer_photo(_jpeg_avec_exif())
    with Image.open(io.BytesIO(nettoye)) as image:
        assert image.size == (60, 40)


def test_orientation_visuelle_conservee() -> None:
    """Une photo marquée « à faire pivoter » garde son rendu visuel."""
    image = Image.new("RGB", (40, 70), (30, 60, 90))
    exif = Image.Exif()
    exif[0x0112] = 6  # rotation de 90° à l'affichage
    tampon = io.BytesIO()
    image.save(tampon, format="JPEG", exif=exif)

    nettoye, _ = nettoyer_photo(tampon.getvalue())

    with Image.open(io.BytesIO(nettoye)) as resultat:
        assert resultat.size == (70, 40)
        assert dict(resultat.getexif()) == {}


def test_contenu_non_image_refuse() -> None:
    with pytest.raises(ValueError) as erreur:
        nettoyer_photo(b"pas une image du tout")
    assert "illisible" in str(erreur.value).casefold()


def test_image_demesuree_refusee() -> None:
    image = Image.new("RGB", (MAX_PHOTO_PIXELS + 1, 1), (0, 0, 0))
    tampon = io.BytesIO()
    image.save(tampon, format="PNG")

    with pytest.raises(ValueError) as erreur:
        nettoyer_photo(tampon.getvalue())
    assert "trop grande" in str(erreur.value).casefold()


# --------------------------------------------------------------------------- #
# Enregistrement : seul le contenu nettoyé touche le disque
# --------------------------------------------------------------------------- #


def test_dossier_upload_ne_contient_jamais_l_original(dossier_photos: Path) -> None:
    original = _jpeg_avec_exif()

    chemin = backend.enregistrer_photo(original, "crue.jpg")

    assert chemin is not None
    fichiers = list(dossier_photos.iterdir())
    assert len(fichiers) == 1
    enregistre = fichiers[0].read_bytes()
    assert enregistre != original
    assert SENTINELLE.encode() not in enregistre
    assert dict(Image.open(dossier_photos / Path(chemin).name).getexif()) == {}


def test_nom_photo_contient_point_avant_extension(dossier_photos: Path) -> None:
    chemin = backend.enregistrer_photo(_jpeg_avec_exif(), "crue.jpg")

    assert chemin is not None
    nom = Path(chemin).name
    assert "." in nom
    assert nom.endswith(".jpg")


def test_photo_refusee_ne_laisse_aucun_fichier(dossier_photos: Path) -> None:
    with pytest.raises(ValueError):
        backend.enregistrer_photo(b"\xff\xd8\xff" + b"contenu illisible", "crue.jpg")

    assert not any(dossier_photos.iterdir())
