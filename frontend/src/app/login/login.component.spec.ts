import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ReactiveFormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { of, throwError } from 'rxjs';
import { AuthService } from '../services/auth.service';
import { NotificationService } from '../services/notification.service';
import { LoginComponent } from './login.component';

describe('LoginComponent feedback', () => {
  let fixture: ComponentFixture<LoginComponent>;
  let component: LoginComponent;
  let auth: jasmine.SpyObj<AuthService>;
  let notifications: jasmine.SpyObj<NotificationService>;
  beforeEach(async () => {
    auth = jasmine.createSpyObj('AuthService', ['isAuthenticated', 'login']);
    auth.isAuthenticated.and.returnValue(false);
    notifications = jasmine.createSpyObj('NotificationService', ['error', 'warning', 'success']);
    await TestBed.configureTestingModule({
      imports: [ReactiveFormsModule], declarations: [LoginComponent],
      providers: [
        { provide: AuthService, useValue: auth },
        { provide: NotificationService, useValue: notifications },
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
});
