"""Dominio puro para parseo, mapeo y validación de archivos del lector biométrico (SCRUM-86)."""

from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from django.utils import timezone

from expedientes.domain.attendance_strategy import calculate_biometric_state

MAX_BIOMETRIC_FILE_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_BIOMETRIC_ROWS = 5000
MAX_XLSX_UNCOMPRESSED_BYTES = 10 * 1024 * 1024  # 10 MB anti zip-bomb
MAX_DISPOSITIVO_LENGTH = 100

SUPPORTED_EXTENSIONS = (".csv", ".txt", ".xlsx", ".json")

_AUTO_MAP_SYNONYMS: dict[str, tuple[str, ...]] = {
    "numero": (
        "numero_socio",
        "nro_socio",
        "nrosocio",
        "numero",
        "nro",
        "socio",
        "id_socio",
        "legajo",
        "codigo",
    ),
    "entrada": (
        "hora_entrada",
        "entrada",
        "hora_registro",
        "llegada",
        "ingreso",
        "hora_llegada",
        "checkin",
        "fichada",
        "fecha_hora",
        "timestamp",
    ),
    "salida": (
        "hora_salida",
        "salida",
        "egreso",
        "checkout",
    ),
    "equipo": (
        "dispositivo_id",
        "dispositivo",
        "equipo",
        "lector",
        "terminal",
        "device",
    ),
}


class BiometricImportError(ValueError):
    """Error de formato, seguridad o estructura de archivo del lector biométrico."""


@dataclass(frozen=True)
class ParsedRawTable:
    """Tabla cruda extraída del archivo con la ubicación real de cada fila."""

    unidad: str
    columnas: list[str]
    filas: list[tuple[str, dict[str, Any]]]


def _normalize_header(name: str) -> str:
    text = unicodedata.normalize("NFKD", str(name or "").strip().lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text


def suggest_column_mapping(columnas: list[str]) -> dict[str, str | None]:
    """Sugiere correspondencia automática entre columnas del archivo y campos del sistema."""
    normalized_to_original: dict[str, str] = {}
    for col in columnas:
        norm = _normalize_header(col)
        if norm and norm not in normalized_to_original:
            normalized_to_original[norm] = col

    mapping: dict[str, str | None] = {
        "numero": None,
        "entrada": None,
        "salida": None,
        "equipo": None,
    }
    used_cols: set[str] = set()

    for target_key, candidates in _AUTO_MAP_SYNONYMS.items():
        # 1. Coincidencia exacta por sinónimo
        for candidate in candidates:
            if candidate in normalized_to_original:
                col_orig = normalized_to_original[candidate]
                if col_orig not in used_cols:
                    mapping[target_key] = col_orig
                    used_cols.add(col_orig)
                    break
        if mapping[target_key] is not None:
            continue
        # 2. Coincidencia por contenido en el nombre normalizado
        for norm, col_orig in normalized_to_original.items():
            if col_orig in used_cols:
                continue
            if any(cand in norm for cand in candidates):
                mapping[target_key] = col_orig
                used_cols.add(col_orig)
                break

    return mapping


def _decode_text_bytes(raw_bytes: bytes) -> str:
    if not raw_bytes:
        raise BiometricImportError("El archivo está vacío.")
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise BiometricImportError("No se pudo decodificar el archivo como texto UTF-8 o Latin-1.")


def _detect_csv_delimiter(sample_text: str) -> str:
    first_lines = [line for line in sample_text.splitlines() if line.strip()][:5]
    sample = "\n".join(first_lines)
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        return dialect.delimiter
    except csv.Error:
        counts = {sep: sample.count(sep) for sep in (";", ",", "\t", "|")}
        best = max(counts, key=lambda k: counts[k])
        return best if counts[best] > 0 else ","


def _parse_csv(raw_bytes: bytes) -> ParsedRawTable:
    text = _decode_text_bytes(raw_bytes)
    delimiter = _detect_csv_delimiter(text)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)

    columnas: list[str] | None = None
    filas: list[tuple[str, dict[str, Any]]] = []
    try:
        for line_no, row in enumerate(reader, start=1):
            if not any(str(cell).strip() for cell in row):
                continue
            if columnas is None:
                columnas = [str(cell).strip() for cell in row]
                if not any(columnas):
                    raise BiometricImportError("El encabezado del CSV está vacío.")
                continue
            if len(filas) >= MAX_BIOMETRIC_ROWS:
                raise BiometricImportError(
                    f"El archivo supera el máximo permitido de {MAX_BIOMETRIC_ROWS} filas."
                )
            row_dict = {
                col: (row[idx].strip() if idx < len(row) else "")
                for idx, col in enumerate(columnas)
                if col
            }
            filas.append((f"Línea {line_no}", row_dict))
    except csv.Error as exc:
        raise BiometricImportError(
            "El archivo CSV tiene un formato inválido o campos que exceden el límite permitido."
        ) from exc

    if not columnas:
        raise BiometricImportError("El archivo CSV no contiene encabezados ni datos.")
    return ParsedRawTable(unidad="Línea", columnas=columnas, filas=filas)


