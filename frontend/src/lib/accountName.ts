/** "Asha Roy" -> "Asha-Roy": the server takes letters, digits, - and _ only. */
export function accountName(typed: string): string {
  return typed.trim().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[^A-Za-z0-9_]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 32).replace(/-+$/, '');
}
