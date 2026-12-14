/**
 * Formatea una categoría estatutaria interna o legacy ('ACTIVO'/'ACTIVE'/'Pasivo', etc.)
 * a las etiquetas visibles oficiales vigentes: 'Senior' (3.º-6.º) y 'Junior' (1.º-2.º).
 */
export function formatCategoriaLabel(value: string | null | undefined, fallback = ''): string {
  if (!value) {
    return fallback;
  }
  const normalized = value.trim().toUpperCase();
  if (
    normalized === 'ACTIVO' ||
    normalized === 'ACTIVE' ||
    normalized === 'SOCIO ACTIVO' ||
    normalized === 'SENIOR' ||
    normalized === 'SOCIO SENIOR'
  ) {
    return 'Senior';
  }
  if (
    normalized === 'PASIVO' ||
    normalized === 'PASSIVE' ||
    normalized === 'SOCIO PASIVO' ||
    normalized === 'JUNIOR' ||
    normalized === 'SOCIO JUNIOR'
  ) {
    return 'Junior';
  }
  return value;
}
