"""Tests de la lecture tolérante des dates et des filtres d'événements."""

from __future__ import annotations

import pandas as pd
import pytest

from src.demo.reports import (
    event_year,
    load_flood_events,
    parse_event_date,
)
from src.ui.events import (
    TOUTES_ANNEES,
    annees_evenements,
    badge_precision,
    detail_evenement,
    detail_evenement_html,
    filtrer_evenements,
    filtrer_par_precision,
    lien_source,
    lien_source_html,
    precision_libelle,
    tableau_evenements_html,
    trier_evenements,
)


@pytest.mark.parametrize(
    ("valeur", "annee", "mois", "jour"),
    [
        ("1970-01", 1970, 1, 1),
        ("1998-12", 1998, 12, 1),
        ("2010-03", 2010, 3, 1),
        ("2013-08-29", 2013, 8, 29),
        ("2022-04-04/2022-04-05", 2022, 4, 4),
        ("2022-04-04 - 2022-04-05", 2022, 4, 4),
        ("2022-04-04 au 2022-04-05", 2022, 4, 4),
    ],
)
def test_lecture_tolerante_des_dates(
    valeur: str, annee: int, mois: int, jour: int
) -> None:
    """Année seule, mois facultatif et période sont lus sans erreur."""
    date = parse_event_date(valeur)

    assert date is not None
    assert (date.year, date.month, date.day) == (annee, mois, jour)
    assert event_year(valeur) == annee


@pytest.mark.parametrize("valeur", ["", "   ", None, "inconnu", pd.NaT])
def test_dates_illisibles_sans_exception(valeur: object) -> None:
    """Une date incompréhensible renvoie ``None``, sans lever d'exception."""
    assert parse_event_date(valeur) is None
    assert event_year(valeur) is None


def test_date_partielle_invalide_garde_l_annee() -> None:
    """Mois/jour impossibles : l'année reste connue, la date n'est pas inventée."""
    date = parse_event_date("2022-13-40")

    assert date is not None
    assert date.year == 2022
    assert (date.month, date.day) == (1, 1)


def _evenements() -> pd.DataFrame:
    """Trois événements aux dates irrégulières."""
    return pd.DataFrame(
        {
            "date": ["2010-03", "2022-04-04/2022-04-05", "1970-01"],
            "lieu": ["Martil", "Martil", "Tétouan"],
            "lat": [35.61, 35.62, 35.56],
            "lon": [-5.27, -5.30, -5.36],
            "type": ["Inondation"] * 3,
            "source": ["Le Matin 2010", "", "Le Monde 1970"],
        }
    )


def test_filtres_et_annees() -> None:
    """Le filtre par année reconnaît la première date d'une période."""
    evenements = _evenements()

    assert annees_evenements(evenements) == ["2022", "2010", "1970"]
    assert filtrer_evenements(evenements, "2022")["lieu"].tolist() == ["Martil"]
    assert filtrer_evenements(evenements, "1970")["date"].tolist() == ["1970-01"]
    assert len(filtrer_evenements(evenements, TOUTES_ANNEES)) == 3
    assert len(filtrer_evenements(evenements, None)) == 3


def test_tri_chronologique_et_chaine_origine() -> None:
    """Le tri suit les dates analysées, l'affichage garde la chaîne d'origine."""
    evenements = _evenements()

    tries = trier_evenements(evenements)

    assert tries["date"].tolist() == ["2022-04-04/2022-04-05", "2010-03", "1970-01"]
    assert "date_analysee" not in tries.columns


def test_liens_et_precision() -> None:
    """``source_url`` devient un lien, ``precision`` un complément de type."""
    assert lien_source("Bladi.net", "https://exemple.org/a") == "[Bladi.net](https://exemple.org/a)"
    assert lien_source("Bladi.net", "javascript:alert(1)") == "Bladi.net"
    assert lien_source("", "") == "—"

    evenement = type("Evenement", (), {"type": "Inondation", "precision": "quartier"})()
    assert detail_evenement(evenement) == "Inondation · quartier"
    sans_precision = type("Evenement", (), {"type": "Inondation"})()
    assert detail_evenement(sans_precision) == "Inondation"


