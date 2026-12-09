"""Tests unitarios TDD para el parser e importador del lector biométrico (SCRUM-86, C8)."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timedelta
from types import SimpleNamespace

import openpyxl
import pytest
from django.utils import timezone

from expedientes.domain.biometric_import import (
    MAX_BIOMETRIC_FILE_BYTES,
    BiometricImportError,
    evaluate_biometric_import,
    parse_biometric_file,
    suggest_column_mapping,
)
from expedientes.models import EstadoAsistenciaEventoEnum


def _make_evento(
    *,
    tolerancia_leve: int = 15,
    tolerancia_grave: int = 30,
    fecha_programada: datetime | None = None,
    fecha_fin: datetime | None = None,
):
    tz = timezone.get_current_timezone()
    inicio = fecha_programada or timezone.make_aware(datetime(2026, 11, 18, 19, 0, 0), tz)
    fin = fecha_fin or (inicio + timedelta(hours=2))
    return SimpleNamespace(
        fecha_programada=inicio,
        fecha_fin=fin,
        tolerancia_tardanza_minutos=tolerancia_leve,
        tolerancia_grave_minutos=tolerancia_grave,
    )


def _make_convocados():
    return {
        101: SimpleNamespace(id=1, numero_socio=101, first_name="Ana", last_name="Perez"),
        102: SimpleNamespace(id=2, numero_socio=102, first_name="Bruno", last_name="Lopez"),
        103: SimpleNamespace(id=3, numero_socio=103, first_name="Carla", last_name="Gomez"),
    }


def _build_xlsx_bytes(rows: list[list[object]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


class TestBiometricImportDomain:
    """Pruebas unitarias de parseo seguro CSV/XLSX/JSON, mapeo y validaciones RF-55 a RF-60."""

    def test_csv_con_bom_comillas_y_deteccion_automatica_columnas(self):
        """Parsea CSV UTF-8 con BOM y comillas, clasificando estados con tolerancias y RF-64."""
        evento = _make_evento(tolerancia_leve=15, tolerancia_grave=30)
        csv_text = (
            '\ufeff"Numero de Socio";"Hora Entrada";"Hora Salida";"Equipo"\n'
            '101;"2026-11-18 19:05:00";"2026-11-18 21:00:00";"REL-SEDE"\n'
            '102;"2026-11-18 19:22:00";"2026-11-18 20:55:00";"REL-SEDE"\n'
            '103;"2026-11-18 19:40:00";"2026-11-18 20:10:00";"REL-SEDE"\n'
        )
        res = evaluate_biometric_import(
            filename="reloj.csv",
            raw_bytes=csv_text.encode("utf-8"),
            evento=evento,
            convocados_by_numero=_make_convocados(),
        )
        assert res["unidad"] == "Línea"
        assert res["mapa_sugerido"]["numero"] == "Numero de Socio"
        assert res["mapa_sugerido"]["entrada"] == "Hora Entrada"
        assert res["mapa_sugerido"]["salida"] == "Hora Salida"
        assert res["mapa_sugerido"]["equipo"] == "Equipo"
        assert res["filas_validas"] == 3
        assert res["filas_con_error"] == 0

        by_num = {r["numero_socio"]: r for r in res["resultados"]}
        assert by_num[101]["estado_calculado"] == EstadoAsistenciaEventoEnum.PRESENTE
        assert by_num[102]["estado_calculado"] == EstadoAsistenciaEventoEnum.TARDE_LEVE
        # Llegó 40m tarde (>30 -> TARDE_GRAVE) y salió 50m antes (>30 -> RETIRO_GRAVE):
        # RF-64 prevalece TARDE_GRAVE
        assert by_num[103]["estado_calculado"] == EstadoAsistenciaEventoEnum.TARDE_GRAVE

    def test_xlsx_primera_hoja_y_json_con_mapeo_manual(self):
        """Parsea XLSX (primera hoja en read_only) y JSON con mapeo explícito."""
        evento = _make_evento()
        xlsx_bytes = _build_xlsx_bytes(
            [
                ["Nro Socio", "Ingreso", "Egreso", "Terminal"],
                [101, "18/11/2026 19:10", "18/11/2026 21:00", "BIO-01"],
                [102, "18/11/2026 19:00", "18/11/2026 20:20", "BIO-01"],
            ]
        )
        res_xlsx = evaluate_biometric_import(
            filename="fichadas.xlsx",
            raw_bytes=xlsx_bytes,
            evento=evento,
            convocados_by_numero=_make_convocados(),
        )
        assert res_xlsx["unidad"] == "Fila"
        assert res_xlsx["filas_validas"] == 2
        assert res_xlsx["resultados"][0]["ubicacion"] == "Fila 2"
        assert res_xlsx["resultados"][0]["estado_calculado"] == EstadoAsistenciaEventoEnum.PRESENTE
        assert (
            res_xlsx["resultados"][1]["estado_calculado"]
            == EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_GRAVE
        )

        json_payload = json.dumps(
            [
                {"col_a": 101, "col_b": "2026-11-18T19:05:00", "col_c": "REL-9"},
            ]
        ).encode("utf-8")
        res_json = evaluate_biometric_import(
            filename="fichadas.json",
            raw_bytes=json_payload,
            evento=evento,
            convocados_by_numero=_make_convocados(),
            mapa_columnas={"numero": "col_a", "entrada": "col_b", "equipo": "col_c"},
            require_complete_mapping=True,
        )
        assert res_json["unidad"] == "Registro"
        assert res_json["filas_validas"] == 1
        assert res_json["resultados"][0]["ubicacion"] == "Registro #1"
        assert res_json["resultados"][0]["dispositivo"] == "REL-9"

    def test_validacion_fila_por_fila_rf58(self):
        """Marca socio inexistente/no convocado, formato, otro día, salida<=entrada y repetido."""
        evento = _make_evento()
        csv_text = (
            "numero,entrada,salida\n"
            "999,2026-11-18 19:00,2026-11-18 21:00\n"
            "101,fecha-mala,2026-11-18 21:00\n"
            "102,2026-11-19 19:00,2026-11-19 21:00\n"
            "103,2026-11-18 20:00,2026-11-18 19:30\n"
            "101,2026-11-18 19:02,2026-11-18 21:00\n"
            "101,2026-11-18 19:04,2026-11-18 21:00\n"
        )
        res = evaluate_biometric_import(
            filename="errores.csv",
            raw_bytes=csv_text.encode("utf-8"),
            evento=evento,
            convocados_by_numero=_make_convocados(),
        )
        assert res["filas_validas"] == 1
        assert res["filas_con_error"] == 5
        errores = [r["error"] for r in res["resultados"] if r["error"]]
        assert any("no existe o no fue convocado" in e for e in errores)
        assert any("formato inválido" in e for e in errores)
        assert any("otro día" in e for e in errores)
        assert any("posterior a la hora de llegada" in e for e in errores)
        assert any("Marcación repetida" in e for e in errores)

    def test_limites_seguridad_y_anti_zip_bomb_i7(self):
        """Rechaza >2 MB, >5000 filas, formato desconocido, archivo corrupto y zip-bomb >10 MB."""
        with pytest.raises(BiometricImportError, match="2 MB"):
            parse_biometric_file(
                filename="grande.csv",
                raw_bytes=b"a" * (MAX_BIOMETRIC_FILE_BYTES + 1),
            )

        with pytest.raises(BiometricImportError, match="no compatible"):
            parse_biometric_file(filename="lectura.pdf", raw_bytes=b"%PDF-1.4")

        many_rows = "numero,entrada\n" + "\n".join("101,2026-11-18 19:00" for _ in range(5001))
        with pytest.raises(BiometricImportError, match="5000"):
            parse_biometric_file(filename="largo.csv", raw_bytes=many_rows.encode("utf-8"))

        # XLSX zip bomb simulada (>10 MB descomprimido en ZIP de pocos KB)
        bomb_buf = io.BytesIO()
        with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("xl/worksheets/sheet1.xml", b"0" * (10 * 1024 * 1024 + 512))
        assert len(bomb_buf.getvalue()) < MAX_BIOMETRIC_FILE_BYTES
        with pytest.raises(BiometricImportError, match="10 MB"):
            parse_biometric_file(filename="bomb.xlsx", raw_bytes=bomb_buf.getvalue())

    def test_suggest_column_mapping_sin_columnas_conocidas(self):
        """Si no reconoce columnas obligatorias, deja None sin inventar correspondencias."""
        suggested = suggest_column_mapping(["campo_x", "campo_y"])
        assert suggested["numero"] is None
        assert suggested["entrada"] is None

    def test_csv_error_campo_excedido_y_dispositivo_mayor_a_100_caracteres(self):
        """Convierte csv.Error en BiometricImportError y valida dispositivo <= 100 chars."""
        campo_gigante = "x" * 140000
        bad_csv = f"numero,entrada,dispositivo\n101,19:00,{campo_gigante}\n".encode()
        with pytest.raises(BiometricImportError, match="CSV"):
            parse_biometric_file(filename="campo_largo.csv", raw_bytes=bad_csv)

        evento = _make_evento()
        dev_110 = "R" * 110
        res = evaluate_biometric_import(
            filename="dev_largo.csv",
            raw_bytes=f"numero,entrada,dispositivo\n101,2026-11-18 19:05,{dev_110}\n".encode(),
            evento=evento,
            convocados_by_numero=_make_convocados(),
        )
        assert res["filas_validas"] == 0
        assert res["filas_con_error"] == 1
        assert "100" in (res["resultados"][0]["error"] or "")

    def test_json_anidado_en_exceso_es_error_de_importacion_y_no_500(self):
        """H3 (RF-60, m-01): un JSON muy anidado no debe escapar como RecursionError."""
        anidado = ("[" * 100_000 + "]" * 100_000).encode()
        with pytest.raises(BiometricImportError, match="JSON es inválido"):
            parse_biometric_file(filename="anidado.json", raw_bytes=anidado)

    def test_salida_nocturna_dia_siguiente_permitida_pero_no_dos_dias_despues(self):
        """Permite salida en event_date + 1 para eventos nocturnos si dt_out > dt_in y <= 24h."""
        tz = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime(2026, 11, 18, 22, 0, 0), tz)
        fin = timezone.make_aware(datetime(2026, 11, 19, 2, 0, 0), tz)
        evento = _make_evento(fecha_programada=inicio, fecha_fin=fin)
        # 22:00 ART del 18/11 -> salida 02:00 ART del 19/11 (válida), salida 20/11 (inválida)
        csv_bytes = (
            "numero,entrada,salida\n"
            "101,2026-11-18 22:02,2026-11-19 02:00\n"
            "102,2026-11-18 22:05,2026-11-20 02:00\n"
        ).encode()
        res = evaluate_biometric_import(
            filename="nocturno.csv",
            raw_bytes=csv_bytes,
            evento=evento,
            convocados_by_numero=_make_convocados(),
        )
        assert res["filas_validas"] == 1
        assert res["filas_con_error"] == 1
        assert res["resultados"][0]["error"] is None
        assert res["resultados"][0]["estado_calculado"] == "PRESENTE"
        assert "otro día" in (res["resultados"][1]["error"] or "")
