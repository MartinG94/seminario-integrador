"""Generación del PDF agregado para balances cuatrimestrales."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from html import escape
from io import BytesIO
from typing import Any

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

COLOR_NAVY = colors.HexColor("#151846")
COLOR_CYAN = colors.HexColor("#0097A7")
COLOR_TEXT = colors.HexColor("#1E293B")
COLOR_MUTED = colors.HexColor("#64748B")
COLOR_SURFACE = colors.HexColor("#F8FAFC")
COLOR_BORDER = colors.HexColor("#CBD5E1")


def _format_period_date(value: Any) -> str:
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if not value:
        return "—"
    try:
        return date.fromisoformat(str(value)).strftime("%d/%m/%Y")
    except ValueError:
        return "—"


def _format_decimal(value: Any) -> str:
    try:
        amount = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        amount = Decimal("0.00")
    formatted = f"{amount:,.2f}"
    return formatted.replace(",", "_").replace(".", ",").replace("_", ".")


def _paragraph(value: Any, style: ParagraphStyle) -> Paragraph:
    text = "—" if value is None or value == "" else str(value)
    return Paragraph(escape(text), style)


def _on_page(canvas, document) -> None:
    canvas.saveState()
    page_width, page_height = landscape(A4)
    canvas.setFillColor(COLOR_NAVY)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawString(
        document.leftMargin,
        page_height - 9 * mm,
        "A.V.E.I.T. · Tribunal de Disciplina",
    )
    canvas.setFillColor(COLOR_MUTED)
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(page_width - document.rightMargin, 8 * mm, f"Página {document.page}")
    canvas.restoreState()


def build_balance_cuatrimestral_pdf(
    report: dict[str, Any], *, generated_at: datetime | None = None
) -> bytes:
    """Renderiza únicamente agregados de `ReportesMetricsService`, sin datos privados."""
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title="Balance Cuatrimestral de Disciplina",
        author="A.V.E.I.T. · Tribunal de Disciplina",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "BalanceTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=16,
        leading=20,
        textColor=COLOR_NAVY,
        alignment=TA_LEFT,
        spaceAfter=3 * mm,
    )
    meta_style = ParagraphStyle(
        "BalanceMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=COLOR_MUTED,
    )
    section_style = ParagraphStyle(
        "BalanceSection",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=13,
        textColor=COLOR_NAVY,
        spaceBefore=2 * mm,
        spaceAfter=2 * mm,
    )
    cell_style = ParagraphStyle(
        "BalanceCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9,
        textColor=COLOR_TEXT,
    )
    header_style = ParagraphStyle(
        "BalanceHeader",
        parent=cell_style,
        fontName="Helvetica-Bold",
        textColor=colors.white,
        alignment=TA_CENTER,
    )

    filters = report.get("filtros_aplicados") or {}
    metrics = (report.get("kpis_resumen") or {}).get("puntos_y_riesgo") or {}
    year = filters.get("anio") or "—"
    quarter = str(filters.get("cuatrimestre") or "").strip()
    quarter_label = f"Cuatrimestre {quarter}" if quarter else "Período institucional"
    generated = generated_at or timezone.now()
    if timezone.is_aware(generated):
        generated = timezone.localtime(generated)

    story = [
        Paragraph("Balance Cuatrimestral de Disciplina", title_style),
        Paragraph(
            f"Año: {escape(str(year))} · {escape(quarter_label)} · "
            f"Período: {_format_period_date(filters.get('fecha_desde'))} al "
            f"{_format_period_date(filters.get('fecha_hasta'))} · "
            f"Generado: {generated.strftime('%d/%m/%Y %H:%M')}",
            meta_style,
        ),
        Paragraph(
            f"Fuente: {escape(str(report.get('fuente') or 'Libro mayor institucional'))} · "
            f"Agrupación por padrón vigente al "
            f"{_format_period_date(report.get('agrupacion_vigente_al'))}.",
            meta_style,
        ),
        Spacer(1, 4 * mm),
        Paragraph("Resumen de puntos y seguimiento", section_style),
    ]

    totals = [
        [
            _paragraph("Puntos positivos", header_style),
            _paragraph("Puntos negativos", header_style),
            _paragraph("Saldo neto", header_style),
            _paragraph("Socios en alerta", header_style),
            _paragraph("Socios en riesgo", header_style),
        ],
        [
            _paragraph(_format_decimal(metrics.get("puntos_positivos")), cell_style),
            _paragraph(_format_decimal(metrics.get("puntos_negativos")), cell_style),
            _paragraph(_format_decimal(metrics.get("saldo_neto")), cell_style),
            _paragraph(metrics.get("socios_alerta_preventiva", 0), cell_style),
            _paragraph(metrics.get("socios_riesgo_estatutario", 0), cell_style),
        ],
    ]
    totals_table = Table(totals, colWidths=[None] * 5, repeatRows=1, hAlign="LEFT")
    totals_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), COLOR_NAVY),
                ("BACKGROUND", (0, 1), (-1, 1), COLOR_SURFACE),
                ("BOX", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, COLOR_BORDER),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.extend([totals_table, Spacer(1, 5 * mm)])
    story.append(Paragraph("Desglose por subcomisión y categoría social", section_style))

    rows = report.get("balance_subcomisiones_y_categorias") or []
    headers = [
        "Subcomisión",
        "Socios",
        "Puntos +",
        "Puntos −",
        "Saldo neto",
        "Pasivo · socios",
        "Pasivo · saldo",
        "Activo · socios",
        "Activo · saldo",
        "Alerta",
        "Riesgo",
    ]
    table_data = [[_paragraph(label, header_style) for label in headers]]
    for row in rows:
        categories = row.get("desglose_categorias") or {}
        passive = categories.get("pasivo") or {}
        active = categories.get("activo") or {}
        values = [
            row.get("subcomision_nombre"),
            row.get("total_socios", 0),
            _format_decimal(row.get("puntos_positivos")),
            _format_decimal(row.get("puntos_negativos")),
            _format_decimal(row.get("saldo_neto")),
            passive.get("total_socios", 0),
            _format_decimal(passive.get("saldo_neto")),
            active.get("total_socios", 0),
            _format_decimal(active.get("saldo_neto")),
            row.get("socios_alerta_preventiva", 0),
            row.get("socios_riesgo_estatutario", 0),
        ]
        table_data.append([_paragraph(value, cell_style) for value in values])

    if not rows:
        empty_row = [_paragraph("Sin datos para el período seleccionado.", cell_style)] + [""] * 10
        table_data.append(empty_row)

    available_width = landscape(A4)[0] - document.leftMargin - document.rightMargin
    column_fractions = (0.18, 0.07, 0.08, 0.08, 0.08, 0.09, 0.09, 0.09, 0.09, 0.07, 0.08)
    widths = [available_width * fraction for fraction in column_fractions]
    balance_table = Table(
        table_data,
        colWidths=widths,
        repeatRows=1,
        splitByRow=1,
        hAlign="LEFT",
    )
    balance_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), COLOR_CYAN),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, COLOR_SURFACE]),
                ("BOX", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, COLOR_BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(balance_table)
    document.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return output.getvalue()
