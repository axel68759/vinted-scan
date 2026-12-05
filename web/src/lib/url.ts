/**
 * Rend l'URL si elle est absolue et en http(s), sinon `null`.
 * Les URL viennent des données scrapées : on refuse `javascript:`, `data:`, les chemins relatifs, etc.
 */
export function safeHttpUrl(raw: unknown): string | null {
  if (typeof raw !== "string" || raw.trim() === "") return null;
  let u: URL;
  try {
    u = new URL(raw.trim());
  } catch {
    return null;
  }
  if (u.protocol !== "http:" && u.protocol !== "https:") return null;
  if (!u.hostname) return null;
  return u.href;
}
