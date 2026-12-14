"""Agrega expedientes_referenciados a DescargoVersion y EXPULSION a AsientoLibroMayor.tipo."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("expedientes", "0035_t01_expulsion_adjuntos_y_descargo_referencias"),
    ]

    operations = [
        migrations.AddField(
            model_name="descargoversion",
            name="expedientes_referenciados",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AlterField(
            model_name="asientolibromayor",
            name="tipo",
            field=models.CharField(
                choices=[
                    ("PUNTOS_DIRECTOS", "Puntos directos"),
                    ("SIN_IMPACTO", "Sin impacto en puntos"),
                    ("LLAMADO_ATENCION", "Llamado de atención"),
                    ("FELICITACION", "Felicitación"),
                    ("EXPULSION", "Expulsión"),
                    ("CONSOLIDACION_LLAMADOS", "Tres llamados de atención (-1 punto)"),
                    ("CONSOLIDACION_FELICITACIONES", "Tres felicitaciones (+1 punto)"),
                    ("REVERSION", "Reversión por enmienda"),
                ],
                max_length=30,
            ),
        ),
    ]
