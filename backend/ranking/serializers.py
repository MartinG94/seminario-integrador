"""Serializadores para el Ranking de Socios Reconciliado (SGD-AVEIT)."""

from decimal import Decimal

from rest_framework import serializers

from padron.models import Socio, Subcomision
from ranking.models import PuntajeGeneral
from ranking.services import calculate_reconciliation


class RankingSocioSerializer(serializers.ModelSerializer):
    """
    Serializador que implementa el contrato RankingSocio esperado por Angular:
    - id (string / int)
    - legajo (string)
    - nombre (string)
    - apellido (string)
    - categoria ('ACTIVO' | 'PASIVO')
    - subcomision (string)
    - grupo (string | null)
    - saldo (number)
    - saldoHistorico (number)
    - saldoPuntajeGeneral (number)
    - diferencia (number)
    - reconciliado (boolean)
    """

    id = serializers.SerializerMethodField()
    numero_socio = serializers.SerializerMethodField()
    legajo = serializers.SerializerMethodField()
    nombre = serializers.CharField()
    apellido = serializers.CharField()
    categoria = serializers.SerializerMethodField()
    subcomision = serializers.SerializerMethodField()
    grupo = serializers.SerializerMethodField()
    saldo = serializers.SerializerMethodField()
    saldoHistorico = serializers.SerializerMethodField()
    saldoPuntajeGeneral = serializers.SerializerMethodField()
    diferencia = serializers.SerializerMethodField()
    reconciliado = serializers.SerializerMethodField()

    class Meta:
        model = Socio
        fields = (
            "id",
            "numero_socio",
            "legajo",
            "nombre",
            "apellido",
            "categoria",
            "subcomision",
            "grupo",
            "saldo",
            "saldoHistorico",
            "saldoPuntajeGeneral",
            "diferencia",
            "reconciliado",
        )

    def get_id(self, obj: Socio) -> str:
        return str(obj.nroSocio)

    def get_numero_socio(self, obj: Socio) -> int:
        return obj.nroSocio

    def get_legajo(self, obj: Socio) -> str:
        legajo_val = getattr(obj, "legajo_calc", None)
        if legajo_val is not None and str(legajo_val).strip():
            return str(legajo_val)
        # Si la instancia viene de get_reconciled_ranking_queryset (tiene legajo_calc),
        # sabemos que no tiene estudio sin disparar queries adicionales (evita N+1).
        if hasattr(obj, "legajo_calc"):
            return str(obj.nroSocio)
        # Fallback defensivo cuando la instancia no fue anotada por la función de servicio
        try:
            estudio = obj.estudios.first() if hasattr(obj, "estudios") else None
            return str(estudio.nroLegajo) if estudio else str(obj.nroSocio)
        except Exception:
            return str(obj.nroSocio)

    def get_categoria(self, obj: Socio) -> str:
        cod_estado = getattr(obj, "cod_estado_calc", None)
        estado_map = {
            3: "INACTIVO_JUNIOR",
            4: "INACTIVO_SENIOR",
            5: "BAJA",
            6: "EX_VIAJERO",
            7: "EN_ESPERA",
            8: "OTRO",
            9: "SIN_CATEGORIA",
        }
        if cod_estado in estado_map:
            return estado_map[cod_estado]
        return "ACTIVO" if (obj.anoSocial or 0) >= 3 else "PASIVO"

    def get_subcomision(self, obj: Socio) -> str:
        sub_calc = getattr(obj, "subcomision_nombre_calc", None)
        if sub_calc is not None and str(sub_calc).strip():
            return str(sub_calc)
        if (getattr(obj, "anoSocial", None) or 0) in (1, 2):
            return "Sin Subcomisión"
        try:
            return obj.subcomision.nombre if obj.subcomision else "Sin Subcomisión"
        except (Subcomision.DoesNotExist, AttributeError):
            return "Sin Subcomisión"

    def get_grupo(self, obj: Socio) -> str | None:
        grupo_id = getattr(obj, "grupo_id_calc", None)
        if grupo_id is None:
            return None
        return f"G{grupo_id}"

    def _get_reconciliation(self, obj: Socio) -> tuple[Decimal, Decimal, Decimal, bool]:
        """Calcula o recupera del caché de instancia las cifras de reconciliación."""
        if hasattr(obj, "_cached_reconciliation"):
            return obj._cached_reconciliation

        saldo_hist = getattr(obj, "saldo_historico_calc", None)
        saldo_cache = getattr(obj, "saldo_cache_calc", None)

        if saldo_hist is None:
            saldo_hist = sum(p.puntajeAplicado for p in obj.puntajes_aplicados.all())
        if saldo_cache is None:
            try:
                saldo_cache = (
                    obj.puntaje_general.puntos
                    if hasattr(obj, "puntaje_general") and obj.puntaje_general
                    else Decimal("0.00")
                )
            except (PuntajeGeneral.DoesNotExist, AttributeError):
                saldo_cache = Decimal("0.00")

        obj._cached_reconciliation = calculate_reconciliation(saldo_hist, saldo_cache)
        return obj._cached_reconciliation

    def get_saldo(self, obj: Socio) -> Decimal:
        sh, _, _, _ = self._get_reconciliation(obj)
        return sh

    def get_saldoHistorico(self, obj: Socio) -> Decimal:
        sh, _, _, _ = self._get_reconciliation(obj)
        return sh

    def get_saldoPuntajeGeneral(self, obj: Socio) -> Decimal:
        _, sc, _, _ = self._get_reconciliation(obj)
        return sc

    def get_diferencia(self, obj: Socio) -> Decimal:
        _, _, diff, _ = self._get_reconciliation(obj)
        return diff

    def get_reconciliado(self, obj: Socio) -> bool:
        _, _, _, rec = self._get_reconciliation(obj)
        return rec
