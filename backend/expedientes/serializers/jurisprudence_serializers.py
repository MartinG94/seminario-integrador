"""Contratos de lectura para el catálogo de jurisprudencia institucional."""

from rest_framework import serializers


class JurisprudenceCatalogItemSerializer(serializers.Serializer):
    """Metadatos de una resolución publicada; excluye adjuntos y datos procesales privados."""

    expediente_id = serializers.IntegerField(source="pk", read_only=True)
    numero = serializers.CharField(read_only=True)
    titulo = serializers.CharField(read_only=True)
    fecha_emision = serializers.DateTimeField(
        source="fecha_catalogo", allow_null=True, read_only=True
    )
    resolucion_version = serializers.IntegerField(read_only=True)
    tipo_accion = serializers.SerializerMethodField()
    puntos_finales = serializers.DecimalField(
        source="resolucion_puntos",
        max_digits=10,
        decimal_places=2,
        allow_null=True,
        read_only=True,
    )
    medidas = serializers.SerializerMethodField()

    def get_tipo_accion(self, obj) -> str:
        tipo_accion = getattr(obj, "tipo_accion_solicitud", None)
        if tipo_accion in ("SANCTION", "MERIT"):
            return tipo_accion
        puntos = getattr(obj, "resolucion_puntos", None)
        if puntos is None:
            puntos = obj.puntos
        return "SANCTION" if puntos is not None and puntos < 0 else "MERIT"

    def get_medidas(self, obj) -> list[str]:
        return getattr(obj, "resolucion_medidas", None) or []

