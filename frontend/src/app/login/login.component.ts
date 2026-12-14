import { HttpErrorResponse } from '@angular/common/http';
import { Component, ElementRef, OnDestroy, OnInit, Optional, ViewChild } from '@angular/core';
import { FormBuilder, FormGroup, Validators } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';

import { AuthService } from '../services/auth.service';
import { NotificationService, httpErrorMessage } from '../services/notification.service';
import { TribunalDataService } from '../services/tribunal-data.service';

@Component({
  selector: 'app-login',
  templateUrl: './login.component.html',
  styleUrls: ['./login.component.scss']
})
export class LoginComponent implements OnInit, OnDestroy {
  @ViewChild('identifierInput') identifierInput?: ElementRef<HTMLInputElement>;
  private readonly destroy$ = new Subject<void>();
  formulario: FormGroup;
  enviando = false;
  reiniciandoDb = false;
  isDarkMode = false;

  cuentasDemo = [
    { numero_socio: '74907', rol: 'SOCIO', label: 'Socio', nombre: 'Lucas Gastiaburu' },
    { numero_socio: '409953', rol: 'AUTORIDAD_SC', label: 'Autoridad', nombre: 'Luis Urviola' },
    { numero_socio: '85194', rol: 'REVISORES', label: 'Revisor', rolDetalle: 'Revisores de Cuentas', nombre: 'Lucas Guillén' },
    { numero_socio: '87414', rol: 'CD', label: 'Comisión Directiva', nombre: 'Diego Sánchez' },
    { numero_socio: '408917', rol: 'TD', label: 'Tribunal de Disciplina', nombre: 'Nicolás Rosales' },
    { numero_socio: '403655', rol: 'ADMIN', label: 'Admin', nombre: 'Axel Villegas' },
  ];

  private volverA = '/mis-expedientes';

  constructor(
    private fb: FormBuilder,
    private auth: AuthService,
    private router: Router,
    private route: ActivatedRoute,
    private notifications: NotificationService,
    @Optional() private dataService?: TribunalDataService
  ) {
    this.formulario = this.fb.group({
      identifier: ['', Validators.required]
    });
  }

  ngOnInit(): void {
    if (this.dataService) {
      this.dataService.darkMode$
        .pipe(takeUntil(this.destroy$))
        .subscribe(isDark => this.isDarkMode = isDark);
    } else {
      this.isDarkMode = document.body.classList.contains('dark-edition');
    }

    const params = this.route.snapshot.queryParams;
    if (params['expirada'] === '1' && !this.auth.isAuthenticated()) {
      this.notifications.warning('Tu sesión expiró. Volvé a iniciar sesión para continuar.');
    }
    if (params['volverA']) {
      this.volverA = params['volverA'];
    }
    if (this.auth.isAuthenticated()) {
      this.router.navigateByUrl(this.volverA);
    }
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  toggleTheme(): void {
    if (this.dataService) {
      this.dataService.toggleDarkMode();
      return;
    }
    this.isDarkMode = !this.isDarkMode;
    document.body.classList.toggle('dark-edition', this.isDarkMode);
    document.documentElement.classList.toggle('dark', this.isDarkMode);
    localStorage.setItem('aveit_dark_mode', String(this.isDarkMode));
  }

  seleccionarDemo(numeroSocio: string): void {
    this.formulario.patchValue({ identifier: numeroSocio });
    this.ingresar();
  }

  reiniciarBaseDatos(): void {
    if (this.reiniciandoDb) { return; }
    this.reiniciandoDb = true;
    this.auth.resetDemoDatabase().subscribe({
      next: res => {
        this.reiniciandoDb = false;
        this.notifications.success(
          res?.detail || 'Base de datos restaurada al snapshot inicial de Regularidad.'
        );
      },
      error: (error: HttpErrorResponse) => {
        this.reiniciandoDb = false;
        const detail = error?.error?.detail;
        this.notifications.error(
          typeof detail === 'string' && detail.trim()
            ? detail
            : 'No pudimos restaurar la base de datos. Intentá nuevamente en unos instantes.'
        );
      }
    });
  }

  ingresar(): void {
    if (this.enviando) { return; }
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      this.identifierInput?.nativeElement?.focus();
      this.notifications.error('Ingresá tu Número de Socio.');
      return;
    }

    this.enviando = true;

    const { identifier } = this.formulario.value;
    this.auth.login(identifier).subscribe({
      next: () => {
        this.enviando = false;
        this.router.navigateByUrl(this.volverA);
      },
      error: (error: HttpErrorResponse) => {
        this.enviando = false;
        const fallback =
          error.status === 401
            ? 'Número de Socio no encontrado o cuenta no habilitada.'
            : error.status === 403
              ? 'Tu cuenta no tiene permisos para iniciar sesión.'
              : error.status >= 400 && error.status < 500
                ? 'No pudimos validar tus datos. Verificá tu Número de Socio.'
                : 'No pudimos conectar con el servidor. Intentá nuevamente en unos instantes.';
        this.notifications.error(httpErrorMessage(error, fallback));
      }
    });
  }
}
