"""Amplía tribunal_evento.grupo_convocado a VARCHAR(100) para soportar múltiples grupos (RF-30)."""

from django.db import migrations, models


def _truncate_grupo_convocado_for_reverse(apps, schema_editor) -> None:
    """Recorta valores >10 caracteres al revertir a 0032 para compatibilidad con MySQL estricto."""
    EventoInstitucional = apps.get_model("expedientes", "EventoInstitucional")
    for evento in EventoInstitucional.objects.exclude(grupo_convocado__isnull=True):
        if len(evento.grupo_convocado) > 10:
            evento.grupo_convocado = evento.grupo_convocado[:10]
            evento.save(update_fields=["grupo_convocado"])


class Migration(migrations.Migration):
    dependencies = [
        ("expedientes", "0032_libro_mayor_reversion_y_auditoria_consulta"),
    ]

    operations = [
        migrations.AlterField(
            model_name="eventoinstitucional",
            name="grupo_convocado",
            field=models.CharField(
                blank=True,
                db_column="grupo_convocado",
                max_length=100,
                null=True,
            ),
        ),
        migrations.RunPython(
            migrations.RunPython.noop,
            reverse_code=_truncate_grupo_convocado_for_reverse,
        ),
    ]
