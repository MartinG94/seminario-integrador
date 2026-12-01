"""Generación del PDF oficial del Balance Cuatrimestral Art. 137 (SCRUM-124)."""

from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from expedientes.services.resolution_pdf import (
    COLOR_BORDER,
    COLOR_CYAN,
    COLOR_CYAN_BRIGHT,
    COLOR_MUTED,
    COLOR_NAVY,
    COLOR_SURFACE,
    COLOR_TEXT,
    TD_LOGO_PATH,
    _build_aveit_shield,
    _section_header,
)


def _fmt_pts(value: Any) -> str:
    return f"{float(value or 0.0):.2f}"


def build_balance_cuatrimestral_pdf(balance: dict[str, Any]) -> bytes:
    """Construye el PDF A4 institucional del Balance Cuatrimestral de Auditoría Interna."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title="Balance Cuatrimestral Art. 137 - AVEIT",
    )

    styles = getSampleStyleSheet()
    style_title = ParagraphStyle(
        "AveitBalTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=12.5,
        leading=15,
        textColor=COLOR_NAVY,
        alignment=TA_LEFT,
    )
    style_subtitle = ParagraphStyle(
        "AveitBalSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=COLOR_MUTED,
    )
    style_sec = ParagraphStyle(
        "AveitBalSec",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        leading=12,
        textColor=COLOR_NAVY,
    )
    style_cell = ParagraphStyle(
        "AveitBalCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9.5,
        textColor=COLOR_TEXT,
    )
    style_cell_right = ParagraphStyle(
        "AveitBalCellRight",
        parent=style_cell,
        alignment=TA_RIGHT,
    )
    style_cell_center = ParagraphStyle(
        "AveitBalCellCenter",
        parent=style_cell,
        alignment=TA_CENTER,
    )
    style_th = ParagraphStyle(
        "AveitBalTh",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9.5,
        textColor=colors.white,
    )
    style_footer = ParagraphStyle(
        "AveitBalFooter",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=10,
        textColor=COLOR_MUTED,
    )

    story: list[Any] = []

    # Encabezado institucional con escudo/logo AVEIT
    logo_cell: Any = _build_aveit_shield(38.0)
    if TD_LOGO_PATH.exists():
        try:
            logo_cell = Image(str(TD_LOGO_PATH), width=14 * mm, height=14 * mm)
        except Exception:
            logo_cell = _build_aveit_shield(38.0)

    periodo = balance["periodo"]
    filtros = balance["filtros"]
    kpis = balance["kpis"]

    header_text = [
        Paragraph("BALANCE CUATRIMESTRAL DE AUDITORÍA INTERNA — ART. 137", style_title),
        Paragraph(
            escape(
                f"Período: {periodo['label']} ({periodo['fecha_inicio']} al {periodo['fecha_fin']})"
            ),
            style_subtitle,
        ),
        Paragraph(
            escape(f"Filtro Subcomisión: {filtros['subcomision_nombre']}"),
            style_subtitle,
        ),
    ]
    header_tbl = Table([[logo_cell, header_text]], colWidths=[18 * mm, 154 * mm])
    header_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(header_tbl)
    story.append(Spacer(1, 3 * mm))
    story.append(HRFlowable(width="100%", thickness=1.5, color=COLOR_CYAN_BRIGHT))
    story.append(Spacer(1, 4 * mm))

    # KPIs Resumen
    story.append(_section_header("1. INDICADORES GLOBALES DEL PERÍODO", style_sec))
    story.append(Spacer(1, 2 * mm))
    kpi_rows = [
        [
            Paragraph("Socios Evaluados", style_th),
            Paragraph("Con Movimientos", style_th),
            Paragraph("Asientos Libro Mayor", style_th),
            Paragraph("Pts. Positivos", style_th),
            Paragraph("Pts. Negativos", style_th),
            Paragraph("Saldo Período", style_th),
            Paragraph("Saldo Acumulado", style_th),
        ],
        [
            Paragraph(str(kpis["total_socios"]), style_cell_center),
            Paragraph(str(kpis["socios_con_movimientos"]), style_cell_center),
            Paragraph(str(kpis["total_asientos"]), style_cell_center),
            Paragraph(_fmt_pts(kpis["puntos_positivos"]), style_cell_right),
            Paragraph(_fmt_pts(kpis["puntos_negativos"]), style_cell_right),
            Paragraph(_fmt_pts(kpis["saldo_periodo"]), style_cell_right),
            Paragraph(_fmt_pts(kpis["saldo_acumulado"]), style_cell_right),
        ],
    ]
    kpi_tbl = Table(
        kpi_rows,
        colWidths=[24 * mm, 24 * mm, 26 * mm, 24 * mm, 24 * mm, 24 * mm, 26 * mm],
    )
    kpi_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), COLOR_NAVY),
                ("BACKGROUND", (0, 1), (-1, 1), COLOR_SURFACE),
                ("GRID", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(kpi_tbl)
    story.append(Spacer(1, 4 * mm))

    # Desglose por Subcomisión
    story.append(
        _section_header(
            "2. DESGLOSE POR SUBCOMISIÓN (CON SUBTOTALES JUNIOR 1°-2° / SENIOR 3°-6°)", style_sec
        )
    )
    story.append(Spacer(1, 2 * mm))
    sub_rows = [
        [
            Paragraph("Subcomisión", style_th),
            Paragraph("Socios", style_th),
            Paragraph("Junior (1-2)", style_th),
            Paragraph("Senior (3-6)", style_th),
            Paragraph("Pts. (+)", style_th),
            Paragraph("Pts. (-)", style_th),
            Paragraph("Saldo Per.", style_th),
            Paragraph("Saldo Acum.", style_th),
        ]
    ]
    for s in balance["desglose_subcomisiones"]:
        sub_rows.append(
            [
                Paragraph(escape(s["subcomision_nombre"]), style_cell),
                Paragraph(str(s["total_socios"]), style_cell_center),
                Paragraph(
                    f"{s['junior']['total_socios']} ({_fmt_pts(s['junior']['saldo_acumulado'])})",
                    style_cell_right,
                ),
                Paragraph(
                    f"{s['senior']['total_socios']} ({_fmt_pts(s['senior']['saldo_acumulado'])})",
                    style_cell_right,
                ),
                Paragraph(_fmt_pts(s["puntos_positivos"]), style_cell_right),
                Paragraph(_fmt_pts(s["puntos_negativos"]), style_cell_right),
                Paragraph(_fmt_pts(s["saldo_periodo"]), style_cell_right),
                Paragraph(_fmt_pts(s["saldo_acumulado"]), style_cell_right),
            ]
        )
    if len(sub_rows) == 1:
        sub_rows.append([Paragraph("Sin datos registrados", style_cell)] + [""] * 7)

    sub_tbl = Table(
        sub_rows,
        colWidths=[40 * mm, 13 * mm, 25 * mm, 25 * mm, 17 * mm, 17 * mm, 17 * mm, 18 * mm],
        repeatRows=1,
    )
    sub_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), COLOR_NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, COLOR_SURFACE]),
                ("GRID", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(sub_tbl)
    story.append(Spacer(1, 4 * mm))

    # Desglose por Grupo Social
    story.append(_section_header("3. DESGLOSE POR GRUPO SOCIAL", style_sec))
    story.append(Spacer(1, 2 * mm))
    grp_rows = [
        [
            Paragraph("Grupo Social", style_th),
            Paragraph("Total Socios", style_th),
            Paragraph("Puntos Positivos", style_th),
            Paragraph("Puntos Negativos", style_th),
            Paragraph("Saldo Período", style_th),
            Paragraph("Saldo Acumulado", style_th),
        ]
    ]
    for g in balance["desglose_grupos"]:
        grp_rows.append(
            [
                Paragraph(escape(g["grupo"]), style_cell),
                Paragraph(str(g["total_socios"]), style_cell_center),
                Paragraph(_fmt_pts(g["puntos_positivos"]), style_cell_right),
                Paragraph(_fmt_pts(g["puntos_negativos"]), style_cell_right),
                Paragraph(_fmt_pts(g["saldo_periodo"]), style_cell_right),
                Paragraph(_fmt_pts(g["saldo_acumulado"]), style_cell_right),
            ]
        )
    if len(grp_rows) == 1:
        grp_rows.append([Paragraph("Sin datos registrados", style_cell)] + [""] * 5)

    grp_tbl = Table(
        grp_rows,
        colWidths=[34 * mm, 24 * mm, 28 * mm, 28 * mm, 28 * mm, 30 * mm],
        repeatRows=1,
    )
    grp_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), COLOR_NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, COLOR_SURFACE]),
                ("GRID", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(grp_tbl)
    story.append(Spacer(1, 4 * mm))

    # Nómina Nominal de Socios
    story.append(_section_header("4. NÓMINA NOMINAL DE SOCIOS", style_sec))
    story.append(Spacer(1, 2 * mm))
    nom_rows = [
        [
            Paragraph("N° Socio", style_th),
            Paragraph("Apellido y Nombre", style_th),
            Paragraph("Grupo", style_th),
            Paragraph("Categoría", style_th),
            Paragraph("Subcomisión", style_th),
            Paragraph("Pts. (+)", style_th),
            Paragraph("Pts. (-)", style_th),
            Paragraph("Saldo Per.", style_th),
            Paragraph("Acum.", style_th),
        ]
    ]
    for item in balance["nomina_socios"]:
        nom_rows.append(
            [
                Paragraph(str(item["numero_socio"] or item["socio_id"]), style_cell_center),
                Paragraph(escape(f"{item['apellido']}, {item['nombre']}"), style_cell),
                Paragraph(escape(item["grupo"]), style_cell_center),
                Paragraph(escape(item["categoria_display"]), style_cell_center),
                Paragraph(escape(item["subcomision"]), style_cell),
                Paragraph(_fmt_pts(item["puntos_positivos"]), style_cell_right),
                Paragraph(_fmt_pts(item["puntos_negativos"]), style_cell_right),
                Paragraph(_fmt_pts(item["saldo_periodo"]), style_cell_right),
                Paragraph(_fmt_pts(item["saldo_acumulado"]), style_cell_right),
            ]
        )
    if len(nom_rows) == 1:
        nom_rows.append([Paragraph("Sin socios en la nómina", style_cell)] + [""] * 8)

    nom_tbl = Table(
        nom_rows,
        colWidths=[15 * mm, 38 * mm, 13 * mm, 15 * mm, 33 * mm, 14 * mm, 14 * mm, 15 * mm, 15 * mm],
        repeatRows=1,
    )
    nom_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), COLOR_CYAN),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, COLOR_SURFACE]),
                ("GRID", (0, 0), (-1, -1), 0.4, COLOR_BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ]
        )
    )
    story.append(nom_tbl)
    story.append(Spacer(1, 5 * mm))

    # Pie de integridad con timestamp y SHA-256
    story.append(HRFlowable(width="100%", thickness=0.75, color=COLOR_BORDER))
    story.append(Spacer(1, 2 * mm))
    ts = timezone.localtime(timezone.now()).strftime("%Y-%m-%d %H:%M:%S %Z")
    story.append(Paragraph(escape(f"Emitido: {ts}"), style_footer))
    story.append(Paragraph(escape(f"SHA-256 Integridad: {balance['sha256_hash']}"), style_footer))

    doc.build(story)
    return buffer.getvalue()
