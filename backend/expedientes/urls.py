from django.urls import include, path
from rest_framework.routers import DefaultRouter

from expedientes.publication_views import (
    MiSaldoView,
    ResolucionPublicadaPdfView,
    ResolucionPublicadaView,
)
from expedientes.resolution_views import (
    EnmiendaResolucionView,
    ResolucionEmitirView,
    ResolucionFirmarView,
    ResolucionPreviewView,
    ResolucionView,
)
from expedientes.views import (
    AdecuacionT01View,
    AntecedenteT03View,
    ApelacionT01View,
    ArticuloReglamentoDetailView,
    ArticuloReglamentoListCreateView,
    BoardExpedientesView,
    CalcularPlazoView,
    CalendarioFeriadosView,
    CaseNotificationAuditView,
    ComposicionTribunalView,
    DecisionCausalView,
    DescargoVersionesView,
    DispatchCaseOpeningView,
    EventoInstitucionalViewSet,
    EvidenciaDownloadView,
    EvidenciaUploadView,
    ExcluirInvolucradoView,
    ExpedienteCollectionView,
    ExpedienteDetailView,
    ExpedientesPorSocioView,
    ExpedienteVisorView,
    HistorialT01View,
    MisConvocatoriasView,
    MisExpedientesView,
    MisSolicitudesT01View,
    PlazoApelacionView,
    PresentarDescargoView,
    RegistroApercibimientoViewSet,
    ReglamentosVigentesView,
    ReportesExportCSVView,
    ReportesResumenView,
    SocioApercibimientosView,
    SolicitudT01CreateView,
    SolicitudT01DetailView,
    SolicitudT01EmitView,
    TransicionarExpedienteView,
    TransicionExpedienteView,
    ValoracionT03View,
)
from expedientes.views.jurisprudencia_views import (
    JurisprudenciaDetailView,
    JurisprudenciaListView,
    JurisprudenciaPdfView,
)
from expedientes.views.reportes_views import (
    BalanceCuatrimestralCsvView,
    BalanceCuatrimestralPdfView,
    BalanceCuatrimestralView,
    ExpedienteClasificacionPatchView,
    ReportesHistoricoRecordsView,
    ReportesReunionesView,
    ReportesSubcomisionesListView,
    ReportesSubcomisionView,
    ReportesT01View,
)
from expedientes.views.t01_adjuntos_views import (
    AdjuntoSolicitudT01DetailView,
    AdjuntoSolicitudT01ListCreateView,
)

app_name = "expedientes"

router = DefaultRouter()
router.register(r"eventos", EventoInstitucionalViewSet, basename="evento")
router.register(r"apercibimientos", RegistroApercibimientoViewSet, basename="apercibimiento")

