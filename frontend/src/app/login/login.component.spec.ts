import { HttpClientTestingModule } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ReactiveFormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { BehaviorSubject, of, throwError } from 'rxjs';
import { AuthService } from '../services/auth.service';
import { NotificationService } from '../services/notification.service';
import { TribunalDataService } from '../services/tribunal-data.service';
import { LoginComponent } from './login.component';

describe('LoginComponent feedback', () => {
  let fixture: ComponentFixture<LoginComponent>;
  let component: LoginComponent;
  let auth: jasmine.SpyObj<AuthService>;
  let notifications: jasmine.SpyObj<NotificationService>;
  let darkMode$: BehaviorSubject<boolean>;
  beforeEach(async () => {
    auth = jasmine.createSpyObj('AuthService', ['isAuthenticated', 'login', 'resetDemoDatabase']);
    auth.isAuthenticated.and.returnValue(false);
    notifications = jasmine.createSpyObj('NotificationService', ['error', 'warning', 'success']);
    darkMode$ = new BehaviorSubject<boolean>(false);
    const dataServiceStub = {
      darkMode$: darkMode$.asObservable(),
      toggleDarkMode: () => darkMode$.next(!darkMode$.value)
    };
    await TestBed.configureTestingModule({
      imports: [HttpClientTestingModule, ReactiveFormsModule], declarations: [LoginComponent],
      providers: [
        { provide: AuthService, useValue: auth },
        { provide: NotificationService, useValue: notifications },
        { provide: TribunalDataService, useValue: dataServiceStub },
        { provide: ActivatedRoute, useValue: { snapshot: { queryParams: { expirada: '1' } } } },
        { provide: Router, useValue: jasmine.createSpyObj('Router', ['navigateByUrl']) }
      ]
    }).compileComponents();
    fixture = TestBed.createComponent(LoginComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('anuncia sesión expirada mediante una notificación sin aviso dentro del formulario', () => {
    expect(notifications.warning).toHaveBeenCalledOnceWith('Tu sesión expiró. Volvé a iniciar sesión para continuar.');
    expect(fixture.nativeElement.textContent).not.toContain('Tu sesión expiró');
  });
  it('notifica validación al enviar, mueve foco a #identifier y conserva el campo marcado como inválido', () => {
    const input = fixture.nativeElement.querySelector('#identifier') as HTMLInputElement;
    spyOn(input, 'focus');
    component.ingresar();
    fixture.detectChanges();
    expect(notifications.error).toHaveBeenCalledWith('Ingresá tu Número de Socio.');
    expect(auth.login).not.toHaveBeenCalled();
    expect(input.focus).toHaveBeenCalled();
    expect(input.getAttribute('aria-invalid')).toBe('true');
    expect(fixture.nativeElement.querySelector('[role="alert"]')).toBeNull();
  });
  it('notifica credenciales incorrectas y permite reintentar', () => {
    auth.login.and.returnValue(throwError(() => ({ status: 401 })));
    component.formulario.patchValue({ identifier: 'incorrecto' });
    component.ingresar();
    expect(notifications.error).toHaveBeenCalledOnceWith('Número de Socio no encontrado o cuenta no habilitada.');
    expect(component.enviando).toBeFalse();
    auth.login.and.returnValue(of({} as any));
    component.ingresar();
    expect(TestBed.inject(Router).navigateByUrl).toHaveBeenCalledWith('/mis-expedientes');
  });
  it('distingue error 403 con detalle o mensaje por defecto', () => {
    auth.login.and.returnValue(throwError(() => ({ status: 403, error: { detail: 'Cuenta suspendida.' } })));
    component.formulario.patchValue({ identifier: '74907' });
    component.ingresar();
    expect(notifications.error).toHaveBeenCalledWith('Cuenta suspendida.');

    auth.login.and.returnValue(throwError(() => ({ status: 403 })));
    component.ingresar();
    expect(notifications.error).toHaveBeenCalledWith('Tu cuenta no tiene permisos para iniciar sesión.');
  });
  it('permite iniciar sesión desde los 6 chips demo con etiquetas institucionales', () => {
    auth.login.and.returnValue(of({} as any));
    const chips: NodeListOf<HTMLButtonElement> = fixture.nativeElement.querySelectorAll('.btn-demo-chip');
    expect(chips.length).toBe(6);
    expect(chips[1].textContent).toContain('Autoridad');
    expect(chips[2].textContent).toContain('Revisor');
    expect(chips[2].getAttribute('aria-label')).toContain('Revisores de Cuentas');
    expect(chips[2].getAttribute('aria-label')).toContain('Lucas Guillén');
    chips[0].click();
    expect(auth.login).toHaveBeenCalledWith('74907');
  });

  it('restaura la base de datos al snapshot de Regularidad desde .btn-reset-demo y notifica éxito o error', () => {
    auth.resetDemoDatabase.and.returnValue(of({
      detail: 'Base de datos restaurada al snapshot inicial de Regularidad.',
      expedientes: ['EXP-0001/2026', 'EXP-0002/2026']
    }));

    const resetBtn: HTMLButtonElement | null = fixture.nativeElement.querySelector('.btn-reset-demo');
    expect(resetBtn).toBeTruthy();
    expect(resetBtn?.textContent).toContain('Restaurar base de datos (Snapshot Regularidad)');
    expect(resetBtn?.getAttribute('title')).toContain('snapshot de Regularidad');

    resetBtn?.click();
    fixture.detectChanges();

    expect(auth.resetDemoDatabase).toHaveBeenCalledTimes(1);
    expect(notifications.success).toHaveBeenCalledWith(
      'Base de datos restaurada al snapshot inicial de Regularidad.'
    );
    expect(component.reiniciandoDb).toBeFalse();

    auth.resetDemoDatabase.and.returnValue(throwError(() => ({
      status: 403,
      error: { detail: 'Esta acción solo está disponible en modo desarrollo.' }
    })));
    resetBtn?.click();
    fixture.detectChanges();

    expect(notifications.error).toHaveBeenCalledWith(
      'Esta acción solo está disponible en modo desarrollo.'
    );
    expect(component.reiniciandoDb).toBeFalse();
  });

  it('permite alternar entre modo claro y oscuro desde el botón de tema del login', () => {
    const themeBtn = fixture.nativeElement.querySelector('.aveit-login__theme-btn') as HTMLButtonElement | null;
    expect(themeBtn).toBeTruthy();
    const initial = component.isDarkMode;
    themeBtn?.click();
    fixture.detectChanges();
    expect(component.isDarkMode).toBe(!initial);
    themeBtn?.click();
    fixture.detectChanges();
    expect(component.isDarkMode).toBe(initial);
  });
});
