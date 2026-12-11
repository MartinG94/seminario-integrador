import { NgModule } from '@angular/core';
import { RouterModule } from '@angular/router';
import { CommonModule } from '@angular/common';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { A11yModule } from '@angular/cdk/a11y';
import { AdminLayoutRoutes } from './admin-layout.routing';
import { MisExpedientesComponent } from '../../mis-expedientes/mis-expedientes.component';
import { MisDocumentosComponent } from '../../mis-documentos/mis-documentos.component';
import { MisConvocatoriasComponent } from '../../mis-documentos/mis-convocatorias/mis-convocatorias.component';
import { ConvocatoriaDetalleDialogComponent } from '../../mis-documentos/mis-convocatorias/convocatoria-detalle-dialog.component';
import { ReglamentosComponent } from '../../reglamentos/reglamentos.component';
import { GestionarExpedientesComponent } from '../../gestionar-expedientes/gestionar-expedientes.component';
import { VisorExpedienteComponent } from '../../gestionar-expedientes/visor-expediente/visor-expediente.component';

import { ReportesComponent } from '../../reportes/reportes.component';
import { RankingSociosComponent } from '../../ranking-socios/ranking-socios.component';
import { SolicitarPuntosComponent } from '../../solicitar-puntos/solicitar-puntos.component';
import { EventosAsistenciaComponent } from '../../eventos-asistencia/eventos-asistencia.component';
import { MatButtonModule } from '@angular/material/button';
import { MatInputModule } from '@angular/material/input';
import { MatRippleModule } from '@angular/material/core';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatSelectModule } from '@angular/material/select';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { MatDialogModule } from '@angular/material/dialog';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatIconModule } from '@angular/material/icon';
import { MatPaginatorIntl, MatPaginatorModule } from '@angular/material/paginator';
import { SpanishPaginatorIntl } from '../../shared/spanish-paginator-intl';
import { SocioLegajoDialogComponent } from '../../ranking-socios/socio-legajo-dialog/socio-legajo-dialog.component';
import { ExpedientesSocioDialogComponent } from '../../ranking-socios/expedientes-socio-dialog/expedientes-socio-dialog.component';
import { SolicitudDetalleDialogComponent } from '../../solicitar-puntos/solicitud-detalle-dialog/solicitud-detalle-dialog.component';
import { CalendarioInstitucionalComponent } from '../../calendario-institucional/calendario-institucional.component';
import { AccesoDenegadoComponent } from '../../acceso-denegado/acceso-denegado.component';

import { AsistenciaEventoComponent } from '../../pages/eventos/asistencia-evento/asistencia-evento.component';
import { EventosListadoComponent } from '../../pages/eventos/eventos-listado/eventos-listado.component';
import { EventoWizardComponent } from '../../pages/eventos/evento-wizard/evento-wizard.component';
import { HoraFinDialogComponent } from '../../pages/eventos/dialogs/hora-fin-dialog/hora-fin-dialog.component';
import { ResumenCierreDialogComponent } from '../../pages/eventos/dialogs/resumen-cierre-dialog/resumen-cierre-dialog.component';
import { EventoImportarLectorComponent } from '../../pages/eventos/evento-importar-lector/evento-importar-lector.component';
import { ComponentsModule } from '../../components/components.module';
import { AdminParametrosComponent } from '../../pages/admin/parametros/admin-parametros.component';
import { EventoEstadoBadgeComponent } from '../../pages/eventos/shared/evento-estado-badge/evento-estado-badge.component';
import { ConfirmDialogComponent } from '../../pages/eventos/shared/confirm-dialog/confirm-dialog.component';
import { SocioAutocompleteComponent } from '../../pages/eventos/shared/socio-autocomplete/socio-autocomplete.component';
import { EventoDetalleComponent } from '../../pages/eventos/evento-detalle/evento-detalle.component';
import { EventoPlanillaComponent } from '../../pages/eventos/evento-planilla/evento-planilla.component';

@NgModule({
  imports: [
    CommonModule,
    RouterModule.forChild(AdminLayoutRoutes),
    FormsModule,
    ReactiveFormsModule,
    A11yModule,
    ComponentsModule,
    MatButtonModule,
    MatRippleModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    MatAutocompleteModule,
    MatTooltipModule,
    MatDialogModule,
    MatExpansionModule,
    MatIconModule,
    MatPaginatorModule,
  ],
  providers: [
    { provide: MatPaginatorIntl, useClass: SpanishPaginatorIntl },
  ],
  declarations: [
    MisExpedientesComponent,
    MisDocumentosComponent,
    MisConvocatoriasComponent,
    ConvocatoriaDetalleDialogComponent,
    ReglamentosComponent,
    GestionarExpedientesComponent,
    ReportesComponent,
    RankingSociosComponent,
    SocioLegajoDialogComponent,
    ExpedientesSocioDialogComponent,
    SolicitarPuntosComponent,
    SolicitudDetalleDialogComponent,
    EventosAsistenciaComponent,
    AsistenciaEventoComponent,
    EventosListadoComponent,
    EventoWizardComponent,
    HoraFinDialogComponent,
    ResumenCierreDialogComponent,
    EventoImportarLectorComponent,
    CalendarioInstitucionalComponent,
    VisorExpedienteComponent,
    AccesoDenegadoComponent,
    AdminParametrosComponent,
    EventoEstadoBadgeComponent,
    ConfirmDialogComponent,
    SocioAutocompleteComponent,
    EventoDetalleComponent,
    EventoPlanillaComponent,
  ]
})

export class AdminLayoutModule {}