urlpatterns = [
    # Libro mayor del socio y publicación oficial protegida (Spec 011)
    path("mis-expedientes/saldo/", MiSaldoView.as_view(), name="mis-expedientes-saldo"),
    path(
        "<int:expediente_id>/resolucion/publicada/",
        ResolucionPublicadaView.as_view(),
        name="resolucion-publicada",
    ),
    path(
        "<int:expediente_id>/resolucion/publicada/pdf/",
        ResolucionPublicadaPdfView.as_view(),
        name="resolucion-publicada-pdf",
    ),
    path(
        "<int:expediente_id>/resolucion/preview/",
        ResolucionPreviewView.as_view(),
        name="resolucion-preview",
    ),
    path("<int:expediente_id>/resolucion/", ResolucionView.as_view(), name="resolucion"),
    path(
        "<int:expediente_id>/resolucion/firmar/",
        ResolucionFirmarView.as_view(),
        name="expediente-resolucion-firmar",
    ),
    path(
        "<int:expediente_id>/resolucion/emitir/",
        ResolucionEmitirView.as_view(),
        name="resolucion-emitir",
    ),
    path(
        "<int:expediente_id>/enmendar/",
        EnmiendaResolucionView.as_view(),
        name="expediente-enmendar",
    ),
    # Reportes e Indicadores Institucionales (SCRUM-63)
    path("reportes/t01/", ReportesT01View.as_view(), name="reportes-t01"),
    path("reportes/reuniones/", ReportesReunionesView.as_view(), name="reportes-reuniones"),
    path(
        "reportes/subcomisiones/",
        ReportesSubcomisionesListView.as_view(),
        name="reportes-subcomisiones",
    ),
    path("reportes/subcomision/", ReportesSubcomisionView.as_view(), name="reportes-subcomision"),
    path(
        "reportes/historico-records/",
        ReportesHistoricoRecordsView.as_view(),
        name="reportes-historico-records",
    ),
    path(
        "<int:pk>/clasificacion/",
        ExpedienteClasificacionPatchView.as_view(),
        name="expediente-clasificacion-patch",
    ),
    path("calendario/feriados/", CalendarioFeriadosView.as_view(), name="calendario-feriados"),
    path(
        "calendario/calcular-plazo/", CalcularPlazoView.as_view(), name="calendario-calcular-plazo"
    ),
    path(
        "reglamentos/articulos/",
        ArticuloReglamentoListCreateView.as_view(),
        name="articulos-reglamento-list-create",
    ),
    path(
        "reglamentos/articulos/<int:pk>/",
        ArticuloReglamentoDetailView.as_view(),
        name="articulos-reglamento-detail",
    ),
    path("reglamentos/", ReglamentosVigentesView.as_view(), name="reglamentos-vigentes"),
    path("reportes/resumen/", ReportesResumenView.as_view(), name="reportes-resumen"),
    path(
        "reportes/exportar-csv/",
        ReportesExportCSVView.as_view(),
        name="reportes-exportar-csv",
    ),
    # Balance Cuatrimestral Art. 137 (SCRUM-124)
    path(
        "reportes/balance-cuatrimestral/",
        BalanceCuatrimestralView.as_view(),
        name="reportes-balance-cuatrimestral",
    ),
    path(
        "reportes/balance-cuatrimestral/pdf/",
        BalanceCuatrimestralPdfView.as_view(),
        name="reportes-balance-cuatrimestral-pdf",
    ),
    path(
        "reportes/balance-cuatrimestral/csv/",
        BalanceCuatrimestralCsvView.as_view(),
        name="reportes-balance-cuatrimestral-csv",
    ),
    # Jurisprudencia Histórica (SCRUM-125)
    path(
        "jurisprudencia/",
        JurisprudenciaListView.as_view(),
        name="jurisprudencia-list",
    ),
    path(
        "jurisprudencia/<int:expediente_id>/",
        JurisprudenciaDetailView.as_view(),
        name="jurisprudencia-detail",
    ),
    path(
        "jurisprudencia/<int:expediente_id>/pdf/",
        JurisprudenciaPdfView.as_view(),
        name="jurisprudencia-pdf",
    ),
    path(
        "parametros/plazo-apelacion/",
        PlazoApelacionView.as_view(),
        name="parametro-plazo-apelacion",
    ),
    path("<int:pk>/apelacion/", ApelacionT01View.as_view(), name="t01-apelacion"),
    path("<int:pk>/adecuaciones/", AdecuacionT01View.as_view(), name="t01-adecuaciones"),
    path("<int:pk>/t01/historial/", HistorialT01View.as_view(), name="t01-historial"),
    path("", SolicitudT01CreateView.as_view(), name="solicitud-create"),
    path("gestion/", ExpedienteCollectionView.as_view(), name="expedientes"),
    path("por-socio/", ExpedientesPorSocioView.as_view(), name="expedientes-por-socio"),
    path("mis-expedientes/", MisExpedientesView.as_view(), name="mis-expedientes"),
    path("mis-solicitudes/", MisSolicitudesT01View.as_view(), name="mis-solicitudes"),
    path("antecedentes/", AntecedenteT03View.as_view(), name="antecedente-t03"),
    path("<int:pk>/estado/", TransicionExpedienteView.as_view(), name="transicionar-expediente"),
    path("<int:pk>/descargo/", PresentarDescargoView.as_view(), name="presentar-descargo"),
    path(
        "<int:pk>/descargos/<int:descargo_id>/decisiones/",
        DecisionCausalView.as_view(),
        name="descargo-decisiones-causal",
    ),
    path(
        "<int:pk>/composicion/",
        ComposicionTribunalView.as_view(),
        name="composicion-tribunal",
    ),
    path(
        "<int:pk>/descargos/<int:descargo_id>/valoraciones-t03/",
        ValoracionT03View.as_view(),
        name="descargo-valoraciones-t03",
    ),
    path(
        "<int:pk>/descargo/versiones/",
        DescargoVersionesView.as_view(),
        name="descargo-versiones",
    ),
    path("<int:pk>/evidencia/", EvidenciaUploadView.as_view(), name="expediente-evidencia-upload"),
    path(
        "<int:pk>/evidencia/<uuid:evidencia_id>/",
        EvidenciaDownloadView.as_view(),
        name="expediente-evidencia-download",
    ),
    path(
        "<int:pk>/despachar-notificacion/",
        DispatchCaseOpeningView.as_view(),
        name="expediente-despachar-notificacion",
    ),
    path(
        "<int:pk>/notificaciones/",
        CaseNotificationAuditView.as_view(),
        name="expediente-notificaciones",
    ),
    path(
        "<int:pk>/involucrados/<int:socio_id>/excluir/",
        ExcluirInvolucradoView.as_view(),
        name="expediente-involucrado-excluir",
    ),
    path("<int:pk>/visor/", ExpedienteVisorView.as_view(), name="expediente-visor"),
    path("<int:pk>/", ExpedienteDetailView.as_view(), name="expediente-detail"),
    path("<uuid:pk>/", SolicitudT01DetailView.as_view(), name="solicitud-detail"),
    path("<uuid:pk>/emitir/", SolicitudT01EmitView.as_view(), name="solicitud-emit"),
    path(
        "<uuid:pk>/adjuntos/",
        AdjuntoSolicitudT01ListCreateView.as_view(),
        name="solicitud-adjuntos-list-create",
    ),
    path(
        "<uuid:pk>/adjuntos/<uuid:adjunto_id>/",
        AdjuntoSolicitudT01DetailView.as_view(),
        name="solicitud-adjuntos-detail",
    ),
    path("board/", BoardExpedientesView.as_view(), name="board"),
    path("<int:pk>/transicionar/", TransicionarExpedienteView.as_view(), name="transicionar"),
    path(
        "mis-convocatorias/",
        MisConvocatoriasView.as_view(),
        name="mis-convocatorias",
    ),
    path(
        "socios/<int:socio_id>/apercibimientos/",
        SocioApercibimientosView.as_view(),
        name="socio-apercibimientos",
    ),
    path("", include(router.urls)),
]
