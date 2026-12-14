import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { EventosAsistenciaComponent } from './eventos-asistencia.component';

describe('EventosAsistenciaComponent', () => {
  let component: EventosAsistenciaComponent;
  let fixture: ComponentFixture<EventosAsistenciaComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      declarations: [EventosAsistenciaComponent],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();

    fixture = TestBed.createComponent(EventosAsistenciaComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('renderiza limpiamente el contenedor app-asistencia-evento sin mocks ni lógica legacy', () => {
    expect(component).toBeTruthy();
    const root: HTMLElement = fixture.nativeElement;
    expect(root.querySelector('app-asistencia-evento')).toBeTruthy();
    expect(component.canDeactivate()).toBeTrue();
  });
});
