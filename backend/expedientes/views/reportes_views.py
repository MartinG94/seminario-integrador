"""Vistas de API REST para reportes e informes institucionales del SGD-AVEIT (SCRUM-63).

Provee:
- ReportesT01View: KPIs y distribuciones del Tablero de Gestión por T01.
- ReportesReunionesView: KPIs y gráficos del Tablero de Gestión por Reuniones.
- ReportesSubcomisionesListView: Lista de subcomisiones para el selector de reportes.
- ReportesSubcomisionView: Balance e interacciones intra/inter de una subcomisión.
- ReportesHistoricoRecordsView: Cuadro de Honor con récord histórico y serie temporal.
- ExpedienteClasificacionPatchView: Clasificación por concepto por parte del Tribunal de Disciplina.
- ReportesResumenView: Resumen analítico de los 7 KPIs institucionales.
- ReportesExportCSVView: Exportación descargable en CSV con UTF-8 BOM y hash SHA256.
"""

import csv
import hashlib
import io

from django.http import HttpResponse
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.services.system_parameters import SystemParameterService
from expedientes.models import Expediente
from expedientes.permissions import (
    CanClassifyExpedientes,
    CanViewReportes,
    IsNotInvolvedInExpediente,
)
from expedientes.services.balance_cuatrimestral_pdf import build_balance_cuatrimestral_pdf
from expedientes.services.balance_cuatrimestral_service import (
    TZ_BUENOS_AIRES,
    BalanceCuatrimestralService,
)
from expedientes.services.reportes_service import ReportesMetricsService, ReportesService
from socios.models import Subcomision


class ReportesT01View(APIView):
    """Retorna los KPIs y distribuciones del Tablero de Gestión por T01."""

    permission_classes = [permissions.IsAuthenticated, CanViewReportes]

    def get(self, request: Request) -> Response:
        subcom_id = request.query_params.get("subcomision_id")
        subcom_id_int = int(subcom_id) if subcom_id and subcom_id.isdigit() else None
        anio_raw = request.query_params.get("anio")
        anio_int = int(anio_raw) if anio_raw and anio_raw.isdigit() else None
        data = ReportesService.obtener_metricas_t01(subcomision_id=subcom_id_int, anio=anio_int)
        return Response(data, status=status.HTTP_200_OK)


class ReportesReunionesView(APIView):
    """Retorna los KPIs y gráficos del Tablero de Gestión por Reuniones."""

    permission_classes = [permissions.IsAuthenticated, CanViewReportes]

    def get(self, request: Request) -> Response:
        subcom_id = request.query_params.get("subcomision_id")
        subcom_id_int = int(subcom_id) if subcom_id and subcom_id.isdigit() else None
        anio_raw = request.query_params.get("anio")
        anio_int = int(anio_raw) if anio_raw and anio_raw.isdigit() else None
        data = ReportesService.obtener_metricas_reuniones(
            subcomision_id=subcom_id_int, anio=anio_int
        )
        return Response(data, status=status.HTTP_200_OK)


class ReportesSubcomisionesListView(APIView):
    """Lista las subcomisiones disponibles para el selector de reportes."""

    permission_classes = [permissions.IsAuthenticated, CanViewReportes]

    def get(self, request: Request) -> Response:
        subs = Subcomision.objects.all().order_by("name")
        data = [{"id": s.id, "nombre": s.name} for s in subs]
        return Response(data, status=status.HTTP_200_OK)


class ReportesSubcomisionView(APIView):
    """Retorna el balance, gráfico Intra vs Inter y nómina de socios de una subcomisión."""

    permission_classes = [permissions.IsAuthenticated, CanViewReportes]

    def get(self, request: Request) -> Response:
        subcom_id = request.query_params.get("subcomision_id")
        if not subcom_id or not subcom_id.isdigit():
            # Por defecto seleccionamos Gestión Social y Ambiental
            gsa = Subcomision.objects.filter(name__icontains="Gestión Social").first()
            subcom_id_int = gsa.id if gsa else 6
        else:
            subcom_id_int = int(subcom_id)

        anio_raw = request.query_params.get("anio")
        anio_int = int(anio_raw) if anio_raw and anio_raw.isdigit() else None
        data = ReportesService.obtener_metricas_subcomision(
            subcomision_id=subcom_id_int, anio=anio_int
        )
        return Response(data, status=status.HTTP_200_OK)


