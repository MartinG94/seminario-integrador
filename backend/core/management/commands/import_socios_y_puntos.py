"""Comando de importación e ingestión integral del padrón institucional y expedientes.

Carga y sincroniza:
1. Padrón institucional completo (5.508 socios) desde socios.csv hacia `socio_lista`
   y tablas satélite (`socio_estudio`, `socio_email`, `socio_telefono`, `socio_medio`).
2. Los 48 expedientes históricos reales del socio 11779 desde ExpedientesEjemplo11779.csv,
   aplicando la exención de sanciones por justificación aprobada y la consolidación 3:1.
3. Expedientes institucionales contextualizados para los restantes 218 socios con saldo
   en Publicaciones Tribunal - Puntos.csv, cerrando matemáticamente su puntaje 1:1.
4. Sincronización del libro mayor (`tribunal_puntajeaplicado`), caché
   (`tribunal_puntajegeneral`) y libro de llamados/felicitaciones (`atencionFelicitacion`)
   con regla 3:1 inmutable.
5. Garantía de reconciliación al 100% en el ranking (`diff == 0.00` y `reconciled == True`).
"""

import csv
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import connection, transaction

from core.domain.email_shield import ensure_prefixed_end_user_email
from expedientes.models import (
    AtencionFelicitacion,
    CambioEstadoExpediente,
    EstadoExpedienteEnum,
    Expediente,
    UrgenciaExpedienteEnum,
)
from padron.domain import group_number_for_social_year
from socios.models import Role
from socios.models import Socio as DjangoSocio
from socios.models import Subcomision as DjangoSubcomision

UserModel = get_user_model()
DEMO_PASSWORD = "Aveit-Demo-2026!"

# Subcomisiones estatutarias y su código legacy
SUBCOMISIONES_CATALOG = [
    (1, "Cómputos"),
    (2, "Recursos Humanos"),
    (3, "Relaciones Institucionales"),
    (4, "Prensa"),
    (5, "Mantenimiento"),
    (6, "Gestión Social y Ambiental"),
    (7, "Eventos"),
    (8, "Rifas"),
    (9, "Comisión Directiva"),
    (10, "Tribunal de Disciplina"),
    (11, "Ex Viajeros"),
    (99, "Sin Subcomisión"),
]

# Especialidades universitarias canónicas UTN FRC
ESPECIALIDADES_CATALOG = [
    (1, "Ingeniería en Sistemas de Información", "Carrera de grado UTN FRC"),
    (2, "Ingeniería Electrónica", "Carrera de grado UTN FRC"),
    (3, "Ingeniería Mecánica", "Carrera de grado UTN FRC"),
    (4, "Ingeniería Industrial", "Carrera de grado UTN FRC"),
    (7, "Ingeniería Civil", "Carrera de grado UTN FRC"),
    (8, "Ingeniería Química", "Carrera de grado UTN FRC"),
    (9, "Ingeniería Eléctrica", "Carrera de grado UTN FRC"),
    (10, "Ingeniería Metalúrgica", "Carrera de grado UTN FRC"),
]

# Estados de membresía canónicos
ESTADOS_SOCIO_CATALOG = [
    (1, "Habilitado", "Socio con derechos plenos"),
    (2, "En receso", "Socio en receso académico"),
    (3, "Impasivo", "Mora transitoria / Inactivo Jr"),
    (4, "Inactivo", "Inactivo Sr en trámite de baja"),
    (5, "Baja", "Baja definitiva"),
]

# Títulos concisos e institucionales para los 48 expedientes históricos de Diego Sánchez (11779)
TITULOS_EXPEDIENTES_11779 = {
    "308/2026": "Inasistencia a Limpieza de Sede (Periodo 31/08 - 04/10)",
    "288/2026": "Inasistencia a Limpieza de Sede (Periodo 03/08 - 30/08)",
    "142/2026": "Inasistencia a Limpieza de Sede (Periodo 06/04 - 31/05)",
    "91/2026": "Inasistencia Justificada a Turno de Campaña de Socios",
    "55/2026": "Inasistencia Justificada a Reunión de Grupo 58",
    "17/2025": "Inasistencia Justificada a Asamblea Extraordinaria",
    "448/2024": "Inasistencia Justificada a Reunión de Grupo 58",
    "279/2026": "Reconocimiento por Gestión y Logística en Bienal BIMM 2026",
    "269/2026": "Reconocimiento por Sponsors y Vinculación Institucional Comisión Rifaria",
    "176/2026": "Sanción Disciplinaria por Desacuerdo en Primeras Olimpiadas AVEIT",
    "174/2026": "Reconocimiento por Turnos de Cobertura en Torneo de Cartas Magic",
    "173/2026": "Reconocimiento por Exposición y Representación Institucional en Bienal BIMM 2026",
    "172/2026": "Reconocimiento por Logística Integral y Armado de Stand en Bienal BIMM 2026",
    "126/2026": "Felicitación por Taller de Reparación de Juguetes GSA con Terra",
    "77/2026": "Felicitación por Stand Institucional JOSEII y Gestión de Rifas",
    "398/2025": "Reconocimiento por Voluntariado en Reforestación Pampa de Achala",
    "353/2025": "Felicitación por Montaje y Preparación Previa TEDx AVEIT",
    "335/2025": "Reconocimiento por Tutoría en Proyecto de Robótica Fundación Vaso",
    "332/2025": "Reconocimiento por Montaje y Decoración en Fiesta de Halloween 2025",
    "327/2025": "Reconocimiento por Colaboración y Buffet en Evento Adoptá en AVEIT 2025",
    "317/2025": "Sanción por Difusión No Autorizada de Grabaciones Internas de Seguridad",
    "287/2025": "Reconocimiento por Liderazgo de Bloque Sistemas en Maratón AVEIT 7ma Edición",
    "259/2025": "Reconocimiento por Tarea de Cola de Maratón en 7ma Edición",
    "255/2025": "Reconocimiento por Colaboración en Presupuestos y Compras Campaña de Socios",
    "232/2025": "Felicitación por Organización de Capacitación en Robótica Santex",
    "220/2025": "Reconocimiento por Limpieza y Recuperación Integral Post-Jornada",
    "211/2025": "Reconocimiento por Colaboración en Festejo del Día del Niño GSA",
    "142/2025": "Reconocimiento por Desempeño Sobresaliente como Secretario General",
    "471/2024": "Reconocimiento por Gestión Presupuestaria y Difusión en Fiesta Retro Grupo 58",
    "460/2024": "Reconocimiento por Voluntariado y Acreditaciones en TEDx AVEIT",
    "457/2024": "Reconocimiento por Montaje y Atención en Evento Adoptá en AVEIT 2024",
    "451/2024": "Reconocimiento por Participación en Proyecto Padrinos",
    "446/2024": "Reconocimiento por Voluntariado en Reforestación Altas Cumbres",
    "444/2024": "Reconocimiento por Coordinación de Bebidas y Limpieza en Fiesta de Halloween 2024",
    "439/2024": "Reconocimiento por Jornada de Germinación en Invernadero Institucional",
    "414/2024": "Reconocimiento por Desempeño y Proactividad como Prosecretario de CD",
    "411/2024": "Llamado de Atención por Manejo Inadecuado de Sistemas y Asignación de Limpiezas",
    "363/2024": "Sanción por Incumplimiento de Pautas de Difusión en Canales Oficiales",
    "340/2024": "Reconocimiento por Turnos Voluntarios en Entrega de Boletas Gran Rifa",
    "338/2024": "Reconocimiento por Contacto y Seguimiento a Preinscriptos de Campaña",
    "337/2024": "Reconocimiento por Contacto y Gestión de Asignación de Boletas Socios Junior",
    "289/2024": "Reconocimiento por Decoración y Desarmado en Fiesta de Cierre Falsa Boda",
    "262/2024": "Reconocimiento por Limpieza de Múltiples Zonas en Sede Social",
    "216/2024": "Reconocimiento por Jornada Voluntaria de Acondicionamiento Previo a Campaña",
    "200/2024": "Reconocimiento por Asistencia y Compromiso en Reuniones de Bloque",
    "196/2024": "Reconocimiento por Reparación y Soporte Técnico del Televisor en Aula 231",
    "260/2023": "Reconocimiento por Liderazgo de Hackathon y Producción en Evento Institucional",
    "187/2023": "Reconocimiento por Apoyo Operativo y Coordinación en Evento Institucional",
}