def _check_xlsx_zip_safety(raw_bytes: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            total_uncompressed = sum(info.file_size for info in zf.infolist())
    except zipfile.BadZipFile as exc:
        raise BiometricImportError("El archivo .xlsx está dañado o no es un Excel válido.") from exc

    if total_uncompressed > MAX_XLSX_UNCOMPRESSED_BYTES:
        raise BiometricImportError(
            "El archivo .xlsx excede el tamaño descomprimido seguro permitido (10 MB)."
        )


def _parse_xlsx(raw_bytes: bytes) -> ParsedRawTable:
    import openpyxl

    _check_xlsx_zip_safety(raw_bytes)
    try:
        wb = openpyxl.load_workbook(
            io.BytesIO(raw_bytes),
            read_only=True,
            data_only=True,
        )
    except Exception as exc:  # noqa: BLE001
        raise BiometricImportError("No se pudo abrir el libro Excel (.xlsx).") from exc

    try:
        if not wb.worksheets:
            raise BiometricImportError("El archivo .xlsx no contiene hojas de cálculo.")
        ws = wb.worksheets[0]
        columnas: list[str] | None = None
        filas: list[tuple[str, dict[str, Any]]] = []
        for row_idx, values in enumerate(ws.iter_rows(values_only=True), start=1):
            if not any(v is not None and str(v).strip() != "" for v in values):
                continue
            if columnas is None:
                columnas = [str(v).strip() if v is not None else "" for v in values]
                if not any(columnas):
                    raise BiometricImportError("La primera fila del Excel no contiene encabezados.")
                continue
            if len(filas) >= MAX_BIOMETRIC_ROWS:
                raise BiometricImportError(
                    f"El archivo supera el máximo permitido de {MAX_BIOMETRIC_ROWS} filas."
                )
            row_dict = {
                col: (values[idx] if idx < len(values) else None)
                for idx, col in enumerate(columnas)
                if col
            }
            filas.append((f"Fila {row_idx}", row_dict))

        if not columnas:
            raise BiometricImportError("La hoja Excel no contiene encabezados ni registros.")
        return ParsedRawTable(unidad="Fila", columnas=[c for c in columnas if c], filas=filas)
    except BiometricImportError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise BiometricImportError(
            "No se pudieron leer las filas del archivo Excel (.xlsx)."
        ) from exc
    finally:
        wb.close()


def _parse_json(raw_bytes: bytes) -> ParsedRawTable:
    text = _decode_text_bytes(raw_bytes)
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, RecursionError, ValueError) as exc:
        # RecursionError: anidamiento excesivo; ValueError: números o textos fuera de rango.
        raise BiometricImportError("El archivo JSON es inválido o está mal formado.") from exc

    if isinstance(data, dict):
        for key in ("registros", "marcaciones", "records", "data", "asistencias"):
            if key in data and isinstance(data[key], list):
                data = data[key]
                break

    if not isinstance(data, list):
        raise BiometricImportError(
            "El JSON debe contener una lista de registros (o la clave 'registros'/'marcaciones')."
        )
    if len(data) > MAX_BIOMETRIC_ROWS:
        raise BiometricImportError(
            f"El archivo supera el máximo permitido de {MAX_BIOMETRIC_ROWS} registros."
        )

    columnas_ordenadas: list[str] = []
    vistas: set[str] = set()
    filas: list[tuple[str, dict[str, Any]]] = []

    for idx, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            raise BiometricImportError(
                f"El registro #{idx} del JSON debe ser un objeto clave-valor."
            )
        row_clean: dict[str, Any] = {}
        for k, v in item.items():
            key_str = str(k).strip()
            if not key_str:
                continue
            row_clean[key_str] = v
            if key_str not in vistas:
                vistas.add(key_str)
                columnas_ordenadas.append(key_str)
        filas.append((f"Registro #{idx}", row_clean))

    if not columnas_ordenadas and not filas:
        raise BiometricImportError("El archivo JSON no contiene registros.")

    return ParsedRawTable(unidad="Registro", columnas=columnas_ordenadas, filas=filas)


