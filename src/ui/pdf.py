"""Export PDF d'un scénario RoadWatch (reportlab).

Le PDF reprend le résumé, les indicateurs, la liste des tronçons fermés et le
tableau avant/après. La carte Folium n'est pas incluse : sa capture demanderait
un moteur de rendu navigateur supplémentaire.
"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

#: Nombre maximal de lignes du tableau dans le PDF.
LIGNES_MAX: int = 60

#: Couleurs du rapport, alignées sur la palette de l'application.
OXFORD = "#02122F"
STEEL = "#495B7D"
SURFACE = "#F0ECDD"


def _texte(valeur: object) -> str:
    return "—" if valeur is None or valeur == "" else str(valeur)


def scenario_pdf_bytes(
    titre: str,
    resume: str,
    indicateurs: dict,
    fermetures: list[str],
    table: pd.DataFrame,
) -> bytes:
    """Construit le rapport PDF d'un scénario et renvoie ses octets."""
    tampon = BytesIO()
    document = SimpleDocTemplate(
        tampon,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="MeteoGuard TTA — scénario RoadWatch",
        author="MeteoGuard TTA",
    )
    styles = getSampleStyleSheet()
    style_titre = ParagraphStyle(
        "TitreRapport",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=17,
        leading=21,
        textColor=colors.HexColor(OXFORD),
        spaceAfter=4,
    )
    style_sous_titre = ParagraphStyle(
        "SousTitre",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        textColor=colors.HexColor(STEEL),
        spaceAfter=10,
    )
    style_section = ParagraphStyle(
        "SectionRapport",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        textColor=colors.HexColor(OXFORD),
        spaceBefore=8,
        spaceAfter=4,
    )
    style_texte = ParagraphStyle(
        "TexteRapport",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=13,
        spaceAfter=4,
    )

    histoire: list[object] = [
        Paragraph("MeteoGuard TTA — rapport de simulation RoadWatch", style_titre),
        Paragraph(
            f"{titre} · généré le "
            f"{datetime.now().strftime('%d/%m/%Y à %H:%M')}",
            style_sous_titre,
        ),
        Paragraph(resume, style_texte),
        Paragraph("Indicateurs", style_section),
    ]

    lignes_indicateurs = [
        ("Tronçons fermés", indicateurs.get("troncons_fermes", 0)),
        ("Villages impactés", indicateurs.get("villages_impactes", 0)),
        (
            "Isolés d'au moins une destination",
            indicateurs.get("villages_isoles_au_moins_une", 0),
        ),
        (
            "Isolés de toutes les destinations",
            indicateurs.get("villages_isoles_toutes", 0),
        ),
        (
            "Allongement maximal (min)",
            f"{float(indicateurs.get('allongement_max', 0.0)):.0f}",
        ),
    ]
    table_indicateurs = Table(
        [[libelle, _texte(valeur)] for libelle, valeur in lignes_indicateurs],
        colWidths=[90 * mm, 40 * mm],
    )
    table_indicateurs.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 9),
                ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor(STEEL)),
                ("TEXTCOLOR", (1, 0), (1, -1), colors.HexColor(OXFORD)),
                ("FONT", (1, 0), (1, -1), "Helvetica-Bold", 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("LINEBELOW", (0, 0), (-1, -2), 0.3, colors.HexColor(SURFACE)),
            ]
        )
    )
    histoire.extend([table_indicateurs, Paragraph("Tronçons fermés", style_section)])

    if fermetures:
        for libelle in fermetures[:40]:
            histoire.append(Paragraph(f"• {libelle}", style_texte))
        if len(fermetures) > 40:
            histoire.append(
                Paragraph(
                    f"… et {len(fermetures) - 40} autre(s) tronçon(s).", style_texte
                )
            )
    else:
        histoire.append(Paragraph("Aucun tronçon fermé.", style_texte))

    histoire.append(Paragraph("Temps avant / après", style_section))
    colonnes = ["village", "destination", "statut", "temps_avant", "temps_apres", "delta_t"]
    entetes = ["Village", "Destination", "Statut", "Avant (min)", "Après (min)", "Écart (min)"]
    lignes: list[list[str]] = [entetes]
    for ligne in table.head(LIGNES_MAX).itertuples(index=False):
        lignes.append(
            [_texte(getattr(ligne, colonne, "")) for colonne in colonnes]
        )
    table_scenario = Table(
        lignes,
        colWidths=[32 * mm, 34 * mm, 38 * mm, 22 * mm, 22 * mm, 22 * mm],
        repeatRows=1,
    )
    table_scenario.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(SURFACE)),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor(OXFORD)),
                ("FONT", (0, 1), (-1, -1), "Helvetica", 7.5),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D9D3C2")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    histoire.append(table_scenario)
    if len(table) > LIGNES_MAX:
        histoire.append(
            Paragraph(
                f"Tableau limité aux {LIGNES_MAX} premières lignes sur {len(table)} ; "
                "le CSV contient l'ensemble.",
                style_texte,
            )
        )

    histoire.append(Spacer(1, 6 * mm))
    histoire.append(
        Paragraph(
            "Temps de trajet estimés à partir de vitesses par type de route, non "
            "mesurés sur le terrain. Les points d'inondation proviennent de la "
            "presse et des signalements citoyens validés ; la susceptibilité est "
            "celle des couches de la Géoinformation, ou de démonstration si elles "
            "sont absentes. La carte n'est pas incluse dans ce PDF ; elle reste "
            "consultable dans l'application.",
            ParagraphStyle(
                "Note",
                parent=style_texte,
                fontSize=7.5,
                textColor=colors.HexColor(STEEL),
            ),
        )
    )

    document.build(histoire)
    return tampon.getvalue()
