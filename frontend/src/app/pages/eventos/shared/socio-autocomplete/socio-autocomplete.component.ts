import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  EventEmitter,
  Input,
  OnDestroy,
  OnInit,
  Output,
} from '@angular/core';
import { FormControl } from '@angular/forms';
import { MatAutocompleteSelectedEvent } from '@angular/material/autocomplete';
import { merge, of, Subject } from 'rxjs';
import { catchError, debounceTime, distinctUntilChanged, finalize, map, switchMap, takeUntil, tap } from 'rxjs/operators';
import { SocioBusquedaEventoDTO } from '../../../../models/evento.model';
import { EventoService } from '../../../../services/evento.service';
import { NotificationService, httpErrorMessage } from '../../../../services/notification.service';

@Component({
  selector: 'app-socio-autocomplete',
  template: `
    <mat-form-field appearance="outline" class="aveit-socio-autocomplete-field">
      <mat-label>{{ label }}</mat-label>
      <input
        type="text"
        matInput
        [formControl]="searchControl"
        [placeholder]="placeholder"
        [matAutocomplete]="auto"
        autocomplete="off"
      />
      <mat-hint *ngIf="buscando">Buscando socios…</mat-hint>
      <mat-hint *ngIf="!buscando && terminoConsultado && opciones.length === 0">
        No se encontraron socios habilitados para «{{ terminoConsultado }}».
      </mat-hint>
      <mat-autocomplete #auto="matAutocomplete" [displayWith]="displayFn" (optionSelected)="onSelect($event)">
        <mat-option *ngFor="let s of opciones; trackBy: trackById" [value]="s">
          <div class="aveit-socio-opt">
            <strong>{{ s.last_name }}, {{ s.first_name }}</strong>
            <span class="aveit-socio-opt__meta">
              Número de Socio: {{ s.numero_socio ?? '—' }} · {{ s.grupo || 'Sin grupo' }}<ng-container *ngIf="categoriaSocio(s.social_year) as cat"> · {{ cat }}</ng-container>
            </span>
          </div>
        </mat-option>
      </mat-autocomplete>
    </mat-form-field>
  `,
  styles: [`
    .aveit-socio-autocomplete-field {
      width: 100%;
    }
    .aveit-socio-opt {
      display: flex;
      flex-direction: column;
      line-height: 1.3;
      padding: 0.25rem 0;
    }
    .aveit-socio-opt__meta {
      font-size: 0.78rem;
      color: var(--color-text-secondary);
    }
  `],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SocioAutocompleteComponent implements OnInit, OnDestroy {
  @Input() label = 'Buscar socio';
  @Input() placeholder = 'Apellido, nombre o Número de Socio';
  @Input() excludedIds: ReadonlyArray<number> = [];
  @Input() clearOnSelect = true;

  @Output() socioSelected = new EventEmitter<SocioBusquedaEventoDTO>();

  readonly searchControl = new FormControl<string | SocioBusquedaEventoDTO>('', { nonNullable: true });
  readonly trackById = (_index: number, item: SocioBusquedaEventoDTO): number => item.id;

  opciones: SocioBusquedaEventoDTO[] = [];
  buscando = false;
  terminoConsultado = '';

  private readonly destroy$ = new Subject<void>();
  private readonly resetSearch$ = new Subject<void>();

  constructor(
    private readonly eventoService: EventoService,
    private readonly notifications: NotificationService,
    private readonly cdr: ChangeDetectorRef
  ) {}

  ngOnInit(): void {
    merge(
      this.searchControl.valueChanges.pipe(map((val) => ({ val, reset: false }))),
      this.resetSearch$.pipe(map(() => ({ val: '' as string | SocioBusquedaEventoDTO, reset: true })))
    )
      .pipe(
        distinctUntilChanged(
          (prev, curr) => !curr.reset && !prev.reset && prev.val === curr.val
        ),
        debounceTime(300),
        tap((entry) => {
          if (entry.reset) {
            this.buscando = false;
            this.terminoConsultado = '';
            this.opciones = [];
            this.cdr.markForCheck();
            return;
          }
          const term = typeof entry.val === 'string' ? entry.val.trim() : '';
          this.buscando = this.esTerminoConsultable(term);
          if (!this.buscando) {
            this.terminoConsultado = '';
            this.opciones = [];
          }
          this.cdr.markForCheck();
        }),
        switchMap((entry) => {
          if (entry.reset) {
            return of({ term: '', results: [] as SocioBusquedaEventoDTO[] });
          }
          const term = typeof entry.val === 'string' ? entry.val.trim() : '';
          if (!this.esTerminoConsultable(term)) {
            return of({ term: '', results: [] as SocioBusquedaEventoDTO[] });
          }
          return this.eventoService.buscarSocios(term).pipe(
            switchMap((res) => of({ term, results: res.results || [] })),
            catchError((err) => {
              this.notifications.error(httpErrorMessage(err, 'No se pudo buscar socios.'));
              return of({ term: '', results: [] as SocioBusquedaEventoDTO[] });
            }),
            finalize(() => {
              this.buscando = false;
              this.cdr.markForCheck();
            })
          );
        }),
        takeUntil(this.destroy$)
      )
      .subscribe(({ term, results }) => {
        const excluded = new Set(this.excludedIds);
        this.opciones = results.filter((s) => !excluded.has(s.id));
        this.terminoConsultado = term;
        this.buscando = false;
        this.cdr.markForCheck();
      });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  categoriaSocio(socialYear: number | null | undefined): string {
    if (socialYear == null) {
      return '';
    }
    if (socialYear >= 3 && socialYear <= 6) {
      return 'Activo';
    }
    if (socialYear >= 1 && socialYear <= 2) {
      return 'Pasivo';
    }
    return '';
  }

  readonly displayFn = (socio: string | SocioBusquedaEventoDTO | null): string => {
    if (!socio || typeof socio === 'string') {
      return socio || '';
    }
    return `${socio.last_name}, ${socio.first_name} (Número de Socio: ${socio.numero_socio ?? '—'})`;
  };

  onSelect(event: MatAutocompleteSelectedEvent): void {
    const selected = event.option.value as SocioBusquedaEventoDTO | undefined;
    if (!selected) {
      return;
    }
    this.socioSelected.emit(selected);
    if (this.clearOnSelect) {
      this.searchControl.setValue('', { emitEvent: false });
      this.resetSearch$.next();
      this.opciones = [];
      this.terminoConsultado = '';
      this.cdr.markForCheck();
    }
  }

  private esTerminoConsultable(term: string): boolean {
    return term.length >= 2 || /^\d+$/.test(term);
  }
}
