import { Component, Inject, OnDestroy, OnInit } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { SocioApiService, SocioLegajoDTO } from '../../services/socio-api.service';
import { NotificationService } from '../../services/notification.service';
import { formatCategoriaLabel } from '../../utils/categoria-label.util';

const ROLE_LABELS: Record<string, string> = {
  TD: 'Tribunal de Disciplina',
  TRIBUNAL: 'Tribunal de Disciplina',
  CD: 'Comisión Directiva',
  ADMIN: 'Administrador',
  ADMINISTRADOR: 'Administrador',
  SOCIO: 'Socio',
};

export interface SocioLegajoDialogData {
  socioId: number | string;
  nombreSocio?: string;
  saldo?: number;
}

@Component({
  selector: 'app-socio-legajo-dialog',
  templateUrl: './socio-legajo-dialog.component.html',
  styleUrls: ['./socio-legajo-dialog.component.scss']
})
export class SocioLegajoDialogComponent implements OnInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();
  cargando = true;
  errorHttp: string | null = null;
  legajo: SocioLegajoDTO | null = null;

  get saldoPuntos(): number {
    if (this.data && this.data.saldo !== undefined && this.data.saldo !== null) {
      return this.data.saldo;
    }
    return this.legajo?.points_balance ?? 0.0;
  }


  constructor(
    public dialogRef: MatDialogRef<SocioLegajoDialogComponent>,
    @Inject(MAT_DIALOG_DATA) public data: SocioLegajoDialogData,
    private socioApiService: SocioApiService,
    private notifications: NotificationService
  ) {}

  ngOnInit(): void {
    this.cargarLegajo();
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  cargarLegajo(): void {
    this.cargando = true;
    this.errorHttp = null;

    this.socioApiService
      .getLegajo(this.data.socioId)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
      next: (res) => {
        this.legajo = res;
        this.cargando = false;
      },
      error: (err) => {
        this.cargando = false;
        if (err.status === 403) {
          this.errorHttp = 'No posee autorización para consultar este legajo.';
        } else if (err.status === 404) {
          this.errorHttp = 'El socio solicitado no fue encontrado en el padrón.';
        } else {
          this.errorHttp = 'Ocurrió un error al cargar la información del legajo. Verifique la conexión.';
        }
        this.notifications.error(this.errorHttp);
      }
    });
  }

  cerrar(): void {
    this.dialogRef.close();
  }

  getBadgeClase(category: string): string {
    return category === 'ACTIVE' ? 'badge-mat-primary' : 'badge-mat-info';
  }

  getEstadoClase(isEnabled: boolean): string {
    return isEnabled ? 'badge-mat-success' : 'badge-mat-danger';
  }

  formatCategoria(value?: string | null): string {
    return formatCategoriaLabel(value);
  }

  formatRole(role?: string | null): string {
    const key = String(role || '').trim().toUpperCase();
    return ROLE_LABELS[key] || (role ? role : 'Socio');
  }
}
