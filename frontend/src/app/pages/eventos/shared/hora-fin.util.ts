import { instanteDesdeArt, partesInputArt } from '../../../utils/hora-institucional.util';

/**
 * Hora de fin sugerida para un evento sin fin registrado (F10).
 *
 * Propone la fecha del inicio con la hora actual (en hora argentina) cuando ese valor queda entre el inicio y
 * ahora. En eventos de días anteriores ese valor caería antes del inicio, así que se
 * propone el momento actual.
 */
export function sugerirHoraFin(inicio: Date, ahora: Date): Date {
  if (Number.isNaN(inicio.getTime())) {
    return ahora;
  }
  const candidato = instanteDesdeArt(partesInputArt(inicio).fecha, partesInputArt(ahora).hora);
  if (candidato && candidato > inicio && candidato <= ahora) {
    return candidato;
  }
  return ahora;
}
