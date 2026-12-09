/**
 * Hora institucional de A.V.E.I.T. (Córdoba, Argentina).
 *
 * El backend guarda y devuelve instantes en UTC. La interfaz los muestra y los interpreta
 * siempre en la zona institucional, sin depender de la zona configurada en el equipo del
 * usuario. Argentina no aplica horario de verano: el offset es -03:00 todo el año.
 */
export const ZONA_HORARIA_INSTITUCIONAL = 'America/Argentina/Buenos_Aires';
const OFFSET_INSTITUCIONAL = '-03:00';

type Instante = string | Date | null | undefined;

interface PartesFecha {
  year: string;
  month: string;
  day: string;
  hour: string;
  minute: string;
}

const formateador = new Intl.DateTimeFormat('es-AR', {
  timeZone: ZONA_HORARIA_INSTITUCIONAL,
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});

function aFecha(valor: Instante): Date | null {
  if (valor === null || valor === undefined || valor === '') {
    return null;
  }
  const fecha = valor instanceof Date ? valor : new Date(valor);
  return Number.isNaN(fecha.getTime()) ? null : fecha;
}

function partes(fecha: Date): PartesFecha {
  const resultado: Record<string, string> = {};
  for (const parte of formateador.formatToParts(fecha)) {
    resultado[parte.type] = parte.value;
  }
  return resultado as unknown as PartesFecha;
}

/** «dd/MM/yyyy» en hora institucional, o `vacio` si el valor falta o es inválido. */
export function fechaArt(valor: Instante, vacio = '—'): string {
  const fecha = aFecha(valor);
  if (!fecha) {
    return vacio;
  }
  const p = partes(fecha);
  return `${p.day}/${p.month}/${p.year}`;
}

/** «HH:mm» en hora institucional, o `vacio` si el valor falta o es inválido. */
export function horaArt(valor: Instante, vacio = '—'): string {
  const fecha = aFecha(valor);
  if (!fecha) {
    return vacio;
  }
  const p = partes(fecha);
  return `${p.hour}:${p.minute}`;
}

/** «dd/MM/yyyy HH:mm» en hora institucional, o `vacio` si el valor falta o es inválido. */
export function fechaHoraArt(valor: Instante, vacio = '—'): string {
  const fecha = aFecha(valor);
  return fecha ? `${fechaArt(fecha)} ${horaArt(fecha)}` : vacio;
}

/** Valores para inputs `type="date"` («yyyy-MM-dd») y `type="time"` («HH:mm») en hora institucional. */
export function partesInputArt(fecha: Date): { fecha: string; hora: string } {
  const p = partes(fecha);
  return { fecha: `${p.year}-${p.month}-${p.day}`, hora: `${p.hour}:${p.minute}` };
}

/** Instante que corresponde a una fecha («yyyy-MM-dd») y hora («HH:mm») ingresadas en hora institucional. */
export function instanteDesdeArt(fecha: string, hora: string): Date | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(fecha) || !/^\d{2}:\d{2}$/.test(hora)) {
    return null;
  }
  return aFecha(`${fecha}T${hora}:00${OFFSET_INSTITUCIONAL}`);
}

/** Indica si dos instantes caen el mismo día en hora institucional. */
export function mismoDiaArt(a: Date, b: Date): boolean {
  return partesInputArt(a).fecha === partesInputArt(b).fecha;
}
