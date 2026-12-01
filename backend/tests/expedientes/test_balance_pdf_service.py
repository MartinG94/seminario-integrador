from io import BytesIO

from pypdf import PdfReader

from expedientes.services.balance_pdf import build_balance_cuatrimestral_pdf


def _report(rows=None):
    return {
        "filtros_aplicados": {
            "anio": 2026,
            "cuatrimestre": "1",
            "fecha_desde": "2026-03-01",
            "fecha_hasta": "2026-06-30",
        },
        "kpis_resumen": {
            "puntos_y_riesgo": {
                "puntos_positivos": "12.50",
                "puntos_negativos": "-4.00",
                "saldo_neto": "8.50",
                "socios_alerta_preventiva": 1,
                "socios_riesgo_estatutario": 0,
            }
        },
        "balance_subcomisiones_y_categorias": rows
        or [
            {
                "subcomision_nombre": "Recursos Humanos",
                "total_socios": 12,
                "puntos_positivos": "12.50",
                "puntos_negativos": "-4.00",
                "saldo_neto": "8.50",
                "socios_alerta_preventiva": 1,
                "socios_riesgo_estatutario": 0,
                "desglose_categorias": {
                    "pasivo": {"total_socios": 7, "saldo_neto": "5.00"},
                    "activo": {"total_socios": 5, "saldo_neto": "3.50"},
                },
            }
        ],
        "adjuntos_privados": ["MARCADOR_PRIVADO_NO_DEBE_INCLUIRSE"],
    }


def _extract_text(pdf_bytes):
    reader = PdfReader(BytesIO(pdf_bytes))
    return reader, "\n".join(page.extract_text() or "" for page in reader.pages)


def test_balance_pdf_contains_period_totals_and_aggregate_breakdown():
    pdf_bytes = build_balance_cuatrimestral_pdf(_report())

    reader, text = _extract_text(pdf_bytes)

    assert len(reader.pages) == 1
    assert "Balance Cuatrimestral" in text
    assert "2026" in text
    assert "01/03/2026" in text
    assert "30/06/2026" in text
    assert "Puntos positivos" in text
    assert "12,50" in text
    assert "-4,00" in text
    assert "Recursos Humanos" in text
    assert "Pasivo" in text
    assert "Activo" in text
    assert "MARCADOR_PRIVADO_NO_DEBE_INCLUIRSE" not in text


def test_balance_pdf_displays_zero_metrics_as_zero_not_as_missing():
    report = _report()
    metrics = report["kpis_resumen"]["puntos_y_riesgo"]
    metrics["socios_alerta_preventiva"] = 0
    metrics["socios_riesgo_estatutario"] = 0

    _, text = _extract_text(build_balance_cuatrimestral_pdf(report))
    summary = text.split("Resumen de puntos y seguimiento", 1)[1].split(
        "Desglose por subcomisión y categoría social", 1
    )[0]

    assert summary.split()[-5:] == ["12,50", "-4,00", "8,50", "0", "0"]


def test_balance_pdf_repeats_table_headers_and_preserves_rows_across_pages():
    rows = [
        {
            "subcomision_nombre": f"Subcomisión {index:02d}",
            "total_socios": 10,
            "puntos_positivos": "1.25",
            "puntos_negativos": "-0.50",
            "saldo_neto": "0.75",
            "socios_alerta_preventiva": 0,
            "socios_riesgo_estatutario": 0,
            "desglose_categorias": {
                "pasivo": {"total_socios": 6, "saldo_neto": "0.50"},
                "activo": {"total_socios": 4, "saldo_neto": "0.25"},
            },
        }
        for index in range(1, 61)
    ]

    reader, text = _extract_text(build_balance_cuatrimestral_pdf(_report(rows)))

    assert len(reader.pages) >= 2
    assert "Subcomisión 01" in text
    assert "Subcomisión 30" in text
    assert "Subcomisión 60" in text
    assert sum((page.extract_text() or "").count("Subcomisión") for page in reader.pages) >= 60
