import { NgModule } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import { A11yModule } from '@angular/cdk/a11y';

import { FormsModule } from '@angular/forms';

import { FooterComponent } from './footer/footer.component';
import { NavbarComponent } from './navbar/navbar.component';
import { SidebarComponent } from './sidebar/sidebar.component';
import { TablaReglamentosComponent } from './tabla-reglamentos/tabla-reglamentos.component';
import { TablaExpedientesReferenciadosComponent } from './tabla-expedientes-referenciados/tabla-expedientes-referenciados.component';
import { ModalSelectorExpedientesComponent } from './modal-selector-expedientes/modal-selector-expedientes.component';
import { ModalSelectorReglamentosComponent } from './modal-selector-reglamentos/modal-selector-reglamentos.component';
import { StopScrollPropagationDirective } from './stop-scroll-propagation.directive';

@NgModule({
  imports: [
    CommonModule,
    RouterModule,
    FormsModule,
    A11yModule,
  ],
  declarations: [
    FooterComponent,
    NavbarComponent,
    SidebarComponent,
    TablaReglamentosComponent,
    TablaExpedientesReferenciadosComponent,
    ModalSelectorExpedientesComponent,
    ModalSelectorReglamentosComponent,
    StopScrollPropagationDirective
  ],
  exports: [
    FooterComponent,
    NavbarComponent,
    SidebarComponent,
    TablaReglamentosComponent,
    TablaExpedientesReferenciadosComponent,
    ModalSelectorExpedientesComponent,
    ModalSelectorReglamentosComponent,
    StopScrollPropagationDirective
  ]
})
export class ComponentsModule { }
