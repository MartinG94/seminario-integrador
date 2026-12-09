import {
  fechaArt,
  fechaHoraArt,
  horaArt,
  instanteDesdeArt,
  mismoDiaArt,
  partesInputArt,
} from './hora-institucional.util';

describe('hora institucional (ART), independiente de la zona del equipo', () => {
  // 22:30 ART del 04/12/2026 = 01:30 UTC del 05/12/2026.
  const instante = '2026-12-05T01:30:00Z';

  it('muestra fecha y hora en ART aunque en UTC ya sea el día siguiente', () => {
    expect(fechaArt(instante)).toBe('04/12/2026');
    expect(horaArt(instante)).toBe('22:30');
    expect(fechaHoraArt(instante)).toBe('04/12/2026 22:30');
    expect(partesInputArt(new Date(instante))).toEqual({ fecha: '2026-12-04', hora: '22:30' });
  });

  it('interpreta lo ingresado como hora argentina', () => {
    expect(instanteDesdeArt('2026-12-04', '22:30')?.toISOString()).toBe('2026-12-05T01:30:00.000Z');
    expect(instanteDesdeArt('2026-12-04', '')).toBeNull();
    expect(instanteDesdeArt('04/12/2026', '22:30')).toBeNull();
  });

  it('compara días en ART y devuelve el texto vacío ante valores faltantes o inválidos', () => {
    expect(mismoDiaArt(new Date('2026-12-05T01:30:00Z'), new Date('2026-12-04T12:00:00Z'))).toBeTrue();
    expect(mismoDiaArt(new Date('2026-12-05T03:30:00Z'), new Date('2026-12-04T12:00:00Z'))).toBeFalse();
    expect(fechaArt(null)).toBe('—');
    expect(horaArt('no-es-fecha', 'Sin definir')).toBe('Sin definir');
  });
});
