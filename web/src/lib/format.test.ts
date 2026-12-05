import { formatCents, formatDuration, formatGap, formatInt, formatPct, formatRelative } from "./format";

// Intl fr-FR sépare les milliers et l'euro par des espaces insécables (fines ou non) :
// on les normalise pour garder des attentes lisibles.
const n = (s: string) => s.replace(new RegExp("[\\u00a0\\u202f]", "g"), " ");

describe("formatCents", () => {
  test("centimes vers euros à deux décimales, virgule française", () => {
    expect(n(formatCents(1300))).toBe("13,00 €");
    expect(n(formatCents(1435))).toBe("14,35 €");
    expect(n(formatCents(5))).toBe("0,05 €");
    expect(n(formatCents(0))).toBe("0,00 €");
  });
  test("milliers séparés", () => {
    expect(n(formatCents(123456789))).toBe("1 234 567,89 €");
  });
  test("arrondi à l'euro", () => {
    expect(n(formatCents(1250, { round: true }))).toBe("13 €");
    expect(n(formatCents(1249, { round: true }))).toBe("12 €");
  });
  test("valeur absente ou invalide", () => {
    expect(formatCents(null)).toBe("—");
    expect(formatCents(undefined)).toBe("—");
    expect(formatCents(Number.NaN)).toBe("—");
  });
  test("propriété : ne perd jamais un centime (aller-retour)", () => {
    for (let c = 0; c < 20000; c += 37) {
      const back = Math.round(Number(n(formatCents(c)).replace(" €", "").replace(/ /g, "").replace(",", ".")) * 100);
      expect(back).toBe(c);
    }
  });
});

describe("autres formats", () => {
  test("entiers et pourcentages", () => {
    expect(n(formatInt(182340))).toBe("182 340");
    expect(n(formatPct(0.031))).toBe("3,1 %");
    expect(n(formatPct(1, 0))).toBe("100 %");
  });
  test("écart à la médiane", () => {
    expect(formatGap(0.33)).toBe("−67 %");
    expect(formatGap(1)).toBe("0 %");
    expect(formatGap(1.2)).toBe("+20 %");
  });
  test("durées", () => {
    expect(formatDuration(45)).toBe("45 s");
    expect(formatDuration(245)).toBe("4 min 05 s");
    expect(formatDuration(7800)).toBe("2 h 10 min");
    expect(formatDuration(3 * 86400 + 4 * 3600)).toBe("3 j 4 h");
    expect(formatDuration(-5)).toBe("0 s");
  });
  test("temps relatif", () => {
    const now = Date.parse("2026-12-05T16:10:00Z");
    expect(formatRelative("2026-12-05T16:09:48Z", now)).toBe("il y a 12 s");
    expect(formatRelative("2026-12-05T16:14:05Z", now)).toBe("dans 4 min 05 s");
    expect(formatRelative(null, now)).toBe("jamais");
  });
});