class Command(BaseCommand):
    help = "Importa socios.csv, Puntos.csv y ExpedientesEjemplo11779.csv."

    def add_arguments(self, parser):
        parser.add_argument(
            "--socios-csv",
            type=str,
            default=None,
            help="Ruta al archivo socios.csv",
        )
        parser.add_argument(
            "--puntos-csv",
            type=str,
            default=None,
            help="Ruta al archivo Publicaciones Tribunal - Puntos.csv",
        )
        parser.add_argument(
            "--ejemplo-11779-csv",
            type=str,
            default=None,
            help="Ruta al archivo ExpedientesEjemplo11779.csv",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Ejecuta en modo simulación sin comitear cambios.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        self.stdout.write(
            self.style.NOTICE("=== Ingestión del Padrón y Expedientes del Tribunal ===")
        )

        base_dir = Path(settings.BASE_DIR)
        data_dir = base_dir / "data"

        # Resolver rutas de archivos
        socios_path = (
            Path(options["socios_csv"]) if options["socios_csv"] else data_dir / "socios.csv"
        )
        puntos_path = (
            Path(options["puntos_csv"])
            if options["puntos_csv"]
            else data_dir / "publicaciones_tribunal_puntos.csv"
        )
        ejemplo_path = (
            Path(options["ejemplo_11779_csv"])
            if options["ejemplo_11779_csv"]
            else data_dir / "expedientes_ejemplo_11779.csv"
        )

        if not socios_path.exists():
            alt = Path(r"G:\My Drive\Estudios\Seminario\socios.csv")
            if alt.exists():
                socios_path = alt

        if not puntos_path.exists():
            alt = Path(r"G:\My Drive\Estudios\Seminario\Publicaciones Tribunal - Puntos.csv")
            if alt.exists():
                puntos_path = alt

        if not ejemplo_path.exists():
            alt = Path(r"G:\My Drive\Estudios\Seminario\ExpedientesEjemplo11779.csv")
            if alt.exists():
                ejemplo_path = alt

        s_status = "OK" if socios_path.exists() else "NO EXISTE"
        p_status = "OK" if puntos_path.exists() else "NO EXISTE"
        e_status = "OK" if ejemplo_path.exists() else "NO EXISTE"

        self.stdout.write(f"1. Padrón: {socios_path.name} ({s_status})")
        self.stdout.write(f"2. Puntos: {puntos_path.name} ({p_status})")
        self.stdout.write(f"3. Expedientes 11779: {ejemplo_path.name} ({e_status})")

        if not socios_path.exists() or not puntos_path.exists():
            self.stderr.write(self.style.ERROR("Error: Faltan archivos CSV requeridos."))
            return

        dry_run = options.get("dry_run", False)

        with transaction.atomic():
            # 1. Asegurar catálogos base
            self._ensure_catalogs()

            # 2. Cargar socios.csv (5.508 socios)
            socios_dict = self._import_socios_csv(socios_path)

            # 3. Importar expedientes reales del socio 11779
            if ejemplo_path.exists():
                self._import_expedientes_11779(ejemplo_path, socios_dict)

            # 4. Generar expedientes sintéticos para los restantes 218 socios
            self._import_puntos_tribunal_and_generate_expedientes(puntos_path, socios_dict)

            # 5. Sincronizar saldos de los socios sin expedientes en 0.00
            self._sync_zero_balance_socios()

            # 6. Verificación de reconciliación
            self._verify_reconciliation()

            if dry_run:
                self.stdout.write(self.style.WARNING("Modo --dry-run activo: Revertiendo."))
                transaction.set_rollback(True)
            else:
                self.stdout.write(self.style.SUCCESS("✓ Ingestión completada exitosamente."))

    def _build_upsert_sql(
        self,
        table: str,
        columns: list[str],
        conflict_cols: list[str],
        update_cols: list[str],
    ) -> str:
        """Construye un INSERT ... UPSERT portable entre MySQL, PostgreSQL y SQLite."""
        q = connection.ops.quote_name
        quoted_table = q(table)
        quoted_cols = ", ".join(q(c) for c in columns)
        placeholders = ", ".join(["%s"] * len(columns))
        if connection.vendor == "mysql":
            update_sql = ", ".join(f"{q(c)} = VALUES({q(c)})" for c in update_cols)
            return (
                f"INSERT INTO {quoted_table} ({quoted_cols}) VALUES ({placeholders}) "
                f"ON DUPLICATE KEY UPDATE {update_sql}"
            )
        conflict_sql = ", ".join(q(c) for c in conflict_cols)
        update_sql = ", ".join(f"{q(c)} = EXCLUDED.{q(c)}" for c in update_cols)
        return (
            f"INSERT INTO {quoted_table} ({quoted_cols}) VALUES ({placeholders}) "
            f"ON CONFLICT ({conflict_sql}) DO UPDATE SET {update_sql}"
        )

    def _upsert(
        self,
        cursor: Any,
        table: str,
        columns: list[str],
        values: list[Any],
        conflict_cols: list[str],
        update_cols: list[str],
    ) -> None:
        """Ejecuta un INSERT ... UPSERT portable entre MySQL, PostgreSQL y SQLite."""
        sql = self._build_upsert_sql(table, columns, conflict_cols, update_cols)
        cursor.execute(sql, values)

    def _upsert_many(
        self,
        cursor: Any,
        table: str,
        columns: list[str],
        rows: list[list[Any]],
        conflict_cols: list[str],
        update_cols: list[str],
        batch_size: int = 500,
    ) -> None:
        """Ejecuta upserts por lotes usando executemany (pipelined en psycopg3)."""
        if not rows:
            return
        sql = self._build_upsert_sql(table, columns, conflict_cols, update_cols)
        for i in range(0, len(rows), batch_size):
            cursor.executemany(sql, rows[i : i + batch_size])

    def _ensure_catalogs(self) -> None:
        """Asegura que los catálogos legacy tengan los registros canónicos."""
        self.stdout.write(self.style.NOTICE("\n--- 1. Verificando catálogos base ---"))
        # Tablas satélite de soporte si no existieran (ej. base de pruebas efímera)
        # Se crean primero para no disparar commits implícitos en MySQL tras los inserts
        q = connection.ops.quote_name
        int_type = "int(11)" if connection.vendor == "mysql" else "integer"
        with connection.cursor() as cursor:
            tables = set(connection.introspection.table_names())
            if "socio_telefono" not in tables:
                cursor.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS {q("socio_telefono")} (
                      {q("compositeKey")} {int_type} NOT NULL,
                      {q("nroSocio")} {int_type} NOT NULL,
                      {q("idTelefono")} {int_type} NOT NULL,
                      {q("telefono")} varchar(45) NOT NULL,
                      {q("codTipoTelefono")} {int_type} NOT NULL,
                      PRIMARY KEY ({q("compositeKey")})
                    )
                    """
                )
            if "socio_medio" not in tables:
                cursor.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS {q("socio_medio")} (
                      {q("compositeKey")} {int_type} NOT NULL,
                      {q("nroSocio")} {int_type} NOT NULL,
                      {q("codMedio")} {int_type} NOT NULL,
                      {q("descripcion")} varchar(45) NOT NULL,
                      PRIMARY KEY ({q("compositeKey")})
                    )
                    """
                )

        with connection.cursor() as cursor:
            # Subcomisiones legacy
            for cod, nombre in SUBCOMISIONES_CATALOG:
                self._upsert(
                    cursor,
                    "socio_tiposubcomision",
                    ["codSubcomision", "nombre"],
                    [cod, nombre],
                    ["codSubcomision"],
                    ["nombre"],
                )

            # Especialidades legacy
            for cod, nombre, desc in ESPECIALIDADES_CATALOG:
                self._upsert(
                    cursor,
                    "socio_especialidad",
                    ["codEspecialidad", "nombre", "descripcion"],
                    [cod, nombre, desc],
                    ["codEspecialidad"],
                    ["nombre"],
                )

            # Estados de socio legacy
            for cod, nombre, desc in ESTADOS_SOCIO_CATALOG:
                self._upsert(
                    cursor,
                    "socio_estado",
                    ["codEstadoSocio", "nombre", "descripcion"],
                    [cod, nombre, desc],
                    ["codEstadoSocio"],
                    ["nombre", "descripcion"],
                )

        # Subcomisiones Django
        for _, nombre in SUBCOMISIONES_CATALOG:
            if nombre != "Sin Subcomisión":
                DjangoSubcomision.objects.get_or_create(name=nombre)

        self.stdout.write("✓ Catálogos verificados.")

    def _map_subcomision(self, subcom_str: str) -> tuple[int, str]:
        """Mapea el string del CSV al código y nombre de subcomisión."""
        s = subcom_str.strip().lower()
        if "cómputos" in s or "computos" in s:
            return 1, "Cómputos"
        if "recursos humanos" in s or "rrhh" in s:
            return 2, "Recursos Humanos"
        if "relaciones institucionales" in s or "rrii" in s:
            return 3, "Relaciones Institucionales"
        if "prensa" in s:
            return 4, "Prensa"
        if "mantenimiento" in s:
            return 5, "Mantenimiento"
        if "gestión social" in s or "ambiental" in s or "gsa" in s:
            return 6, "Gestión Social y Ambiental"
        if "eventos" in s or "organización" in s:
            return 7, "Eventos"
        if "rifas" in s:
            return 8, "Rifas"
        if "comisión directiva" in s or "directiva" in s or "cd" == s:
            return 9, "Comisión Directiva"
        if "tribunal" in s or "disciplina" in s or "td" == s:
            return 10, "Tribunal de Disciplina"
        if "ex viajeros" in s or "exviajeros" in s:
            return 11, "Ex Viajeros"
        return 99, "Sin Subcomisión"

    def _map_especialidad(self, esp_str: str) -> tuple[int, int]:
        """Retorna (codEspecialidadPrimaria, codEspecialidadSecundaria)."""
        s = esp_str.strip().lower()
        primary = 1
        secondary = 0
        if "sistemas" in s:
            primary = 1
            if "industrial" in s:
                secondary = 4
            elif "civil" in s:
                secondary = 7
        elif "electrónica" in s or "electronica" in s:
            primary = 2
        elif "mecánica" in s or "mecanica" in s:
            primary = 3
            if "industrial" in s:
                secondary = 4
        elif "industrial" in s:
            primary = 4
            if "mecánica" in s or "mecanica" in s:
                secondary = 3
        elif "civil" in s:
            primary = 7
        elif "química" in s or "quimica" in s:
            primary = 8
        elif "eléctrica" in s or "electrica" in s:
            primary = 9
        elif "metalúrgica" in s or "metalurgica" in s:
            primary = 10
        return primary, secondary

    def _estimate_ano_social(self, nro_socio: int, ingresante: bool, cod_sub: int) -> int:
        """Estima el año social (1 a 6) para ubicar al socio en su ciclo formativo."""
        if cod_sub == 11:
            return 0  # Ex Viajero (fuera de escala)
        if ingresante:
            return 1
        # Caso testigo Diego Sánchez (#11779): año 6 en 2026
        if nro_socio == 11779:
            return 6
        if nro_socio >= 12600:
            return 1
        if nro_socio >= 12300:
            return 2
        if nro_socio >= 12000:
            return 3
        if nro_socio >= 11800:
            return 4
        if nro_socio >= 11400:
            return 5
        if nro_socio >= 10500:
            return 6
        return 0  # Histórico

    def _import_socios_csv(self, file_path: Path) -> dict[int, dict[str, Any]]:
        """Lee socios.csv e inserta/actualiza en socio_lista y tablas satélite."""
        self.stdout.write(self.style.NOTICE("\n--- 2. Ingestando padrón general (socios.csv) ---"))

        socios_dict = {}
        socio_lista_rows: list[list[Any]] = []
        socio_estudio_rows: list[list[Any]] = []
        socio_email_rows: list[list[Any]] = []
        socio_telefono_rows: list[list[Any]] = []
        socio_medio_rows: list[list[Any]] = []
        socio_historial_rows: list[list[Any]] = []

        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            reader = csv.reader(f)
            # Saltear las 3 líneas de encabezado descriptivo
            next(reader, None)
            next(reader, None)
            next(reader, None)

            count = 0
            for r in reader:
                if not r or not any(r):
                    continue
                try:
                    nro_socio = int(r[1].strip())
                except ValueError:
                    continue

                ingresante = r[2].strip().lower() == "si"
                apellido = r[3].strip()[:45]
                nombre = r[4].strip()[:45]
                dni_str = r[5].strip()
                dni = int(dni_str) if dni_str.isdigit() else 0
                subcom_raw = r[6].strip()
                email = r[7].strip()
                telefono = r[8].strip()
                instagram = r[9].strip()
                especialidad_raw = r[10].strip()
                legajo_raw = r[11].strip()

                cod_sub, subcom_nombre = self._map_subcomision(subcom_raw)
                ano_social = self._estimate_ano_social(nro_socio, ingresante, cod_sub)
                entry_year = 2026 - ano_social + 1 if 1 <= ano_social <= 6 else 2018
                fecha_ingreso = date(entry_year, 3, 1)
                fecha_nac = date(entry_year - 18, 1, 1)
                id_tipo_socio = 10 if cod_sub == 10 else 12

                socio_lista_rows.append(
                    [
                        nro_socio,
                        apellido,
                        nombre,
                        fecha_ingreso,
                        1,
                        dni,
                        fecha_nac,
                        3,
                        cod_sub,
                        1,
                        None,
                        ano_social,
                        bool(ingresante),
                        id_tipo_socio,
                        None,
                        False,
                    ]
                )

                # socio_estudio (Legajo y Especialidad)
                esp_prim, esp_sec = self._map_especialidad(especialidad_raw)
                if legajo_raw:
                    leg_items = [
                        item.strip() for item in legajo_raw.split(",") if item.strip().isdigit()
                    ]
                    if not leg_items and legajo_raw.isdigit():
                        leg_items = [legajo_raw]

                    for idx, leg_item in enumerate(leg_items, start=1):
                        leg_num = int(leg_item)
                        comp_key = (nro_socio * 100) + idx
                        cod_esp = esp_sec if idx > 1 and esp_sec else esp_prim
                        socio_estudio_rows.append(
                            [comp_key, nro_socio, leg_num, cod_esp, None, None, None]
                        )

                # socio_email
                if email:
                    legacy_email = ensure_prefixed_end_user_email(email, max_length=45)[:45]
                    if legacy_email:
                        socio_email_rows.append(
                            [nro_socio * 100, nro_socio, 0, legacy_email, True, True]
                        )

                # socio_telefono
                if telefono:
                    socio_telefono_rows.append([nro_socio * 100, nro_socio, 0, telefono[:45], 1])

                # socio_medio (Instagram)
                if instagram:
                    clean_insta = instagram.lstrip("@")[:45]
                    socio_medio_rows.append([nro_socio * 100, nro_socio, 1, clean_insta])

                # socio_estadoHistorial
                cod_estado = 1
                if cod_sub == 11 or ano_social == 0:
                    cod_estado = 2  # En receso / Exviajero
                grupo_id = (
                    group_number_for_social_year(ano_social) if 1 <= ano_social <= 6 else 57
                )
                socio_historial_rows.append(
                    [
                        (nro_socio * 10) + 1,
                        grupo_id,
                        nro_socio,
                        datetime(entry_year, 3, 1, 10, 0),
                        cod_estado,
                        1,
                    ]
                )

                primary_legajo = (
                    legajo_raw.split(",")[0].strip() if legajo_raw else str(nro_socio)
                )
                socios_dict[nro_socio] = {
                    "apellido": apellido,
                    "nombre": nombre,
                    "dni": dni,
                    "subcom_id": cod_sub,
                    "subcom_nombre": subcom_nombre,
                    "ano_social": ano_social,
                    "ingresante": ingresante,
                    "legajo": primary_legajo,
                    "email": ensure_prefixed_end_user_email(
                        email or f"{nro_socio}@aveit.test", max_length=150
                    ),
                }
                count += 1

        with connection.cursor() as cursor:
            self._upsert_many(
                cursor,
                "socio_lista",
                [
                    "nroSocio",
                    "apellido",
                    "nombre",
                    "fechaIngreso",
                    "codTipoDoc",
                    "nroDoc",
                    "fechaNac",
                    "codSexo",
                    "codSubcomision",
                    "codEstadoCivil",
                    "fechaBaja",
                    "anoSocial",
                    "ingresante",
                    "idTipoSocio",
                    "user_id",
                    "forzarCambioClave",
                ],
                socio_lista_rows,
                ["nroSocio"],
                ["apellido", "nombre", "codSubcomision", "anoSocial", "ingresante"],
            )
            self._upsert_many(
                cursor,
                "socio_estudio",
                [
                    "compositeKey",
                    "nroSocio",
                    "nroLegajo",
                    "codEspecialidad",
                    "curso",
                    "aula",
                    "codTurno",
                ],
                socio_estudio_rows,
                ["compositeKey"],
                ["nroLegajo", "codEspecialidad"],
            )
            self._upsert_many(
                cursor,
                "socio_email",
                ["compositeKey", "nroSocio", "idEmail", "email", "comprobado", "habilitado"],
                socio_email_rows,
                ["compositeKey"],
                ["email", "habilitado"],
            )
            self._upsert_many(
                cursor,
                "socio_telefono",
                ["compositeKey", "nroSocio", "idTelefono", "telefono", "codTipoTelefono"],
                socio_telefono_rows,
                ["compositeKey"],
                ["telefono"],
            )
            self._upsert_many(
                cursor,
                "socio_medio",
                ["compositeKey", "nroSocio", "codMedio", "descripcion"],
                socio_medio_rows,
                ["compositeKey"],
                ["descripcion"],
            )
            self._upsert_many(
                cursor,
                "socio_estadoHistorial",
                [
                    "idEstadoHistorial",
                    "idGrupo",
                    "nroSocio",
                    "fechaHora",
                    "codEstadoSocio",
                    "socio_motivoCambioEstado",
                ],
                socio_historial_rows,
                ["idEstadoHistorial"],
                ["codEstadoSocio"],
            )

        self.stdout.write(f"✓ {count} socios registrados en el padrón general.")
        return socios_dict

    def _ensure_django_socio(self, nro_socio: int, socio_data: dict[str, Any]) -> DjangoSocio:
        """Asegura la existencia de la cuenta de usuario y el modelo Django Socio."""
        legajo = socio_data["legajo"]
        subcom_name = socio_data["subcom_nombre"]
        sub = DjangoSubcomision.objects.filter(name=subcom_name).first()
        if not sub and subcom_name != "Sin Subcomisión":
            sub, _ = DjangoSubcomision.objects.get_or_create(name=subcom_name)

        normalized_email = ensure_prefixed_end_user_email(socio_data["email"], max_length=150)
        user, _ = UserModel.objects.get_or_create(
            username=str(nro_socio),
            defaults={
                "email": normalized_email,
                "first_name": socio_data["nombre"],
                "last_name": socio_data["apellido"],
            },
        )
        user_update_fields: list[str] = []
        if user.email != normalized_email:
            user.email = normalized_email
            user_update_fields.append("email")
        if not user.has_usable_password():
            user.set_password(DEMO_PASSWORD)
            user_update_fields.append("password")
        if user_update_fields:
            user.save(update_fields=user_update_fields)

        ano_social = max(1, min(6, socio_data["ano_social"] or 1))
        role = Role.TD if socio_data["subcom_id"] == 10 else Role.SOCIO

        socio = DjangoSocio.objects.filter(numero_socio=nro_socio).first()
        if socio is None:
            socio = DjangoSocio.objects.filter(user=user).first()
        if socio is None:
            existing_by_legajo = DjangoSocio.objects.filter(legajo=legajo).first()
            if existing_by_legajo is not None:
                return existing_by_legajo
        if socio is not None and socio.user_id not in (None, user.id):
            self.stderr.write("Conflicto de identidad institucional; registro omitido.")
            return socio
        if socio is not None and socio.numero_socio not in (None, nro_socio):
            self.stderr.write("Conflicto de numero_socio existente; registro omitido.")
            return socio
        if socio is None:
            socio = DjangoSocio.objects.create(
                user=user,
                legajo=legajo,
                numero_socio=nro_socio,
                first_name=socio_data["nombre"],
                last_name=socio_data["apellido"],
                email=normalized_email,
                subcomision=sub,
                social_year=ano_social,
                role=role,
                is_enabled=True,
            )
        else:
            socio.numero_socio = nro_socio
            socio.user = user
            socio.first_name = socio_data["nombre"]
            socio.last_name = socio_data["apellido"]
            socio.email = normalized_email
            socio.subcomision = sub
            socio.social_year = ano_social
            socio.role = role
            socio.is_enabled = True
            socio.save()
        return socio

    def _import_expedientes_11779(
        self, file_path: Path, socios_dict: dict[int, dict[str, Any]]
    ) -> None:
        """Importa los 48 expedientes históricos reales del socio 11779."""
        self.stdout.write(
            self.style.NOTICE(
                "\n--- 3. Importando expedientes históricos reales del socio 11779 ---"
            )
        )

        socio_data = socios_dict.get(
            11779,
            {
                "apellido": "Sanchez Turu Michel",
                "nombre": "Diego Gabriel",
                "dni": 42642288,
                "subcom_id": 6,
                "subcom_nombre": "Gestión Social y Ambiental",
                "ano_social": 6,
                "ingresante": False,
                "legajo": "87414",
                "email": ensure_prefixed_end_user_email("dgs1760@gmail.com", max_length=150),
            },
        )
        diego_socio = self._ensure_django_socio(11779, socio_data)

        actor_td = UserModel.objects.filter(socio__role=Role.TD).first()
        actor_username = actor_td.username if actor_td else "408917"

        count = 0
        puntos_aplicados_total = Decimal("0.00")
        felicitaciones_count = 0
        llamados_count = 0

        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            reader = csv.reader(f)
            next(reader, None)

            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM tribunal_puntajeaplicado WHERE socio_id = 11779")
                for r in reader:
                    if not r or not any(r):
                        continue
                    nro_exp_raw = r[0].strip()
                    razon = r[2].strip()
                    pts_str = r[3].strip()
                    estado_just = r[4].strip()

                    try:
                        pts = Decimal(pts_str)
                    except Exception:
                        pts = Decimal("0.00")

                    parts = nro_exp_raw.split("/")
                    num_int = int(parts[0]) if parts[0].isdigit() else 1
                    year_int = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 2026
                    num_canonico = f"EXP-{num_int:04d}/{year_int}"
                    titulo = TITULOS_EXPEDIENTES_11779.get(
                        nro_exp_raw, "Expediente Disciplinario / Mérito Institucional"
                    )

                    exp, _ = Expediente.objects.update_or_create(
                        numero=num_canonico,
                        defaults={
                            "socio": diego_socio,
                            "titulo": titulo,
                            "estado": EstadoExpedienteEnum.EMITIDO,
                            "puntos": pts,
                            "motivo": razon,
                            "urgencia": UrgenciaExpedienteEnum.NORMAL,
                            "descargo_presentado": (estado_just == "Justificación aprobada"),
                        },
                    )
                    exp.socios.add(diego_socio)

                    if not exp.cambios_estado.exists():
                        CambioEstadoExpediente.objects.create(
                            expediente=exp,
                            estado_anterior=EstadoExpedienteEnum.CREADO,
                            estado_nuevo=EstadoExpedienteEnum.EMITIDO,
                            actor=actor_username,
                            motivo=f"Emisión formal: {razon[:100]}",
                        )

                    self._upsert(
                        cursor,
                        "tribunal_expediente",
                        ["idExpediente", "nroExpediente", "estadoExpediente_id", "puntos_id"],
                        [exp.id, nro_exp_raw[:9], 6, 2],
                        ["idExpediente"],
                        ["nroExpediente", "estadoExpediente_id"],
                    )

                    # Asiento en libro mayor: solo si NO fue justificación aprobada
                    q = connection.ops.quote_name
                    if estado_just != "Justificación aprobada":
                        if pts == Decimal("0.33"):
                            felicitaciones_count += 1
                        elif pts == Decimal("-0.33"):
                            llamados_count += 1
                        else:
                            cursor.execute(
                                f"INSERT INTO {q('tribunal_puntajeaplicado')} "
                                f"({q('puntajeAplicado')}, {q('socio_id')}, {q('expediente_id')}) "
                                f"VALUES (%s, 11779, %s)",
                                [pts, exp.id],
                            )
                            puntos_aplicados_total += pts

                    count += 1

                # Consolidación regla 3:1 (4 felicitaciones -> +1.00 pt neto y 1 remanente)
                q = connection.ops.quote_name
                fel_consolidadas = Decimal(felicitaciones_count // 3)
                fel_remanentes = felicitaciones_count % 3

                if fel_consolidadas > 0:
                    cursor.execute(
                        f"INSERT INTO {q('tribunal_puntajeaplicado')} "
                        f"({q('puntajeAplicado')}, {q('socio_id')}, {q('expediente_id')}) "
                        f"VALUES (%s, 11779, NULL)",
                        [fel_consolidadas],
                    )
                    puntos_aplicados_total += fel_consolidadas

                llam_consolidados = Decimal(llamados_count // 3)
                llam_remanentes = llamados_count % 3

                if llam_consolidados > 0:
                    cursor.execute(
                        f"INSERT INTO {q('tribunal_puntajeaplicado')} "
                        f"({q('puntajeAplicado')}, {q('socio_id')}, {q('expediente_id')}) "
                        f"VALUES (%s, 11779, NULL)",
                        [-llam_consolidados],
                    )
                    puntos_aplicados_total -= llam_consolidados

                self._upsert(
                    cursor,
                    "tribunal_puntajegeneral",
                    ["socio_id", "puntos", "felicitaciones", "llamadosAtencion"],
                    [11779, puntos_aplicados_total, fel_remanentes, llam_remanentes],
                    ["socio_id"],
                    ["puntos", "felicitaciones", "llamadosAtencion"],
                )

                AtencionFelicitacion.objects.update_or_create(
                    socio=diego_socio,
                    defaults={
                        "felicitaciones": fel_remanentes,
                        "llamadosAtencion": llam_remanentes,
                    },
                )

        self.stdout.write(
            f"✓ 48 expedientes de Diego Sánchez importados ({puntos_aplicados_total} pts, "
            f"{fel_remanentes} felicitación, {llam_remanentes} llamados)."
        )

    def _import_puntos_tribunal_and_generate_expedientes(
        self, file_path: Path, socios_dict: dict[int, dict[str, Any]]
    ) -> None:
        """Carga saldos de Puntos.csv y genera expedientes sintéticos para los otros socios."""
        self.stdout.write(
            self.style.NOTICE(
                "\n--- 4. Generando expedientes para los restantes 218 socios con saldo ---"
            )
        )

        actor_td = UserModel.objects.filter(socio__role=Role.TD).first()
        actor_username = actor_td.username if actor_td else "408917"

        motivos_pos = {
            1: [
                "Reconocimiento por mantenimiento de servidores del Centro de Cómputos.",
                "Mérito por guardia técnica extraordinaria en periodo electoral.",
                "Colaboración destacada en el desarrollo del sistema SGD-AVEIT.",
            ],
            2: [
                "Coordinación destacada de las jornadas de inducción a ingresantes.",
                "Reconocimiento por depuración del padrón institucional.",
                "Mérito por ejecución del programa de acompañamiento a ingresantes.",
            ],
            3: [
                "Reconocimiento por convenios estratégicos con empresas del sector.",
                "Mérito por organización de visitas técnicas a industrias.",
                "Colaboración en la gestión de becas y pasantías institucionales.",
            ],
            4: [
                "Mención destacada por la campaña de comunicación institucional.",
                "Reconocimiento por cobertura audiovisual de la peña institucional.",
                "Mérito por rediseño de la identidad visual de la sede gremial.",
            ],
            5: [
                "Mérito por refacción, pintura y acondicionamiento en sede.",
                "Reconocimiento por mantenimiento de instalaciones eléctricas.",
                "Colaboración en armado de stand tecnológico en la muestra anual.",
            ],
            6: [
                "Reconocimiento por coordinación de campaña de reciclaje y forestación.",
                "Mérito por gestión de donaciones y jornada solidaria comunitaria.",
                "Colaboración en el proyecto de huerta sustentable y ambiente.",
            ],
            7: [
                "Reconocimiento por organización del Congreso Tecnológico Nacional.",
                "Mérito por gestión de acreditaciones y seguridad en eventos.",
                "Colaboración en la coordinación de la fiesta de bienvenida.",
            ],
            8: [
                "Reconocimiento por gestión de metas en la Gran Rifa Anual AVEIT.",
                "Mérito por control de cobranzas y apertura de puntos de venta.",
            ],
            9: [
                "Reconocimiento por gestión directiva y balance societario anual.",
                "Mérito por representación de AVEIT ante autoridades universitarias.",
            ],
            10: [
                "Reconocimiento por redacción de dictámenes y modernización procesal.",
                "Mérito por celeridad en la resolución de expedientes.",
            ],
        }

        motivos_neg = [
            "Inasistencia injustificada a guardia programada de subcomisión.",
            "Demora no justificada en la entrega de balances y comprobantes.",
            "Inasistencia injustificada a reunión plenaria obligatoria de subcomisión.",
            "Incumplimiento de tareas asignadas en limpieza y mantenimiento de sede.",
            "Inasistencia a jornada de guardia extraordinaria asignada por cronograma.",
        ]

        count_socios = 0
        total_expedientes = 0
        seq_by_year = {y: 500 for y in range(2020, 2027)}

        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM tribunal_puntajeaplicado WHERE socio_id != 11779")

        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            reader = csv.reader(f)
            next(reader, None)

            for r in reader:
                if not r or len(r) < 12 or not r[1].strip().isdigit():
                    continue

                nro_socio = int(r[1].strip())
                if nro_socio == 11779:
                    continue

                pts_str = r[9].strip().replace(",", ".")
                fel_str = r[10].strip()
                llam_str = r[11].strip()

                try:
                    total_pts = Decimal(pts_str)
                except Exception:
                    total_pts = Decimal("0.00")

                felicitaciones = fel_str.count("*")
                llamados = llam_str.count("°")

                socio_info = socios_dict.get(nro_socio)
                if not socio_info:
                    continue

                # Excluir exviajeros de expedientes
                if socio_info["subcom_id"] == 11 or socio_info["ano_social"] == 0:
                    continue

                django_socio = self._ensure_django_socio(nro_socio, socio_info)
                sub_id = socio_info["subcom_id"]
                ano_social = max(1, min(6, socio_info["ano_social"] or 1))
                entry_year = 2026 - ano_social + 1

                with connection.cursor() as cursor:
                    if total_pts > 0:
                        rem = total_pts
                        chunk_idx = 0
                        motivos = motivos_pos.get(sub_id, motivos_pos[1])

                        while rem > 0:
                            if rem >= Decimal("3.00"):
                                chunk = Decimal("3.00")
                            elif rem >= Decimal("2.00"):
                                chunk = Decimal("2.00")
                            elif rem >= Decimal("1.50"):
                                chunk = Decimal("1.50")
                            elif rem >= Decimal("1.00"):
                                chunk = Decimal("1.00")
                            else:
                                chunk = rem

                            rem -= chunk
                            chunk_idx += 1
                            span = max(1, 2026 - entry_year + 1)
                            year = min(2026, entry_year + (chunk_idx % span))
                            motivo = motivos[chunk_idx % len(motivos)]

                            seq_by_year[year] = seq_by_year.get(year, 500) + 1
                            seq_num = seq_by_year[year]

                            exp, _ = Expediente.objects.update_or_create(
                                numero=f"EXP-{seq_num:04d}/{year}",
                                defaults={
                                    "socio": django_socio,
                                    "titulo": motivo[:255],
                                    "estado": EstadoExpedienteEnum.EMITIDO,
                                    "puntos": chunk,
                                    "motivo": motivo,
                                    "urgencia": UrgenciaExpedienteEnum.NORMAL,
                                    "descargo_presentado": False,
                                },
                            )
                            exp.socios.add(django_socio)

                            if not exp.cambios_estado.exists():
                                CambioEstadoExpediente.objects.create(
                                    expediente=exp,
                                    estado_anterior=EstadoExpedienteEnum.CREADO,
                                    estado_nuevo=EstadoExpedienteEnum.EMITIDO,
                                    actor=actor_username,
                                    motivo=f"Reconocimiento: {motivo[:100]}",
                                )

                            q = connection.ops.quote_name
                            self._upsert(
                                cursor,
                                "tribunal_expediente",
                                [
                                    "idExpediente",
                                    "nroExpediente",
                                    "estadoExpediente_id",
                                    "puntos_id",
                                ],
                                [exp.id, f"{seq_num}/{year}"[:9], 6, 2],
                                ["idExpediente"],
                                ["nroExpediente", "estadoExpediente_id"],
                            )

                            cursor.execute(
                                f"INSERT INTO {q('tribunal_puntajeaplicado')} "
                                f"({q('puntajeAplicado')}, {q('socio_id')}, {q('expediente_id')}) "
                                f"VALUES (%s, %s, %s)",
                                [chunk, nro_socio, exp.id],
                            )
                            total_expedientes += 1

                    elif total_pts < 0:
                        rem = total_pts
                        chunk_idx = 0

                        while rem < 0:
                            if rem <= Decimal("-3.00"):
                                chunk = Decimal("-3.00")
                            elif rem <= Decimal("-2.00"):
                                chunk = Decimal("-2.00")
                            elif rem <= Decimal("-1.50"):
                                chunk = Decimal("-1.50")
                            elif rem <= Decimal("-1.00"):
                                chunk = Decimal("-1.00")
                            else:
                                chunk = rem

                            rem -= chunk
                            chunk_idx += 1
                            span = max(1, 2026 - entry_year + 1)
                            year = min(2026, entry_year + (chunk_idx % span))
                            motivo = motivos_neg[chunk_idx % len(motivos_neg)]

                            seq_by_year[year] = seq_by_year.get(year, 500) + 1
                            seq_num = seq_by_year[year]

                            exp, _ = Expediente.objects.update_or_create(
                                numero=f"EXP-{seq_num:04d}/{year}",
                                defaults={
                                    "socio": django_socio,
                                    "titulo": motivo[:255],
                                    "estado": EstadoExpedienteEnum.EMITIDO,
                                    "puntos": chunk,
                                    "motivo": motivo,
                                    "urgencia": UrgenciaExpedienteEnum.NORMAL,
                                    "descargo_presentado": False,
                                },
                            )
                            exp.socios.add(django_socio)

                            if not exp.cambios_estado.exists():
                                CambioEstadoExpediente.objects.create(
                                    expediente=exp,
                                    estado_anterior=EstadoExpedienteEnum.CREADO,
                                    estado_nuevo=EstadoExpedienteEnum.EMITIDO,
                                    actor=actor_username,
                                    motivo=f"Sanción: {motivo[:100]}",
                                )

                            q = connection.ops.quote_name
                            self._upsert(
                                cursor,
                                "tribunal_expediente",
                                [
                                    "idExpediente",
                                    "nroExpediente",
                                    "estadoExpediente_id",
                                    "puntos_id",
                                ],
                                [exp.id, f"{seq_num}/{year}"[:9], 6, 3],
                                ["idExpediente"],
                                ["nroExpediente", "estadoExpediente_id"],
                            )

                            cursor.execute(
                                f"INSERT INTO {q('tribunal_puntajeaplicado')} "
                                f"({q('puntajeAplicado')}, {q('socio_id')}, {q('expediente_id')}) "
                                f"VALUES (%s, %s, %s)",
                                [chunk, nro_socio, exp.id],
                            )
                            total_expedientes += 1

                    self._upsert(
                        cursor,
                        "tribunal_puntajegeneral",
                        ["socio_id", "puntos", "felicitaciones", "llamadosAtencion"],
                        [nro_socio, total_pts, felicitaciones, llamados],
                        ["socio_id"],
                        ["puntos", "felicitaciones", "llamadosAtencion"],
                    )

                    AtencionFelicitacion.objects.update_or_create(
                        socio=django_socio,
                        defaults={
                            "felicitaciones": felicitaciones,
                            "llamadosAtencion": llamados,
                        },
                    )
                    count_socios += 1

        self.stdout.write(
            f"✓ Generados {total_expedientes} expedientes para {count_socios} socios."
        )

    def _sync_zero_balance_socios(self) -> None:
        """Asegura que los socios sin expedientes figuren con 0.00 pts en caché."""
        self.stdout.write(
            self.style.NOTICE("\n--- 5. Fijando saldos en 0.00 para socios sin causas ---")
        )
        q = connection.ops.quote_name
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT DISTINCT {q('socio_id')} FROM {q('tribunal_puntajeaplicado')}")
            socios_con_puntos = {r[0] for r in cursor.fetchall()}

            cursor.execute(f"SELECT {q('nroSocio')} FROM {q('socio_lista')}")
            todos_socios = [r[0] for r in cursor.fetchall()]

            zero_rows = [
                [nro, Decimal("0.00"), 0, 0]
                for nro in todos_socios
                if nro not in socios_con_puntos
            ]
            self._upsert_many(
                cursor,
                "tribunal_puntajegeneral",
                ["socio_id", "puntos", "felicitaciones", "llamadosAtencion"],
                zero_rows,
                ["socio_id"],
                ["puntos", "felicitaciones", "llamadosAtencion"],
            )
            cero_count = len(zero_rows)

        self.stdout.write(f"✓ {cero_count} socios fijados en 0.00 puntos.")

    def _verify_reconciliation(self) -> None:
        """Verifica la consistencia integral y la tasa de reconciliación en ranking."""
        self.stdout.write(
            self.style.NOTICE("\n--- 6. Verificación de consistencia del Libro Mayor y Ranking ---")
        )

        q = connection.ops.quote_name
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) FROM {q('socio_lista')}")
            total_padron = cursor.fetchone()[0]

            cursor.execute(
                f"SELECT COUNT(*) FROM {q('tribunal_expediente')} "
                f"WHERE {q('estadoExpediente_id')} = 6"
            )
            total_exp_emitidos = cursor.fetchone()[0]

            cursor.execute(
                f"SELECT COUNT(*), SUM({q('puntajeAplicado')}) "
                f"FROM {q('tribunal_puntajeaplicado')}"
            )
            asientos_count, sum_asientos = cursor.fetchone()

            cursor.execute(f"SELECT SUM({q('puntos')}) FROM {q('tribunal_puntajegeneral')}")
            sum_cache = cursor.fetchone()[0]

            diff_expr = (
                f"ROUND(CAST(COALESCE(SUM(pa.{q('puntajeAplicado')}), 0.00) "
                f"- pg.{q('puntos')} AS DECIMAL(10, 2)), 2)"
            )
            cursor.execute(
                f"""
                SELECT pg.{q("socio_id")}, pg.{q("puntos")},
                       COALESCE(SUM(pa.{q("puntajeAplicado")}), 0.00) AS sum_pa,
                       {diff_expr} AS diff
                FROM {q("tribunal_puntajegeneral")} pg
                LEFT JOIN {q("tribunal_puntajeaplicado")} pa
                    ON pg.{q("socio_id")} = pa.{q("socio_id")}
                GROUP BY pg.{q("socio_id")}, pg.{q("puntos")}
                HAVING {diff_expr} != 0.00
                """
            )
            discrepancias = cursor.fetchall()

        self.stdout.write(f"• Total socios en padrón: {total_padron}")
        self.stdout.write(f"• Total expedientes emitidos: {total_exp_emitidos}")
        self.stdout.write(f"• Asientos en libro mayor: {asientos_count} (Suma: {sum_asientos})")
        self.stdout.write(f"• Suma en caché general: {sum_cache}")

        if not discrepancias:
            self.stdout.write(
                self.style.SUCCESS(
                    "✓ RECONCILIACIÓN 100%: Cero discrepancias entre libro mayor y caché."
                )
            )
        else:
            self.stdout.write(
                self.style.ERROR(
                    f"✗ ALERTA: Se detectaron {len(discrepancias)} discrepancias de saldo."
                )
            )
            for d in discrepancias[:5]:
                self.stdout.write(f"  Socio {d[0]}: cache={d[1]}, sum_pa={d[2]}, diff={d[3]}")
