"""Comando de gestión para adaptar y cargar el esquema y datos semilla del sistema legado."""

import re
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

LEGACY_BOOLEAN_COLUMNS: dict[str, set[str]] = {
    "auth_user": {"is_superuser", "is_staff", "is_active"},
    "socio_lista": {"ingresante", "forzarCambioClave"},
    "socio_email": {"comprobado", "habilitado"},
    "tribunal_evento": {"tieneHoraFin", "es_obligatoria", "es_sancionable"},
    "tribunal_asistente": {"notificado", "procesado_disciplinario"},
    "tribunal_sancion": {"notificacionSancion", "aprobada"},
    "tribunal_reglamento": {"activo"},
}


class Command(BaseCommand):
    help = "Adapta y carga tablas y datos semilla del esquema legado en SQLite/MySQL/PostgreSQL."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--path",
            type=str,
            default=None,
            help="Ruta al archivo sistema_actual_legado_schema.sql",
        )
        parser.add_argument(
            "--clean",
            action="store_true",
            help="Limpia y recrea las tablas antes de insertar los datos semilla.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        sql_path_opt = options.get("path")
        if sql_path_opt:
            file_path = Path(sql_path_opt)
        else:
            file_path = (
                settings.BASE_DIR.parent
                / "docs"
                / "analisis-proceso-actual"
                / "sistema-actual"
                / "sistema_actual_legado_schema.sql"
            )

        if not file_path.exists():
            raise CommandError(f"No se encontró el archivo SQL legado en: {file_path}")

        self.stdout.write(f"Leyendo esquema legado desde: {file_path}")
        with open(file_path, encoding="utf-8") as f:
            raw_sql = f.read()

        vendor = connection.vendor
        is_sqlite = vendor == "sqlite"
        is_postgres = vendor == "postgresql"
        self.stdout.write(f"Motor de base de datos detectado: {vendor}")

        pg_identity_cols: list[tuple[str, str]] = []
        if is_sqlite:
            statements = self._adapt_mysql_to_sqlite(raw_sql, clean=options.get("clean", False))
        elif is_postgres:
            statements, pg_identity_cols = self._adapt_mysql_to_postgresql(
                raw_sql, clean=options.get("clean", False)
            )
        else:
            statements = self._clean_mysql_statements(raw_sql, clean=options.get("clean", False))

        self.stdout.write(f"Ejecutando {len(statements)} sentencias SQL...")

        if is_sqlite:
            connection.ensure_connection()
            connection.connection.execute("PRAGMA foreign_keys = OFF;")
        elif not is_postgres:
            with connection.cursor() as cursor:
                cursor.execute("SET FOREIGN_KEY_CHECKS = 0;")

        with connection.cursor() as cursor:
            executed_tables = 0
            executed_inserts = 0

            for stmt in statements:
                stmt_clean = stmt.strip()
                if not stmt_clean:
                    continue
                try:
                    if is_postgres and connection.in_atomic_block:
                        with transaction.atomic():
                            cursor.execute(stmt_clean)
                    else:
                        cursor.execute(stmt_clean)
                    upper_s = stmt_clean.upper()
                    if upper_s.startswith("CREATE TABLE"):
                        executed_tables += 1
                    elif upper_s.startswith("INSERT"):
                        executed_inserts += 1

                except Exception as exc:
                    warn_msg = (
                        f"Advertencia al ejecutar sentencia: {exc}\nSentencia: {stmt_clean[:90]}..."
                    )
                    self.stderr.write(self.style.WARNING(warn_msg))

            if is_postgres:
                for tbl_name, col_name in pg_identity_cols:
                    try:
                        seq_sql = (
                            f"SELECT setval("
                            f'pg_get_serial_sequence(\'"{tbl_name}"\', \'{col_name}\'), '
                            f'COALESCE((SELECT MAX("{col_name}") FROM "{tbl_name}"), 1), true)'
                        )
                        if connection.in_atomic_block:
                            with transaction.atomic():
                                cursor.execute(seq_sql)
                        else:
                            cursor.execute(seq_sql)
                    except Exception:
                        pass

            if is_sqlite:
                connection.connection.execute("PRAGMA foreign_keys = ON;")
            elif not is_postgres:
                cursor.execute("SET FOREIGN_KEY_CHECKS = 1;")

            # Consultar métricas de verificación
            cursor.execute("SELECT count(*) FROM socio_lista;")
            socios_count = cursor.fetchone()[0]

            cursor.execute("SELECT count(*) FROM socio_tiposubcomision;")
            subcomisiones_count = cursor.fetchone()[0]

            cursor.execute("SELECT count(*) FROM tribunal_puntajegeneral;")
            ptj_gral_count = cursor.fetchone()[0]

            cursor.execute("SELECT count(*) FROM tribunal_puntajeaplicado;")
            ptj_aplicado_count = cursor.fetchone()[0]

        self.stdout.write(
            self.style.SUCCESS(
                f"Carga completada exitosamente:\n"
                f" - Tablas procesadas: {executed_tables}\n"
                f" - Inserciones ejecutadas: {executed_inserts}\n"
                f" - Socios cargados: {socios_count}\n"
                f" - Subcomisiones cargadas: {subcomisiones_count}\n"
                f" - Puntajes Generales (cache): {ptj_gral_count}\n"
                f" - Puntajes Aplicados (libro mayor): {ptj_aplicado_count}"
            )
        )

    def _split_sql_statements(self, sql: str) -> list[str]:
        """Separa sentencias SQL respetando cadenas de texto entre comillas y comentarios."""
        raw_statements = []
        current: list[str] = []
        in_quote = False
        quote_char = ""
        in_line_comment = False
        i = 0
        n = len(sql)

        while i < n:
            c = sql[i]

            if in_line_comment:
                if c == "\n":
                    in_line_comment = False
                i += 1
                continue

            if in_quote:
                current.append(c)
                if c == quote_char:
                    if i + 1 < n and sql[i + 1] == quote_char:
                        current.append(sql[i + 1])
                        i += 1
                    else:
                        in_quote = False
                i += 1
                continue

            if c in ("'", '"', "`"):
                in_quote = True
                quote_char = c
                current.append(c)
                i += 1
                continue

            if c == "-" and i + 1 < n and sql[i + 1] == "-":
                in_line_comment = True
                i += 2
                continue

            if c == ";":
                stmt = "".join(current).strip()
                if stmt:
                    raw_statements.append(stmt)
                current = []
                i += 1
                continue

            current.append(c)
            i += 1

        if current:
            stmt = "".join(current).strip()
            if stmt:
                raw_statements.append(stmt)

        return raw_statements

    def _clean_mysql_statements(self, sql: str, clean: bool = False) -> list[str]:
        """
        Limpia sentencias MySQL manteniendo compatibilidad nativa y preservando
        la base de datos de Django. Omite CREATE TABLE si la tabla ya existe
        para evitar commits implícitos que romperían transacciones en tests.
        """
        raw_statements = self._split_sql_statements(sql)
        existing_tables = set(connection.introspection.table_names())
        statements = []
        for stmt in raw_statements:
            clean_stmt = stmt.strip()
            upper = clean_stmt.upper()
            if upper.startswith(("SET NAMES", "SET FOREIGN_KEY_CHECKS", "CREATE DATABASE", "USE ")):
                continue
            if upper.startswith("DROP TABLE") and not clean:
                continue
            if upper.startswith("CREATE TABLE"):
                match = re.search(
                    r"CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+[`\"']?(\w+)[`\"']?",
                    clean_stmt,
                    re.IGNORECASE,
                )
                if match:
                    tbl_name = match.group(1)
                    if tbl_name in existing_tables and not clean:
                        continue
            statements.append(clean_stmt)
        return statements

    def _adapt_mysql_to_sqlite(self, sql: str, clean: bool = False) -> list[str]:
        """Convierte sentencias DDL y DML de MySQL a sintaxis nativa de SQLite."""
        raw_statements = self._split_sql_statements(sql)

        sqlite_stmts = []
        for stmt in raw_statements:
            clean_stmt = stmt.strip()
            upper_stmt = clean_stmt.upper()
            if upper_stmt.startswith("DROP TABLE"):
                if clean:
                    clean_stmt = clean_stmt.replace("`", '"')
                    sqlite_stmts.append(clean_stmt)
            elif upper_stmt.startswith("CREATE TABLE"):
                clean_stmt = re.sub(
                    r"\)\s*ENGINE=.*$", ")", clean_stmt, flags=re.IGNORECASE | re.DOTALL
                )
                clean_stmt = clean_stmt.replace("`", '"')

                match = re.match(
                    r'CREATE TABLE\s+(?:IF NOT EXISTS\s+)?("?\w+"?)\s*\((.*)\)',
                    clean_stmt,
                    flags=re.DOTALL | re.IGNORECASE,
                )
                if not match:
                    continue
                table_name = match.group(1)
                body = match.group(2)

                body_parts = []
                cur_part = []
                paren_depth = 0
                for c in body:
                    if c == "(":
                        paren_depth += 1
                    elif c == ")":
                        paren_depth -= 1
                    if c == "," and paren_depth == 0:
                        body_parts.append("".join(cur_part).strip())
                        cur_part = []
                    else:
                        cur_part.append(c)
                if cur_part:
                    body_parts.append("".join(cur_part).strip())

                new_parts = []
                pk_col = None
                for part in body_parts:
                    pk_match = re.match(
                        r'PRIMARY KEY\s*\(\s*"(\w+)"\s*\)', part, flags=re.IGNORECASE
                    )
                    if pk_match:
                        pk_col = pk_match.group(1)

                for part in body_parts:
                    stripped = part.strip()
                    upper_part = stripped.upper()

                    if (
                        upper_part.startswith("KEY ")
                        or upper_part.startswith('"KEY"')
                        or upper_part.startswith("UNIQUE KEY")
                    ):
                        continue
                    if upper_part.startswith("PRIMARY KEY"):
                        if pk_col:
                            continue

                    if "AUTO_INCREMENT" in upper_part:
                        part = re.sub(
                            r"int\(\d+\)\s+NOT\s+NULL\s+AUTO_INCREMENT",
                            "INTEGER PRIMARY KEY AUTOINCREMENT",
                            part,
                            flags=re.IGNORECASE,
                        )
                        part = re.sub(r"AUTO_INCREMENT", "", part, flags=re.IGNORECASE)

                    part = re.sub(
                        r"ON UPDATE CURRENT_TIMESTAMP\(\d*\)",
                        "",
                        part,
                        flags=re.IGNORECASE,
                    )
                    part = re.sub(
                        r"DEFAULT CURRENT_TIMESTAMP\(\d*\)",
                        "DEFAULT CURRENT_TIMESTAMP",
                        part,
                        flags=re.IGNORECASE,
                    )
                    part = re.sub(r"int\(\d+\)", "INTEGER", part, flags=re.IGNORECASE)
                    part = re.sub(r"tinyint\(\d+\)", "INTEGER", part, flags=re.IGNORECASE)
                    part = re.sub(r"longtext", "TEXT", part, flags=re.IGNORECASE)
                    part = re.sub(r"double", "REAL", part, flags=re.IGNORECASE)

                    if (
                        pk_col
                        and re.match(rf'"{pk_col}"\s+', stripped, flags=re.IGNORECASE)
                        and "PRIMARY KEY" not in part.upper()
                    ):
                        part = re.sub(r"NOT NULL", "PRIMARY KEY", part, flags=re.IGNORECASE)
                        if "PRIMARY KEY" not in part.upper():
                            part = part.strip() + " PRIMARY KEY"

                    if table_name.strip('"').lower() == "socio_lista":
                        if stripped.startswith(('"codSubcomision"', "codSubcomision")):
                            part = re.sub(r"NOT\s+NULL", "DEFAULT NULL", part, flags=re.IGNORECASE)
                        elif stripped.startswith(('"idTipoSocio"', "idTipoSocio")):
                            part = re.sub(r"NOT\s+NULL", "DEFAULT NULL", part, flags=re.IGNORECASE)
                        elif stripped.startswith(('"fechaNac"', "fechaNac")):
                            part = re.sub(r"NOT\s+NULL", "DEFAULT NULL", part, flags=re.IGNORECASE)

                    new_parts.append(part.strip())

                sqlite_stmt = (
                    f"CREATE TABLE IF NOT EXISTS {table_name} (\n  "
                    + ",\n  ".join(new_parts)
                    + "\n)"
                )
                sqlite_stmts.append(sqlite_stmt)
            elif upper_stmt.startswith("INSERT INTO"):
                clean_stmt = clean_stmt.replace("`", '"')
                # Anexar date_joined con CURRENT_TIMESTAMP para auth_user
                if '"auth_user"' in clean_stmt and "date_joined" not in clean_stmt:
                    clean_stmt = clean_stmt.replace('("id",', '("date_joined", "id",')
                    clean_stmt = re.sub(r"\(\s*(\d+)\s*,", r"(datetime('now'), \1,", clean_stmt)
                # Reemplazar con INSERT OR REPLACE INTO y remover
                # ON DUPLICATE KEY UPDATE para SQLite
                clean_stmt = re.sub(
                    r"\s+ON\s+DUPLICATE\s+KEY\s+UPDATE.*$",
                    "",
                    clean_stmt,
                    flags=re.IGNORECASE | re.DOTALL,
                )
                clean_stmt = re.sub(
                    r"^INSERT INTO", "INSERT OR REPLACE INTO", clean_stmt, flags=re.IGNORECASE
                )
                sqlite_stmts.append(clean_stmt)

        return sqlite_stmts

    def _split_top_level(self, text: str, delimiter: str = ",") -> list[str]:
        """Divide una cadena por delimitador respetando paréntesis y comillas simples."""
        parts: list[str] = []
        current: list[str] = []
        paren_depth = 0
        in_quote = False
        i = 0
        n = len(text)
        while i < n:
            c = text[i]
            if in_quote:
                current.append(c)
                if c == "'":
                    if i + 1 < n and text[i + 1] == "'":
                        current.append(text[i + 1])
                        i += 1
                    else:
                        in_quote = False
                i += 1
                continue
            if c == "'":
                in_quote = True
                current.append(c)
            elif c == "(":
                paren_depth += 1
                current.append(c)
            elif c == ")":
                paren_depth -= 1
                current.append(c)
            elif c == delimiter and paren_depth == 0:
                parts.append("".join(current).strip())
                current = []
            else:
                current.append(c)
            i += 1
        if current:
            parts.append("".join(current).strip())
        return parts

    def _rewrite_pg_insert_booleans(
        self, stmt: str, table_name: str, bool_cols: set[str]
    ) -> str:
        """Convierte literales 0/1 a FALSE/TRUE en columnas booleanas de un INSERT PostgreSQL."""
        if not bool_cols:
            return stmt
        match = re.match(
            r'^(INSERT\s+INTO\s+"[^"]+"\s*\(([^)]+)\)\s*VALUES\s*)(.+)$',
            stmt,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if not match:
            return stmt
        prefix, cols_raw, values_raw = match.group(1), match.group(2), match.group(3)
        col_names = [c.strip().strip('"') for c in cols_raw.split(",")]
        bool_indices = {idx for idx, col in enumerate(col_names) if col in bool_cols}
        if not bool_indices:
            return stmt

        tuples = self._split_top_level(values_raw, ",")
        new_tuples: list[str] = []
        for tup in tuples:
            tup_stripped = tup.strip()
            if not (tup_stripped.startswith("(") and tup_stripped.endswith(")")):
                new_tuples.append(tup_stripped)
                continue
            vals = self._split_top_level(tup_stripped[1:-1], ",")
            for idx in bool_indices:
                if idx < len(vals):
                    v = vals[idx].strip()
                    if v == "0":
                        vals[idx] = "FALSE"
                    elif v == "1":
                        vals[idx] = "TRUE"
            new_tuples.append("(" + ", ".join(vals) + ")")

        return prefix + ",\n".join(new_tuples)

    def _adapt_mysql_to_postgresql(
        self, sql: str, clean: bool = False
    ) -> tuple[list[str], list[tuple[str, str]]]:
        """Convierte sentencias DDL y DML de MySQL a sintaxis nativa de PostgreSQL.

        Preserva exactamente los nombres de tablas y columnas legacy (case-sensitive)
        mediante comillas dobles y sincroniza secuencias IDENTITY tras los INSERTs.
        """
        raw_statements = self._split_sql_statements(sql)
        pg_stmts: list[str] = []
        identity_cols: list[tuple[str, str]] = []
        bool_columns_by_table: dict[str, set[str]] = {
            k: set(v) for k, v in LEGACY_BOOLEAN_COLUMNS.items()
        }

        for stmt in raw_statements:
            clean_stmt = stmt.strip()
            upper_stmt = clean_stmt.upper()

            if upper_stmt.startswith(
                ("SET NAMES", "SET FOREIGN_KEY_CHECKS", "CREATE DATABASE", "USE ")
            ):
                continue

            if upper_stmt.startswith("DROP TABLE"):
                if clean:
                    clean_stmt = clean_stmt.replace("`", '"')
                    if "CASCADE" not in upper_stmt:
                        clean_stmt = f"{clean_stmt} CASCADE"
                    pg_stmts.append(clean_stmt)
                continue

            if upper_stmt.startswith("CREATE TABLE"):
                clean_stmt = re.sub(
                    r"\)\s*ENGINE=.*$", ")", clean_stmt, flags=re.IGNORECASE | re.DOTALL
                )
                clean_stmt = clean_stmt.replace("`", '"')

                match = re.match(
                    r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?("?\w+"?)\s*\((.*)\)',
                    clean_stmt,
                    flags=re.DOTALL | re.IGNORECASE,
                )
                if not match:
                    continue

                raw_table = match.group(1).strip('"')
                table_quoted = f'"{raw_table}"'
                body = match.group(2)
                body_parts = self._split_top_level(body, ",")

                table_bools = bool_columns_by_table.setdefault(raw_table, set())
                new_parts: list[str] = []

                for part in body_parts:
                    stripped = part.strip()
                    upper_part = stripped.upper()

                    if (
                        upper_part.startswith("KEY ")
                        or upper_part.startswith('"KEY"')
                        or upper_part.startswith("CONSTRAINT ")
                        or upper_part.startswith("FOREIGN KEY")
                    ):
                        continue

                    if upper_part.startswith("UNIQUE KEY"):
                        uniq_match = re.search(r"\(([^)]+)\)", stripped)
                        if uniq_match:
                            new_parts.append(f"UNIQUE ({uniq_match.group(1)})")
                        continue

                    if upper_part.startswith("PRIMARY KEY"):
                        new_parts.append(stripped)
                        continue

                    col_match = re.match(r'^"([^"]+)"\s+', stripped)
                    col_name = col_match.group(1) if col_match else None

                    if "AUTO_INCREMENT" in upper_part:
                        part = re.sub(
                            r"bigint\(\d+\)\s+NOT\s+NULL\s+AUTO_INCREMENT",
                            "BIGINT GENERATED BY DEFAULT AS IDENTITY NOT NULL",
                            part,
                            flags=re.IGNORECASE,
                        )
                        part = re.sub(
                            r"int\(\d+\)\s+NOT\s+NULL\s+AUTO_INCREMENT",
                            "INTEGER GENERATED BY DEFAULT AS IDENTITY NOT NULL",
                            part,
                            flags=re.IGNORECASE,
                        )
                        part = re.sub(r"\bAUTO_INCREMENT\b", "", part, flags=re.IGNORECASE)
                        if col_name:
                            identity_cols.append((raw_table, col_name))

                    if re.search(r"\btinyint\(1\)", part, flags=re.IGNORECASE):
                        if col_name:
                            table_bools.add(col_name)
                        part = re.sub(
                            r"\btinyint\(1\)(\s+(?:NOT\s+)?NULL)?\s+DEFAULT\s+0\b",
                            r"BOOLEAN\1 DEFAULT FALSE",
                            part,
                            flags=re.IGNORECASE,
                        )
                        part = re.sub(
                            r"\btinyint\(1\)(\s+(?:NOT\s+)?NULL)?\s+DEFAULT\s+1\b",
                            r"BOOLEAN\1 DEFAULT TRUE",
                            part,
                            flags=re.IGNORECASE,
                        )
                        part = re.sub(r"\btinyint\(1\)", "BOOLEAN", part, flags=re.IGNORECASE)

                    part = re.sub(
                        r"ON\s+UPDATE\s+CURRENT_TIMESTAMP(?:\(\d*\))?",
                        "",
                        part,
                        flags=re.IGNORECASE,
                    )
                    part = re.sub(
                        r"DEFAULT\s+CURRENT_TIMESTAMP(?:\(\d*\))?",
                        "DEFAULT CURRENT_TIMESTAMP",
                        part,
                        flags=re.IGNORECASE,
                    )
                    part = re.sub(
                        r"\bdatetime(?:\(\d+\))?",
                        "TIMESTAMP WITH TIME ZONE",
                        part,
                        flags=re.IGNORECASE,
                    )
                    part = re.sub(
                        r"\bsmallint\(\d+\)(?:\s+unsigned)?",
                        "SMALLINT",
                        part,
                        flags=re.IGNORECASE,
                    )
                    part = re.sub(
                        r"\bbigint\(\d+\)(?:\s+unsigned)?",
                        "BIGINT",
                        part,
                        flags=re.IGNORECASE,
                    )
                    part = re.sub(
                        r"\bint\(\d+\)(?:\s+unsigned)?",
                        "INTEGER",
                        part,
                        flags=re.IGNORECASE,
                    )
                    part = re.sub(
                        r"\btinyint\(\d+\)(?:\s+unsigned)?",
                        "SMALLINT",
                        part,
                        flags=re.IGNORECASE,
                    )
                    part = re.sub(r"\b(?:long|medium)text\b", "TEXT", part, flags=re.IGNORECASE)
                    part = re.sub(r"\bdouble\b", "DOUBLE PRECISION", part, flags=re.IGNORECASE)

                    if raw_table.lower() == "socio_lista" and col_name in (
                        "codSubcomision",
                        "idTipoSocio",
                        "fechaNac",
                    ):
                        part = re.sub(r"\bNOT\s+NULL\b", "DEFAULT NULL", part, flags=re.IGNORECASE)

                    new_parts.append(re.sub(r"\s+", " ", part).strip())

                pg_stmt = (
                    f"CREATE TABLE IF NOT EXISTS {table_quoted} (\n  "
                    + ",\n  ".join(new_parts)
                    + "\n)"
                )
                pg_stmts.append(pg_stmt)
                continue

            if upper_stmt.startswith("INSERT"):
                clean_stmt = clean_stmt.replace("`", '"')
                clean_stmt = clean_stmt.replace("\\'", "''")
                clean_stmt = re.sub(
                    r"^INSERT\s+IGNORE\s+INTO", "INSERT INTO", clean_stmt, flags=re.IGNORECASE
                )
                clean_stmt = re.sub(
                    r"\s+ON\s+DUPLICATE\s+KEY\s+UPDATE.*$",
                    "",
                    clean_stmt,
                    flags=re.IGNORECASE | re.DOTALL,
                )

                if '"auth_user"' in clean_stmt and "date_joined" not in clean_stmt:
                    clean_stmt = clean_stmt.replace('("id",', '("date_joined", "id",')
                    clean_stmt = re.sub(r"\(\s*(\d+)\s*,", r"(CURRENT_TIMESTAMP, \1,", clean_stmt)

                tbl_match = re.match(
                    r'INSERT\s+INTO\s+"([^"]+)"', clean_stmt, flags=re.IGNORECASE
                )
                if tbl_match:
                    raw_tbl = tbl_match.group(1)
                    clean_stmt = self._rewrite_pg_insert_booleans(
                        clean_stmt, raw_tbl, bool_columns_by_table.get(raw_tbl, set())
                    )

                if "ON CONFLICT" not in clean_stmt.upper():
                    clean_stmt = f"{clean_stmt} ON CONFLICT DO NOTHING"

                pg_stmts.append(clean_stmt)

        return pg_stmts, identity_cols