class ReportesHistoricoRecordsView(APIView):
    """Retorna el Cuadro de Honor con el récord histórico de Diego Sánchez y serie 2013-2026."""

    permission_classes = [permissions.IsAuthenticated, CanViewReportes]

    def get(self, request: Request) -> Response:
        data = ReportesService.obtener_historico_y_records()
        return Response(data, status=status.HTTP_200_OK)


class ExpedienteClasificacionPatchView(APIView):
    """Permite al Tribunal de Disciplina clasificar o reclasificar un expediente."""

    permission_classes = [
        permissions.IsAuthenticated,
        CanClassifyExpedientes,
        IsNotInvolvedInExpediente,
    ]

    def patch(self, request: Request, pk: int) -> Response:
        expediente = Expediente.objects.filter(pk=pk).first()
        if not expediente:
            return Response(
                {"error": "Expediente no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )

        active_map = SystemParameterService.get_clasificaciones_map(only_active=True)
        raw_clasificacion = request.data.get("clasificacion")
        nueva_clasificacion = (
            raw_clasificacion.strip().upper() if isinstance(raw_clasificacion, str) else None
        )
        if not nueva_clasificacion or nueva_clasificacion not in active_map:
            opciones = sorted(active_map.keys())
            return Response(
                {"error": f"Clasificación inválida o inactiva. Opciones admitidas: {opciones}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        expediente.clasificacion = nueva_clasificacion
        expediente.save(update_fields=["clasificacion", "updated_at"])

        return Response(
            {
                "mensaje": "Clasificación actualizada correctamente por TD.",
                "expediente_id": expediente.pk,
                "numero": expediente.numero,
                "clasificacion": expediente.clasificacion,
                "clasificacion_display": active_map[expediente.clasificacion],
            },
            status=status.HTTP_200_OK,
        )


class ReportesResumenView(APIView):
    """Devuelve el resumen analítico de los 7 KPIs institucionales con filtros combinables."""

    permission_classes = [permissions.IsAuthenticated, CanViewReportes]

    def get(self, request: Request) -> Response:
        anio = request.query_params.get("anio")
        cuatrimestre = request.query_params.get("cuatrimestre")
        fecha_desde = request.query_params.get("fecha_desde")
        fecha_hasta = request.query_params.get("fecha_hasta")
        subcomision_id = request.query_params.get("subcomision_id")
        concepto = request.query_params.get("concepto")

        data = ReportesMetricsService.calculate_resumen(
            anio=anio,
            cuatrimestre=cuatrimestre,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            subcomision_id=subcomision_id,
            concepto=concepto,
        )

        return Response(data, status=status.HTTP_200_OK)


class ReportesExportCSVView(APIView):
    """Exportación en formato CSV institucional con firma SHA256 y BOM UTF-8."""

    permission_classes = [permissions.IsAuthenticated, CanViewReportes]

    def get(self, request: Request) -> HttpResponse:
        seccion = request.query_params.get("seccion", "subcomisiones").strip().lower()
        anio = request.query_params.get("anio")
        cuatrimestre = request.query_params.get("cuatrimestre")
        fecha_desde = request.query_params.get("fecha_desde")
        fecha_hasta = request.query_params.get("fecha_hasta")
        subcomision_id = request.query_params.get("subcomision_id")
        concepto = request.query_params.get("concepto")

        data = ReportesMetricsService.calculate_resumen(
            anio=anio,
            cuatrimestre=cuatrimestre,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            subcomision_id=subcomision_id,
            concepto=concepto,
        )

        buffer = io.StringIO()
        # Inserción de UTF-8 Byte Order Mark para compatibilidad directa con Excel en español
        buffer.write("\ufeff")
        writer = csv.writer(buffer, delimiter=",", quoting=csv.QUOTE_MINIMAL)

        if seccion == "autoridades":
            writer.writerow(
                [
                    "N.º de Socio",
                    "Autoridad",
                    "Subcomisión",
                    "Rol",
                    "Total Pedidos",
                    "Sanciones",
                    "Méritos",
                    "En Trámite",
                    "Emitidos",
                    "Tasa Emisión (%)",
                ]
            )
            for row in data["pedidos_por_autoridad"]:
                writer.writerow(
                    [
                        row.get("numero_socio") or row.get("legajo", ""),
                        row["nombre_completo"],
                        row["subcomision"],
                        row["rol_display"],
                        row["total_pedidos"],
                        row["sanciones"],
                        row["meritos"],
                        row["en_tramite"],
                        row["emitidos"],
                        row["tasa_emision_pct"],
                    ]
                )
        elif seccion == "conceptos":
            writer.writerow(
                [
                    "Código",
                    "Concepto",
                    "Total Expedientes",
                    "Sanciones",
                    "Méritos",
                    "En Trámite",
                    "Emitidos",
                ]
            )
            for row in data["agrupacion_por_concepto"]:
                writer.writerow(
                    [
                        row["concepto"],
                        row["nombre"],
                        row["total"],
                        row["sanciones"],
                        row["meritos"],
                        row["en_tramite"],
                        row["emitidos"],
                    ]
                )
        elif seccion == "balance":
            writer.writerow(
                [
                    "Subcomisión",
                    "Total Socios",
                    "Puntos Positivos",
                    "Puntos Negativos",
                    "Saldo Neto",
                    "Socios Alerta (<= -7)",
                    "Socios Riesgo (<= -10)",
                    "Saldo Junior (1°-2°)",
                    "Saldo Senior (3°-6°)",
                ]
            )
            for row in data["balance_subcomisiones_y_categorias"]:
                pas_saldo = row["desglose_categorias"]["pasivo"]["saldo_neto"]
                act_saldo = row["desglose_categorias"]["activo"]["saldo_neto"]
                writer.writerow(
                    [
                        row["subcomision_nombre"],
                        row["total_socios"],
                        row["puntos_positivos"],
                        row["puntos_negativos"],
                        row["saldo_neto"],
                        row["socios_alerta_preventiva"],
                        row["socios_riesgo_estatutario"],
                        pas_saldo,
                        act_saldo,
                    ]
                )
        else:  # 'subcomisiones' por defecto
            seccion = "subcomisiones"
            writer.writerow(
                [
                    "Subcomisión",
                    "Total Expedientes",
                    "Expedientes Intra",
                    "Expedientes Inter",
                    "Imputaciones Intra",
                    "Imputaciones Inter",
                    "Conceptos Predominantes",
                ]
            )
            for row in data["pedidos_por_subcomision"]:
                conceptos_str = ", ".join(
                    f"{k}: {v}" for k, v in row["desglose_por_concepto"].items()
                )
                writer.writerow(
                    [
                        row["subcomision_nombre"],
                        row["total_expedientes"],
                        row["expedientes_intra"],
                        row["expedientes_inter"],
                        row["imputaciones_intra"],
                        row["imputaciones_inter"],
                        conceptos_str,
                    ]
                )

        csv_content = buffer.getvalue()
        csv_bytes = csv_content.encode("utf-8")
        sha256_hash = hashlib.sha256(csv_bytes).hexdigest()

        timestamp = timezone.now().strftime("%Y%m%d_%H%M%S")
        filename = f"reporte_{seccion}_{timestamp}.csv"

        response = HttpResponse(csv_bytes, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["X-Report-SHA256"] = sha256_hash
        return response


def _parse_balance_params(request: Request) -> tuple[int, int, int | None]:
    now_ba = timezone.now().astimezone(TZ_BUENOS_AIRES)
    anio_raw = request.query_params.get("anio")
    cuatrimestre_raw = request.query_params.get("cuatrimestre")
    subcom_raw = request.query_params.get("subcomision_id")

    anio = int(anio_raw) if anio_raw is not None and str(anio_raw).strip() else now_ba.year
    cuatrimestre = (
        int(cuatrimestre_raw)
        if cuatrimestre_raw is not None and str(cuatrimestre_raw).strip()
        else (1 if now_ba.month <= 6 else 2)
    )
    subcomision_id = (
        int(subcom_raw) if subcom_raw is not None and str(subcom_raw).strip().isdigit() else None
    )
    return anio, cuatrimestre, subcomision_id


class BalanceCuatrimestralView(APIView):
    """GET /api/v1/expedientes/reportes/balance-cuatrimestral/ (SCRUM-124)."""

    permission_classes = [permissions.IsAuthenticated, CanViewReportes]

    def get(self, request: Request) -> Response:
        try:
            anio, cuatrimestre, subcomision_id = _parse_balance_params(request)
            data = BalanceCuatrimestralService.generar(
                anio=anio,
                cuatrimestre=cuatrimestre,
                subcomision_id=subcomision_id,
            )
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(data, status=status.HTTP_200_OK)


class BalanceCuatrimestralPdfView(APIView):
    """GET /api/v1/expedientes/reportes/balance-cuatrimestral/pdf/ (SCRUM-124)."""

    permission_classes = [permissions.IsAuthenticated, CanViewReportes]

    def get(self, request: Request) -> HttpResponse:
        try:
            anio, cuatrimestre, subcomision_id = _parse_balance_params(request)
            data = BalanceCuatrimestralService.generar(
                anio=anio,
                cuatrimestre=cuatrimestre,
                subcomision_id=subcomision_id,
            )
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        pdf_bytes = build_balance_cuatrimestral_pdf(data)
        sha256_hash = hashlib.sha256(pdf_bytes).hexdigest()
        filename = f"balance_cuatrimestral_{anio}_C{cuatrimestre}.pdf"

        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["X-Report-SHA256"] = sha256_hash
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "no-store"
        return response


class BalanceCuatrimestralCsvView(APIView):
    """GET /api/v1/expedientes/reportes/balance-cuatrimestral/csv/ (SCRUM-124)."""

    permission_classes = [permissions.IsAuthenticated, CanViewReportes]

    def get(self, request: Request) -> HttpResponse:
        try:
            anio, cuatrimestre, subcomision_id = _parse_balance_params(request)
            data = BalanceCuatrimestralService.generar(
                anio=anio,
                cuatrimestre=cuatrimestre,
                subcomision_id=subcomision_id,
            )
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        buffer = io.StringIO()
        buffer.write("\ufeff")
        writer = csv.writer(buffer, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        writer.writerow(
            [
                "N° Socio",
                "Apellido",
                "Nombre",
                "Grupo",
                "Categoría",
                "Subcomisión",
                "Puntos Positivos",
                "Puntos Negativos",
                "Saldo Período",
                "Saldo Acumulado",
            ]
        )
        for row in data["nomina_socios"]:
            writer.writerow(
                [
                    row["numero_socio"] or row["socio_id"],
                    row["apellido"],
                    row["nombre"],
                    row["grupo"],
                    row["categoria_display"],
                    row["subcomision"],
                    f"{row['puntos_positivos']:.2f}",
                    f"{row['puntos_negativos']:.2f}",
                    f"{row['saldo_periodo']:.2f}",
                    f"{row['saldo_acumulado']:.2f}",
                ]
            )

        csv_bytes = buffer.getvalue().encode("utf-8")
        sha256_hash = hashlib.sha256(csv_bytes).hexdigest()
        filename = f"balance_cuatrimestral_{anio}_C{cuatrimestre}.csv"

        response = HttpResponse(csv_bytes, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["X-Report-SHA256"] = sha256_hash
        return response
