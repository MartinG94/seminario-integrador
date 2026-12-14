import { sugerirHoraFin } from './hora-fin.util';

describe('sugerirHoraFin (F10, en hora argentina)', () => {
  it('usa la fecha del inicio con la hora actual cuando queda entre el inicio y ahora', () => {
    const inicio = new Date('2026-12-01T18:00:00-03:00');
    const ahora = new Date('2026-12-01T20:15:00-03:00');
    expect(sugerirHoraFin(inicio, ahora)).toEqual(new Date('2026-12-01T20:15:00-03:00'));
  });

  it('en un evento de un día anterior propone ahora y no una hora previa al inicio', () => {
    const inicio = new Date('2026-11-30T20:00:00-03:00');
    const ahora = new Date('2026-12-01T10:00:00-03:00');
    expect(sugerirHoraFin(inicio, ahora)).toEqual(ahora);
  });

  it('toma el día argentino del inicio aunque en UTC ya sea el siguiente', () => {
    const inicio = new Date('2026-12-04T22:00:00-03:00');
    const ahora = new Date('2026-12-04T23:40:00-03:00');
    expect(sugerirHoraFin(inicio, ahora)).toEqual(new Date('2026-12-04T23:40:00-03:00'));
  });

  it('devuelve ahora cuando el inicio es inválido', () => {
    const ahora = new Date('2026-12-01T10:00:00-03:00');
    expect(sugerirHoraFin(new Date('fecha inválida'), ahora)).toEqual(ahora);
  });
});
