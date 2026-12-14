"""Agrega EXPULSION, adjuntos T01 y expedientes referenciados en descargos."""

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import expedientes.models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("expedientes", "0034_scrum86_ampliar_grupo_convocado"),
    ]

    operations = [
        migrations.AddField(
            model_name="descargoexpediente",
            name="expedientes_referenciados",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text=(
                    "IDs de expedientes emitidos referenciados como antecedentes en el descargo."
                ),
            ),
        ),
        migrations.AlterField(
            model_name="solicitudt01",
            name="puntaje_especial",
            field=models.CharField(
                blank=True,
                choices=[
                    ("", "Sin puntaje especial"),
                    ("LLAMADO_ATENCION", "Llamado de Atención"),
                    ("FELICITACION", "Felicitación"),
                    ("EXPULSION", "Pedido de expulsión"),
                ],
                default="",
                max_length=20,
            ),
        ),
        migrations.CreateModel(
            name="AdjuntoSolicitudT01",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "archivo",
                    models.FileField(upload_to=expedientes.models.adjunto_t01_upload_to),
                ),
                ("nombre_original", models.CharField(max_length=255)),
                ("content_type", models.CharField(max_length=100)),
                ("size_bytes", models.PositiveIntegerField()),
                ("sha256_hash", models.CharField(db_index=True, max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                (
                    "solicitud",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="adjuntos",
                        to="expedientes.solicitudt01",
                    ),
                ),
                (
                    "uploaded_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="adjuntos_t01_subidos",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "expedientes_adjunto_solicitud_t01",
                "ordering": ["created_at"],
            },
        ),
    ]
