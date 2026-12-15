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
from reportlab.pdfgen import canvas as pdfcanvas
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
    COLOR_NAVY,
    TD_LOGO_PATH,
    _build_aveit_shield,
)

# Paleta institucional AVEIT 2026 (DESIGN.md)
COLOR_ACCENT = colors.HexColor("#6E9DDC")
COLOR_TINT = colors.HexColor("#B3D3E4")
COLOR_SURFACE = colors.HexColor("#F2EEE9")
COLOR_ROW_ALT = colors.HexColor("#F8FAFC")
COLOR_TEXT_PRIMARY = COLOR_NAVY
COLOR_TEXT_SECONDARY = colors.HexColor("#334155")
COLOR_BORDER = colors.HexColor("#D1D5DB")
COLOR_SUCCESS = colors.HexColor("#15803D")
COLOR_DANGER = colors.HexColor("#B91C1C")

CONTENT_WIDTH = 174 * mm


class NumberedCanvas(pdfcanvas.Canvas):
    """Canvas con paginación 'Página X de Y' y pie institucional Art. 137."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_page_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_page_footer(self, total_pages: int) -> None:
        self.saveState()
        self.setStrokeColor(COLOR_BORDER)
        self.setLineWidth(0.5)
        self.line(18 * mm, 14 * mm, 192 * mm, 14 * mm)
        self.setFont("Helvetica", 7.5)
        self.setFillColor(COLOR_TEXT_SECONDARY)
        self.drawString(
            18 * mm,
            9.5 * mm,
            "A.V.E.I.T. (UTN FRC) — Balance Cuatrimestral Art. 137 · Auditoría Interna",
        )
        self.drawRightString(
            192 * mm,
            9.5 * mm,
            f"Página {self._pageNumber} de {total_pages}",
        )
        self.restoreState()


def _fmt_pts(value: Any, *, signed: bool = False) -> str:
    num = float(value or 0.0)
    if signed and num > 0:
        return f"+{num:.2f}"
    return f"{num:.2f}"


def _semantic_hex(value: Any) -> str:
    num = float(value or 0.0)
    if num > 0:
        return "#15803D"
    if num < 0:
        return "#B91C1C"
    return "#334155"


def _pts_paragraph(
    value: Any,
    style: ParagraphStyle,
    *,
    bold: bool = False,
    signed: bool = False,
) -> Paragraph:
    text = escape(_fmt_pts(value, signed=signed))
    color_hex = _semantic_hex(value)
    if bold:
        return Paragraph(f'<font color="{color_hex}"><b>{text}</b></font>', style)
    return Paragraph(f'<font color="{color_hex}">{text}</font>', style)


def _section_banner(title: str, style: ParagraphStyle) -> Table:
    """Encabezado de sección editorial con acento lateral cyan institucional."""
    tbl = Table([[Paragraph(escape(title), style)]], colWidths=[CONTENT_WIDTH])
    tbl.setStyle(
        TableStyle(
            [
                ("LINEBEFORE", (0, 0), (0, 0), 3, COLOR_ACCENT),
                ("BACKGROUND", (0, 0), (0, 0), COLOR_SURFACE),
                ("LEFTPADDING", (0, 0), (0, 0), 8),
                ("RIGHTPADDING", (0, 0), (0, 0), 8),
                ("TOPPADDING", (0, 0), (0, 0), 5),
                ("BOTTOMPADDING", (0, 0), (0, 0), 5),
            ]
        )
    )
    return tbl


def _editorial_table_style(*, pad_v: float = 5.0, is_empty: bool = False) -> TableStyle:
    """Estilo editorial unificado: cabecera Navy, filas alternadas y bordes horizontales."""
    cmds: list[tuple[Any, ...]] = [
        ("BACKGROUND", (0, 0), (-1, 0), COLOR_NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, COLOR_ROW_ALT]),
        ("LINEABOVE", (0, 0), (-1, 0), 0.75, COLOR_NAVY),
        ("LINEBELOW", (0, 0), (-1, 0), 1.0, COLOR_ACCENT),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, COLOR_BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    if is_empty:
        cmds.append(("SPAN", (0, 1), (-1, 1)))
    return TableStyle(cmds)


def _build_kpi_cards(
    kpis: dict[str, Any],
    styles: dict[str, ParagraphStyle],
) -> Table:
    """Construye la fila ejecutiva de 4 tarjetas KPI con acento superior semántico."""
    saldo_per = float(kpis.get("saldo_periodo") or 0.0)
    saldo_accent = (
        COLOR_SUCCESS
        if saldo_per > 0
        else (COLOR_DANGER if saldo_per < 0 else COLOR_ACCENT)
    )

    card_specs = [
        (
            "SOCIOS EVALUADOS",
            str(kpis["total_socios"]),
            f"{kpis['socios_con_movimientos']} con mov. · {kpis['total_asientos']} asientos",
            "#151846",
            COLOR_NAVY,
        ),
        (
            "PUNTOS POSITIVOS",
            _fmt_pts(kpis["puntos_positivos"], signed=True),
            "Créditos del período",
            "#15803D",
            COLOR_SUCCESS,
        ),
        (
            "PUNTOS NEGATIVOS",
            _fmt_pts(kpis["puntos_negativos"]),
            "Débitos del período",
            "#B91C1C",
            COLOR_DANGER,
        ),
        (
            "SALDO DEL PERÍODO",
            _fmt_pts(saldo_per, signed=True),
            f"Acumulado: {_fmt_pts(kpis['saldo_acumulado'], signed=True)}",
            _semantic_hex(saldo_per),
            saldo_accent,
        ),
    ]

    row_cells: list[Any] = []
    style_cmds: list[tuple[Any, ...]] = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    card_w = 41.25 * mm
    gap_w = 3.0 * mm
    col_widths: list[float] = []

    for idx, (label, val, sub, val_hex, accent_color) in enumerate(card_specs):
        col_idx = idx * 2
        card_content = [
            Paragraph(escape(label), styles["kpi_label"]),
            Spacer(1, 2),
            Paragraph(f'<font color="{val_hex}"><b>{escape(val)}</b></font>', styles["kpi_value"]),
            Spacer(1, 2),
            Paragraph(escape(sub), styles["kpi_sub"]),
        ]
        row_cells.append(card_content)
        col_widths.append(card_w)
        style_cmds.extend(
            [
                ("BACKGROUND", (col_idx, 0), (col_idx, 0), colors.white),
                ("BOX", (col_idx, 0), (col_idx, 0), 0.5, COLOR_BORDER),
                ("LINEABOVE", (col_idx, 0), (col_idx, 0), 2.5, accent_color),
                ("LEFTPADDING", (col_idx, 0), (col_idx, 0), 7),
                ("RIGHTPADDING", (col_idx, 0), (col_idx, 0), 7),
                ("TOPPADDING", (col_idx, 0), (col_idx, 0), 6),
                ("BOTTOMPADDING", (col_idx, 0), (col_idx, 0), 6),
            ]
        )
        if idx < len(card_specs) - 1:
            row_cells.append("")
            col_widths.append(gap_w)
            style_cmds.extend(
                [
                    ("LEFTPADDING", (col_idx + 1, 0), (col_idx + 1, 0), 0),
                    ("RIGHTPADDING", (col_idx + 1, 0), (col_idx + 1, 0), 0),
                ]
            )

    tbl = Table([row_cells], colWidths=col_widths)
    tbl.setStyle(TableStyle(style_cmds))
    return tbl


def build_balance_cuatrimestral_pdf(balance: dict[str, Any]) -> bytes:
    """Construye el PDF A4 institucional del Balance Cuatrimestral de Auditoría Interna."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=20 * mm,
        title="Balance Cuatrimestral Art. 137 - AVEIT",
        author="Tribunal de Disciplina — A.V.E.I.T.",
    )

    base = getSampleStyleSheet()
    styles = {
        "overline": ParagraphStyle(
            "AveitBalOverline",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            leading=10,
            textColor=COLOR_ACCENT,
        ),
        "title": ParagraphStyle(
            "AveitBalTitle",
            parent=base["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=13.5,
            leading=16,
            textColor=COLOR_NAVY,
            alignment=TA_LEFT,
            spaceBefore=0,
            spaceAfter=1,
        ),
        "subtitle": ParagraphStyle(
            "AveitBalSubtitle",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=11.5,
            textColor=COLOR_TEXT_SECONDARY,
        ),
        "meta": ParagraphStyle(
            "AveitBalMeta",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.0,
            leading=11.5,
            textColor=COLOR_TEXT_PRIMARY,
        ),
        "meta_right": ParagraphStyle(
            "AveitBalMetaRight",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.0,
            leading=11.5,
            textColor=COLOR_TEXT_SECONDARY,
            alignment=TA_RIGHT,
        ),
        "kpi_label": ParagraphStyle(
            "AveitBalKpiLabel",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=6.8,
            leading=9,
            textColor=COLOR_TEXT_SECONDARY,
        ),
        "kpi_value": ParagraphStyle(
            "AveitBalKpiValue",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=14,
            leading=17,
            textColor=COLOR_NAVY,
        ),
        "kpi_sub": ParagraphStyle(
            "AveitBalKpiSub",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.0,
            leading=9.5,
            textColor=COLOR_TEXT_SECONDARY,
        ),
        "sec": ParagraphStyle(
            "AveitBalSec",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=12,
            textColor=COLOR_NAVY,
            spaceBefore=0,
            spaceAfter=0,
        ),
        "cell": ParagraphStyle(
            "AveitBalCell",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=10,
            textColor=COLOR_TEXT_PRIMARY,
        ),
        "cell_right": ParagraphStyle(
            "AveitBalCellRight",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=10,
            textColor=COLOR_TEXT_PRIMARY,
            alignment=TA_RIGHT,
        ),
        "cell_center": ParagraphStyle(
            "AveitBalCellCenter",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=10,
            textColor=COLOR_TEXT_PRIMARY,
            alignment=TA_CENTER,
        ),
        "th": ParagraphStyle(
            "AveitBalTh",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            leading=10,
            textColor=colors.white,
        ),
        "th_right": ParagraphStyle(
            "AveitBalThRight",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            leading=10,
            textColor=colors.white,
            alignment=TA_RIGHT,
        ),
        "th_center": ParagraphStyle(
            "AveitBalThCenter",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            leading=10,
            textColor=colors.white,
            alignment=TA_CENTER,
        ),
        "footer": ParagraphStyle(
            "AveitBalFooter",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=10.5,
            textColor=COLOR_TEXT_SECONDARY,
        ),
    }

    periodo = balance["periodo"]
    filtros = balance["filtros"]
    kpis = balance["kpis"]
    ts = timezone.localtime(timezone.now()).strftime("%Y-%m-%d %H:%M:%S %Z")
    sha_hash = str(balance.get("sha256_hash") or "")

    story: list[Any] = []

    # 1. Encabezado institucional con escudo/logo AVEIT
    logo_cell: Any = _build_aveit_shield(42.0)
    if TD_LOGO_PATH.exists():
        try:
            logo_cell = Image(str(TD_LOGO_PATH), width=15 * mm, height=15 * mm)
        except Exception:
            logo_cell = _build_aveit_shield(42.0)

    header_text = [
        Paragraph("A.V.E.I.T. (UTN FRC) · TRIBUNAL DE DISCIPLINA", styles["overline"]),
        Paragraph("BALANCE CUATRIMESTRAL DE AUDITORÍA INTERNA", styles["title"]),
        Paragraph(
            "Informe Oficial del Libro Mayor — Art. 137 del Estatuto",
            styles["subtitle"],
        ),
    ]
    header_tbl = Table([[logo_cell, header_text]], colWidths=[19 * mm, 155 * mm])
    header_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(header_tbl)
    story.append(Spacer(1, 2.5 * mm))
    story.append(HRFlowable(width="100%", thickness=1.5, color=COLOR_NAVY, spaceAfter=1))
    story.append(HRFlowable(width="100%", thickness=0.75, color=COLOR_ACCENT, spaceAfter=3 * mm))

    # Caja de metadatos del período y emisión con borde acento
    meta_box = Table(
        [
            [
                Paragraph(
                    f"<b>Período:</b> {escape(str(periodo['label']))} "
                    f"({escape(str(periodo['fecha_inicio']))} al "
                    f"{escape(str(periodo['fecha_fin']))})<br/>"
                    f"<b>Subcomisión:</b> {escape(str(filtros['subcomision_nombre']))}",
                    styles["meta"],
                ),
                Paragraph(
                    f"<b>Emitido:</b> {escape(ts)}<br/>"
                    f"<b>Integridad SHA-256:</b> {escape(sha_hash[:16])}…",
                    styles["meta_right"],
                ),
            ]
        ],
        colWidths=[106 * mm, 68 * mm],
    )
    meta_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), COLOR_SURFACE),
                ("BOX", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                ("LINEBEFORE", (0, 0), (0, -1), 3, COLOR_ACCENT),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(meta_box)
    story.append(Spacer(1, 4 * mm))

    # 2. Tarjetas ejecutivas de KPIs (4 columnas)
    story.append(_section_banner("1. INDICADORES GLOBALES DEL PERÍODO", styles["sec"]))
    story.append(Spacer(1, 2.5 * mm))
    story.append(_build_kpi_cards(kpis, styles))
    story.append(Spacer(1, 4.5 * mm))

    # 3. Desglose por Subcomisión
    story.append(
        _section_banner(
            "2. DESGLOSE POR SUBCOMISIÓN (SUBTOTALES JUNIOR 1°-2° / SENIOR 3°-6°)",
            styles["sec"],
        )
    )
    story.append(Spacer(1, 2 * mm))
    sub_rows: list[list[Any]] = [
        [
            Paragraph("Subcomisión", styles["th"]),
            Paragraph("Socios", styles["th_center"]),
            Paragraph("Junior (1-2)", styles["th_right"]),
            Paragraph("Senior (3-6)", styles["th_right"]),
            Paragraph("Pts. (+)", styles["th_right"]),
            Paragraph("Pts. (-)", styles["th_right"]),
            Paragraph("Saldo Per.", styles["th_right"]),
            Paragraph("Saldo Acum.", styles["th_right"]),
        ]
    ]
    for s in balance["desglose_subcomisiones"]:
        sub_rows.append(
            [
                Paragraph(escape(str(s["subcomision_nombre"])), styles["cell"]),
                Paragraph(str(s["total_socios"]), styles["cell_center"]),
                Paragraph(
                    f"{s['junior']['total_socios']} ({_fmt_pts(s['junior']['saldo_acumulado'])})",
                    styles["cell_right"],
                ),
                Paragraph(
                    f"{s['senior']['total_socios']} ({_fmt_pts(s['senior']['saldo_acumulado'])})",
                    styles["cell_right"],
                ),
                _pts_paragraph(s["puntos_positivos"], styles["cell_right"], signed=True),
                _pts_paragraph(s["puntos_negativos"], styles["cell_right"]),
                _pts_paragraph(
                    s["saldo_periodo"], styles["cell_right"], bold=True, signed=True
                ),
                _pts_paragraph(
                    s["saldo_acumulado"], styles["cell_right"], bold=True, signed=True
                ),
            ]
        )
    sub_empty = len(sub_rows) == 1
    if sub_empty:
        sub_rows.append([Paragraph("Sin datos registrados", styles["cell"])] + [""] * 7)

    sub_tbl = Table(
        sub_rows,
        colWidths=[40 * mm, 13 * mm, 25 * mm, 25 * mm, 17 * mm, 17 * mm, 18 * mm, 19 * mm],
        repeatRows=1,
    )
    sub_tbl.setStyle(_editorial_table_style(pad_v=4.5, is_empty=sub_empty))
    story.append(sub_tbl)
    story.append(Spacer(1, 4.5 * mm))

    # 4. Desglose por Grupo Social
    story.append(_section_banner("3. DESGLOSE POR GRUPO SOCIAL", styles["sec"]))
    story.append(Spacer(1, 2 * mm))
    grp_rows: list[list[Any]] = [
        [
            Paragraph("Grupo Social", styles["th"]),
            Paragraph("Total Socios", styles["th_center"]),
            Paragraph("Puntos Positivos", styles["th_right"]),
            Paragraph("Puntos Negativos", styles["th_right"]),
            Paragraph("Saldo Período", styles["th_right"]),
            Paragraph("Saldo Acumulado", styles["th_right"]),
        ]
    ]
    for g in balance["desglose_grupos"]:
        grp_rows.append(
            [
                Paragraph(escape(str(g["grupo"])), styles["cell"]),
                Paragraph(str(g["total_socios"]), styles["cell_center"]),
                _pts_paragraph(g["puntos_positivos"], styles["cell_right"], signed=True),
                _pts_paragraph(g["puntos_negativos"], styles["cell_right"]),
                _pts_paragraph(
                    g["saldo_periodo"], styles["cell_right"], bold=True, signed=True
                ),
                _pts_paragraph(
                    g["saldo_acumulado"], styles["cell_right"], bold=True, signed=True
                ),
            ]
        )
    grp_empty = len(grp_rows) == 1
    if grp_empty:
        grp_rows.append([Paragraph("Sin datos registrados", styles["cell"])] + [""] * 5)

    grp_tbl = Table(
        grp_rows,
        colWidths=[36 * mm, 24 * mm, 28 * mm, 28 * mm, 29 * mm, 29 * mm],
        repeatRows=1,
    )
    grp_tbl.setStyle(_editorial_table_style(pad_v=4.5, is_empty=grp_empty))
    story.append(grp_tbl)
    story.append(Spacer(1, 4.5 * mm))

    # 5. Nómina Nominal de Socios
    story.append(_section_banner("4. NÓMINA NOMINAL DE SOCIOS", styles["sec"]))
    story.append(Spacer(1, 2 * mm))
    nom_rows: list[list[Any]] = [
        [
            Paragraph("N° Socio", styles["th_center"]),
            Paragraph("Apellido y Nombre", styles["th"]),
            Paragraph("Grupo", styles["th_center"]),
            Paragraph("Categoría", styles["th_center"]),
            Paragraph("Subcomisión", styles["th"]),
            Paragraph("Pts. (+)", styles["th_right"]),
            Paragraph("Pts. (-)", styles["th_right"]),
            Paragraph("Saldo Per.", styles["th_right"]),
            Paragraph("Acum.", styles["th_right"]),
        ]
    ]
    for item in balance["nomina_socios"]:
        nom_rows.append(
            [
                Paragraph(
                    escape(str(item["numero_socio"] or item["socio_id"])),
                    styles["cell_center"],
                ),
                Paragraph(
                    escape(f"{item['apellido']}, {item['nombre']}"),
                    styles["cell"],
                ),
                Paragraph(escape(str(item["grupo"])), styles["cell_center"]),
                Paragraph(escape(str(item["categoria_display"])), styles["cell_center"]),
                Paragraph(escape(str(item["subcomision"])), styles["cell"]),
                _pts_paragraph(item["puntos_positivos"], styles["cell_right"], signed=True),
                _pts_paragraph(item["puntos_negativos"], styles["cell_right"]),
                _pts_paragraph(
                    item["saldo_periodo"], styles["cell_right"], bold=True, signed=True
                ),
                _pts_paragraph(
                    item["saldo_acumulado"], styles["cell_right"], bold=True, signed=True
                ),
            ]
        )
    nom_empty = len(nom_rows) == 1
    if nom_empty:
        nom_rows.append([Paragraph("Sin socios en la nómina", styles["cell"])] + [""] * 8)

    nom_tbl = Table(
        nom_rows,
        colWidths=[15 * mm, 39 * mm, 13 * mm, 16 * mm, 33 * mm, 14 * mm, 14 * mm, 15 * mm, 15 * mm],
        repeatRows=1,
    )
    nom_tbl.setStyle(_editorial_table_style(pad_v=4.0, is_empty=nom_empty))
    story.append(nom_tbl)
    story.append(Spacer(1, 5 * mm))

    # 6. Bloque de integridad criptográfica al cierre del informe
    integrity_box = Table(
        [
            [
                Paragraph(
                    f"<b>Constancia de Integridad (Art. 137):</b> Emitido el {escape(ts)}<br/>"
                    f"<b>SHA-256 Integridad:</b> {escape(sha_hash)}",
                    styles["footer"],
                )
            ]
        ],
        colWidths=[CONTENT_WIDTH],
    )
    integrity_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), COLOR_SURFACE),
                ("BOX", (0, 0), (-1, -1), 0.5, COLOR_BORDER),
                ("LINEBEFORE", (0, 0), (0, -1), 2.5, COLOR_NAVY),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(integrity_box)

    doc.build(story, canvasmaker=NumberedCanvas)
    return buffer.getvalue()
