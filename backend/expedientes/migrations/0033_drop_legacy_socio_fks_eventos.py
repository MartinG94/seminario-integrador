from django.db import migrations

LEGACY_SOCIO_FKS: tuple[tuple[str, str], ...] = (
    ("tribunal_evento_convocado", "fk_convocado_socio"),
    ("tribunal_asistente", "fk_asistente_socio"),
    ("atencionFelicitacion", "fk_atencionfel_socio"),
)


def drop_legacy_socio_fks(apps, schema_editor) -> None:
    """Elimina FKs hacia `socio_lista(nroSocio)` en tablas gestionadas por Django.

    Los modelos `EventoConvocado`, `AsistenciaEvento` y `AtencionFelicitacion`
    referencian `socios.Socio` (almacenando `socios_socio.id`), por lo que las FKs
    creadas por versiones previas de `03-scrum50-eventos-asistencias-apercibimientos.sql`
    hacia `socio_lista.nroSocio` causan `IntegrityError (1452)` en MySQL.
    """
    connection = schema_editor.connection
    if connection.vendor != "mysql":
        return

    with connection.cursor() as cursor:
        for table_name, constraint_name in LEGACY_SOCIO_FKS:
            cursor.execute(
                """
                SELECT COUNT(*)
                FROM information_schema.TABLE_CONSTRAINTS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = %s
                  AND CONSTRAINT_NAME = %s
                  AND CONSTRAINT_TYPE = 'FOREIGN KEY'
                """,
                [table_name, constraint_name],
            )
            exists = cursor.fetchone()[0] > 0
            if exists:
                quoted_table = connection.ops.quote_name(table_name)
                quoted_constraint = connection.ops.quote_name(constraint_name)
                cursor.execute(f"ALTER TABLE {quoted_table} DROP FOREIGN KEY {quoted_constraint}")


class Migration(migrations.Migration):
    dependencies = [
        ("expedientes", "0032_libro_mayor_reversion_y_auditoria_consulta"),
    ]

    operations = [
        migrations.RunPython(drop_legacy_socio_fks, migrations.RunPython.noop),
    ]
