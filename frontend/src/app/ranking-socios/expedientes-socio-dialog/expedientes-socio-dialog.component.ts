import { Component, Inject, OnDestroy, OnInit } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { formatCaseNumber, humanizeEstado } from '../../utils/case-number.util';
import { ModalScrollLockService } from '../../services/modal-scroll-lock.service';

import {
  ExpedienteApiService,
  ExpedienteRankingDetalle
} from '../../services/expediente-api.service';

export interface ExpedientesSocioDialogData {
  numeroSocio: string;
  nombreSocio: string;
}

@Component({
  selector: 'app-expedientes-socio-dialog',
  templateUrl: './expedientes-socio-dialog.component.html',
  styleUrls: ['./expedientes-socio-dialog.component.scss']
})
export class ExpedientesSocioDialogComponent implements OnInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();
  expedientes: ExpedienteRankingDetalle[] = [];
  cargando = true;
  error: string | null = null;

  constructor(
    public dialogRef: MatDialogRef<ExpedientesSocioDialogComponent>,
    @Inject(MAT_DIALOG_DATA) public data: ExpedientesSocioDialogData,
    private expedienteApiService: ExpedienteApiService,
    private scrollLock: ModalScrollLockService
  ) {}

  ngOnInit(): void {
    this.scrollLock.lock();
    this.cargarExpedientes();
  }

  ngOnDestroy(): void {
    this.scrollLock.unlock();
    this.destroy$.next();
    this.destroy$.complete();
  }

  cargarExpedientes(): void {
    this.cargando = true;
    this.error = null;

    this.expedienteApiService.listarPorSocio(this.data.numeroSocio).pipe(takeUntil(this.destroy$)).subscribe({
      next: (expedientes) => {
        this.expedientes = expedientes;
        this.cargando = false;
      },
      error: () => {
        this.expedientes = [];
        this.cargando = false;
        this.error = 'No se pudieron cargar los expedientes del socio.';
      }
    });
  }

  cerrar(): void {
    this.dialogRef.close();
  }

  puntosNumero(expediente: ExpedienteRankingDetalle): number {
    return Number(expediente.puntos);
  }

  esLlamadoAtencion(expediente: ExpedienteRankingDetalle): boolean {
    const solicitado = expediente.puntaje_solicitado ?? expediente.puntajeSolicitado;
    if (solicitado === 'LLAMADO_ATENCION') return true;
    const pts = this.puntosNumero(expediente);
    return !Number.isNaN(pts) && (Math.abs(pts - (-0.25)) < 0.01 || Math.abs(pts - (-0.33)) < 0.01);
  }

  esFelicitacion(expediente: ExpedienteRankingDetalle): boolean {
    const solicitado = expediente.puntaje_solicitado ?? expediente.puntajeSolicitado;
    if (solicitado === 'FELICITACION') return true;
    const pts = this.puntosNumero(expediente);
    return !Number.isNaN(pts) && (Math.abs(pts - 0.25) < 0.01 || Math.abs(pts - 0.33) < 0.01);
  }

  formatCaseNumber(numero: string | null | undefined): string {
    return formatCaseNumber(numero);
  }

  humanizeEstado(estado: string | null | undefined): string {
    return humanizeEstado(estado);
  }
}