def parse_biometric_file(*, filename: str, raw_bytes: bytes) -> ParsedRawTable:
    """Valida tamaño, extensión y extrae la tabla cruda del archivo del lector."""
    if len(raw_bytes) > MAX_BIOMETRIC_FILE_BYTES:
        raise BiometricImportError("El archivo supera el tamaño máximo permitido de 2 MB.")
    if not raw_bytes:
        raise BiometricImportError("El archivo está vacío.")

    lower_name = (filename or "").strip().lower()
    if lower_name.endswith(".xlsx"):
        return _parse_xlsx(raw_bytes)
    if lower_name.endswith(".json"):
        return _parse_json(raw_bytes)
    if lower_name.endswith((".csv", ".txt")):
        return _parse_csv(raw_bytes)

    raise BiometricImportError(
        "Formato de archivo no compatible. Subí un archivo .csv, .txt, .xlsx o .json."
    )


def _parse_datetime_cell(value: Any, *, base_date: date, tz: Any) -> datetime | None:
    """Interpreta fechas/horas provenientes de CSV, JSON o celdas Excel en zona local."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if timezone.is_aware(value) else timezone.make_aware(value, tz)
    if isinstance(value, time):
        combined = datetime.combine(base_date, value)
        return timezone.make_aware(combined, tz)
    if isinstance(value, date):
        raise ValueError("Falta la hora en la fecha.")

    raw = str(value).strip()
    if not raw:
        return None

    # Solo hora (HH:MM o HH:MM:SS) -> combinar con el día del evento
    for time_fmt in ("%H:%M:%S", "%H:%M"):
        try:
            t_val = datetime.strptime(raw, time_fmt).time()
            return timezone.make_aware(datetime.combine(base_date, t_val), tz)
        except ValueError:
            pass

    # ISO con o sin Z
    iso_candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if timezone.is_aware(dt):
            return dt.astimezone(tz)
        return timezone.make_aware(dt, tz)
    except ValueError:
        pass

    # Formatos latinoamericanos y comunes de reloj biométrico
    for fmt in (
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
    ):
        try:
            dt = datetime.strptime(raw, fmt)
            return timezone.make_aware(dt, tz)
        except ValueError:
            pass

    raise ValueError(f"Formato de fecha/hora inválido: '{raw}'.")


def validate_explicit_mapping(
    *,
    columnas: list[str],
    mapa_columnas: dict[str, Any] | None,
    require_mandatory: bool = False,
) -> dict[str, str | None]:
    """Valida el mapa manual/explícito contra las columnas existentes del archivo."""
    if not mapa_columnas:
        suggested = suggest_column_mapping(columnas)
        if require_mandatory and (not suggested["numero"] or not suggested["entrada"]):
            raise BiometricImportError(
                "Indicá al menos qué columnas corresponden al número de socio y a la entrada."
            )
        return suggested

    resolved: dict[str, str | None] = {
        "numero": mapa_columnas.get("numero") or None,
        "entrada": mapa_columnas.get("entrada") or None,
        "salida": mapa_columnas.get("salida") or None,
        "equipo": mapa_columnas.get("equipo") or None,
    }
    if not resolved["numero"] or not resolved["entrada"]:
        raise BiometricImportError(
            "El mapa de columnas debe incluir obligatoriamente 'numero' y 'entrada'."
        )

    col_set = set(columnas)
    for key, col_name in resolved.items():
        if col_name is not None and col_name not in col_set:
            raise BiometricImportError(
                f"La columna '{col_name}' indicada para '{key}' no existe en el archivo."
            )
    return resolved


def evaluate_biometric_import(
    *,
    filename: str,
    raw_bytes: bytes,
    evento: Any,
    convocados_by_numero: dict[int, Any],
    mapa_columnas: dict[str, Any] | None = None,
    require_complete_mapping: bool = False,
) -> dict[str, Any]:
    """Ejecuta el parseo, mapeo, validación RF-58 y clasificación automática RF-59 sin persistir."""
    table = parse_biometric_file(filename=filename, raw_bytes=raw_bytes)
    mapa_sugerido = suggest_column_mapping(table.columnas)
    mapa_aplicado = validate_explicit_mapping(
        columnas=table.columnas,
        mapa_columnas=mapa_columnas,
        require_mandatory=require_complete_mapping,
    )

    if not mapa_aplicado["numero"] or not mapa_aplicado["entrada"]:
        return {
            "nombre_archivo": filename,
            "columnas": table.columnas,
            "unidad": table.unidad,
            "mapa_sugerido": mapa_sugerido,
            "mapa_aplicado": {},
            "requiere_mapeo_manual": True,
            "total_filas": len(table.filas),
            "filas_validas": 0,
            "filas_con_error": 0,
            "resultados": [],
        }

    tz = timezone.get_current_timezone()
    inicio_local = (
        timezone.localtime(evento.fecha_programada, tz)
        if timezone.is_aware(evento.fecha_programada)
        else timezone.make_aware(evento.fecha_programada, tz)
    )
    event_date = inicio_local.date()

    resultados: list[dict[str, Any]] = []
    seen_socios: set[int] = set()
    filas_validas = 0
    filas_con_error = 0

    col_num = mapa_aplicado["numero"]
    col_in = mapa_aplicado["entrada"]
    col_out = mapa_aplicado.get("salida")
    col_eq = mapa_aplicado.get("equipo")

    for ubicacion, row in table.filas:
        raw_num = row.get(col_num)
        raw_in = row.get(col_in)
        raw_out = row.get(col_out) if col_out else None
        raw_eq = str(row.get(col_eq) or "").strip() if col_eq else ""

        numero_socio: int | None = None
        if raw_num is not None and str(raw_num).strip() != "":
            try:
                num_float = float(str(raw_num).strip())
                if num_float.is_integer() and int(num_float) > 0:
                    numero_socio = int(num_float)
            except ValueError:
                numero_socio = None

        if numero_socio is None:
            filas_con_error += 1
            resultados.append(
                {
                    "ubicacion": ubicacion,
                    "numero_socio": raw_num,
                    "socio_id": None,
                    "socio_nombre": None,
                    "llegada": None,
                    "salida": None,
                    "dispositivo": raw_eq or None,
                    "estado_calculado": None,
                    "minutos_tardanza": 0,
                    "minutos_retiro": 0,
                    "error": "Número de socio inválido o vacío.",
                }
            )
            continue

        socio = convocados_by_numero.get(numero_socio)
        if socio is None:
            filas_con_error += 1
            resultados.append(
                {
                    "ubicacion": ubicacion,
                    "numero_socio": numero_socio,
                    "socio_id": None,
                    "socio_nombre": None,
                    "llegada": None,
                    "salida": None,
                    "dispositivo": raw_eq or None,
                    "estado_calculado": None,
                    "minutos_tardanza": 0,
                    "minutos_retiro": 0,
                    "error": f"El socio N° {numero_socio} no existe o no fue convocado al evento.",
                }
            )
            continue

        socio_nombre = f"{socio.first_name} {socio.last_name}".strip()

        # Checked once the socio is known, so a convocado whose row has an
        # invalid device still counts as present in the file.
        if len(raw_eq) > MAX_DISPOSITIVO_LENGTH:
            filas_con_error += 1
            resultados.append(
                {
                    "ubicacion": ubicacion,
                    "numero_socio": numero_socio,
                    "socio_id": socio.id,
                    "socio_nombre": socio_nombre,
                    "llegada": None,
                    "salida": None,
                    "dispositivo": raw_eq[:MAX_DISPOSITIVO_LENGTH] or None,
                    "estado_calculado": None,
                    "minutos_tardanza": 0,
                    "minutos_retiro": 0,
                    "error": (
                        "El identificador del dispositivo supera el máximo permitido de "
                        f"{MAX_DISPOSITIVO_LENGTH} caracteres."
                    ),
                }
            )
            continue

        if socio.id in seen_socios:
            filas_con_error += 1
            resultados.append(
                {
                    "ubicacion": ubicacion,
                    "numero_socio": numero_socio,
                    "socio_id": socio.id,
                    "socio_nombre": socio_nombre,
                    "llegada": None,
                    "salida": None,
                    "dispositivo": raw_eq or None,
                    "estado_calculado": None,
                    "minutos_tardanza": 0,
                    "minutos_retiro": 0,
                    "error": f"Marcación repetida para el socio N° {numero_socio} en el archivo.",
                }
            )
            continue

        try:
            dt_in = _parse_datetime_cell(raw_in, base_date=event_date, tz=tz)
        except ValueError:
            dt_in = None

        if dt_in is None:
            filas_con_error += 1
            resultados.append(
                {
                    "ubicacion": ubicacion,
                    "numero_socio": numero_socio,
                    "socio_id": socio.id,
                    "socio_nombre": socio_nombre,
                    "llegada": None,
                    "salida": None,
                    "dispositivo": raw_eq or None,
                    "estado_calculado": None,
                    "minutos_tardanza": 0,
                    "minutos_retiro": 0,
                    "error": "Hora o fecha de entrada faltante o con formato inválido.",
                }
            )
            continue

        if timezone.localtime(dt_in, tz).date() != event_date:
            filas_con_error += 1
            resultados.append(
                {
                    "ubicacion": ubicacion,
                    "numero_socio": numero_socio,
                    "socio_id": socio.id,
                    "socio_nombre": socio_nombre,
                    "llegada": dt_in.isoformat(),
                    "salida": None,
                    "dispositivo": raw_eq or None,
                    "estado_calculado": None,
                    "minutos_tardanza": 0,
                    "minutos_retiro": 0,
                    "error": "La marcación corresponde a otro día distinto al del evento.",
                }
            )
            continue

        dt_out: datetime | None = None
        if col_out and raw_out is not None and str(raw_out).strip() != "":
            try:
                dt_out = _parse_datetime_cell(raw_out, base_date=event_date, tz=tz)
            except ValueError:
                filas_con_error += 1
                resultados.append(
                    {
                        "ubicacion": ubicacion,
                        "numero_socio": numero_socio,
                        "socio_id": socio.id,
                        "socio_nombre": socio_nombre,
                        "llegada": dt_in.isoformat(),
                        "salida": None,
                        "dispositivo": raw_eq or None,
                        "estado_calculado": None,
                        "minutos_tardanza": 0,
                        "minutos_retiro": 0,
                        "error": "La hora de salida tiene formato inválido.",
                    }
                )
                continue

            if dt_out is not None:
                out_date = timezone.localtime(dt_out, tz).date()
                es_mismo_dia = out_date == event_date
                es_nocturno_valido = (
                    out_date == event_date + timedelta(days=1)
                    and dt_out > dt_in
                    and (dt_out - dt_in) <= timedelta(hours=24)
                )
                if not (es_mismo_dia or es_nocturno_valido):
                    filas_con_error += 1
                    resultados.append(
                        {
                            "ubicacion": ubicacion,
                            "numero_socio": numero_socio,
                            "socio_id": socio.id,
                            "socio_nombre": socio_nombre,
                            "llegada": dt_in.isoformat(),
                            "salida": dt_out.isoformat(),
                            "dispositivo": raw_eq or None,
                            "estado_calculado": None,
                            "minutos_tardanza": 0,
                            "minutos_retiro": 0,
                            "error": (
                                "La hora de salida corresponde a otro día distinto al del evento."
                            ),
                        }
                    )
                    continue

            if dt_out is not None and dt_out <= dt_in:
                filas_con_error += 1
                resultados.append(
                    {
                        "ubicacion": ubicacion,
                        "numero_socio": numero_socio,
                        "socio_id": socio.id,
                        "socio_nombre": socio_nombre,
                        "llegada": dt_in.isoformat(),
                        "salida": dt_out.isoformat(),
                        "dispositivo": raw_eq or None,
                        "estado_calculado": None,
                        "minutos_tardanza": 0,
                        "minutos_retiro": 0,
                        "error": "La hora de salida debe ser posterior a la hora de llegada.",
                    }
                )
                continue

        estado_calc, min_tardanza, min_retiro = calculate_biometric_state(
            inicio_evento=evento.fecha_programada,
            fin_evento=evento.fecha_fin,
            hora_registro=dt_in,
            hora_salida=dt_out,
            tolerancia_leve=evento.tolerancia_tardanza_minutos,
            tolerancia_grave=evento.tolerancia_grave_minutos,
        )
        seen_socios.add(socio.id)
        filas_validas += 1
        resultados.append(
            {
                "ubicacion": ubicacion,
                "numero_socio": numero_socio,
                "socio_id": socio.id,
                "socio_nombre": socio_nombre,
                "llegada": dt_in.isoformat(),
                "salida": dt_out.isoformat() if dt_out else None,
                "dispositivo": raw_eq or None,
                "estado_calculado": estado_calc,
                "minutos_tardanza": min_tardanza,
                "minutos_retiro": min_retiro,
                "error": None,
            }
        )

    return {
        "nombre_archivo": filename,
        "columnas": table.columnas,
        "unidad": table.unidad,
        "mapa_sugerido": mapa_sugerido,
        "mapa_aplicado": mapa_aplicado,
        "requiere_mapeo_manual": False,
        "total_filas": len(table.filas),
        "filas_validas": filas_validas,
        "filas_con_error": filas_con_error,
        "resultados": resultados,
    }