def test_badges_et_liens_html() -> None:
    """La précision s'affiche en pastille et le lien source s'ouvre à part."""
    assert precision_libelle("Exacte") == "exacte"
    assert precision_libelle(" QUARTIER ") == "quartier"
    assert precision_libelle("Ville") == "ville"
    assert precision_libelle("") is None
    assert precision_libelle("inconnu") is None

    badge = badge_precision("Exacte")
    assert "mg-precision-badge" in badge and ">exacte<" in badge
    assert badge_precision("") == ""
    assert badge_precision(None) == ""

    assert lien_source_html("Bladi.net", "") == "Bladi.net"
    assert lien_source_html("", "") == "—"
    lien = lien_source_html("Test", "https://exemple.org/a?b=1&c=2")
    assert 'target="_blank"' in lien and 'rel="noopener"' in lien
    assert "b=1&amp;c=2" in lien
    assert "<a" not in lien_source_html("Test", "javascript:alert(1)")

    evenement = type(
        "Evenement", (), {"type": "Inondation", "precision": "quartier"}
    )()
    assert detail_evenement_html(evenement).startswith("Inondation<span")


def test_tableau_evenements_html() -> None:
    """Le tableau HTML conserve toutes les lignes, un badge et un lien par ligne."""
    evenements = pd.DataFrame(
        {
            "date": ["1970-01", "2026-01-29", "2010-03"],
            "lieu": ["Tétouan", "Martil", "M'diq"],
            "lat": [35.5, 35.6, 35.7],
            "lon": [-5.3, -5.3, -5.3],
            "type": ["inondation"] * 3,
            "source": ["Le Monde", "Médias24", "Signalement citoyen S-1"],
            "source_url": ["https://a.test/1", "https://a.test/2", ""],
            "precision": ["ville", "exacte", ""],
        }
    )

    tableau = tableau_evenements_html(evenements)

    assert tableau.count("<tr>") == 4  # en-tête + 3 lignes
    assert tableau.count('target="_blank"') == 2
    assert tableau.count("mg-precision-badge") == 2
    assert "<td>—</td>" in tableau
    assert tableau_evenements_html(pd.DataFrame()) == ""


def test_filtre_par_precision() -> None:
    """Le filtre de validation ne garde que « exacte » et « quartier »."""
    evenements = pd.DataFrame(
        {
            "date": ["1970-01", "2010-03", "2026-01-29", "2021-03-05"],
            "lieu": ["A", "B", "C", "D"],
            "lat": [35.5, 35.6, 35.7, 35.8],
            "lon": [-5.3, -5.3, -5.3, -5.3],
            "type": ["inondation"] * 4,
            "source": ["presse"] * 4,
            "precision": ["ville", "exacte", "Quartier", ""],
        }
    )

    gardes = filtrer_par_precision(evenements)

    assert gardes["lieu"].tolist() == ["B", "C"]
    # Sans colonne de précision, rien n'est masqué.
    assert len(filtrer_par_precision(evenements.drop(columns=["precision"]))) == 4
    assert filtrer_par_precision(pd.DataFrame()).empty
    # Le filtre est facultatif : le tableau d'origine reste intact.
    assert len(evenements) == 4


def test_fichier_evenements_reel() -> None:
    """Le fichier final de la Géoinformation se lit intégralement."""
    evenements = load_flood_events()

    assert len(evenements) == 20
    assert list(evenements.columns) == [
        "date",
        "lieu",
        "lat",
        "lon",
        "type",
        "source",
        "source_url",
        "precision",
    ]
    assert evenements["precision"].value_counts().to_dict() == {
        "quartier": 10,
        "ville": 7,
        "exacte": 3,
    }
    assert all(
        adresse.startswith("https://") for adresse in evenements["source_url"]
    )
    assert all(parse_event_date(valeur) is not None for valeur in evenements["date"])
    assert evenements[["date", "lat", "lon"]].duplicated().sum() == 0
