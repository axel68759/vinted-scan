import { resolveTheme } from "../theme/ThemeContext";
import { eventFields } from "./eventFields";
import { buildUrl } from "../api/client";
import { mockApi } from "../api/mock";

describe("thème", () => {
  test("?theme= l'emporte, puis le choix retenu, puis A", () => {
    expect(resolveTheme("?theme=c", "b")).toBe("c");
    expect(resolveTheme("", "b")).toBe("b");
    expect(resolveTheme("?theme=z", "nimporte")).toBe("a");
    expect(resolveTheme("", null)).toBe("a");
  });
});

describe("champs des événements Live", () => {
  test("libellés français, unités, statut en tête avec son ton", () => {
    const f = eventFields({ latency_ms: 1200, proxy: "p01-3fa2", status: 429, catalog_id: 1773, interval_s: 600 });
    expect(f.map((x) => x.label)).toEqual(["statut", "proxy", "latence", "catégorie", "intervalle"]);
    expect(f[0]).toMatchObject({ value: "429", tone: "warn" });
    expect(f[2].value.replace(/\s/g, " ")).toBe("1 200 ms");
    expect(f[3].value).toBe("#1773");
    expect(f[4].value).toBe("10 min 00 s");
  });
});

describe("client", () => {
  test("buildUrl omet les paramètres vides", () => {
    expect(buildUrl("items", { q: "", brand: undefined, min_price: 0, sort: "recent" })).toBe("/api/items?min_price=0&sort=recent");
    expect(buildUrl("overview")).toBe("/api/overview");
  });
});

describe("mock", () => {
  test("respecte les paramètres de /api/items (filtre, tri, pagination)", async () => {
    const page = await mockApi.items({ min_price: 1000, max_price: 2000, sort: "price_asc", limit: 20, offset: 0 });
    expect(page.items.length).toBeLessThanOrEqual(20);
    expect(page.total).toBeGreaterThanOrEqual(page.items.length);
    for (const it of page.items) {
      expect(it.price_cents).toBeGreaterThanOrEqual(1000);
      expect(it.price_cents).toBeLessThanOrEqual(2000);
    }
    const prices = page.items.map((i) => i.price_cents);
    expect(prices).toEqual([...prices].sort((a, b) => a - b));
  });
  test("bonnes affaires sous le seuil, triées par écart", async () => {
    const deals = await mockApi.deals({ max_ratio: 0.5 });
    expect(deals.length).toBeGreaterThan(0);
    for (const d of deals) expect(d.ratio).toBeLessThanOrEqual(0.5);
    const ratios = deals.map((d) => d.ratio);
    expect(ratios).toEqual([...ratios].sort((a, b) => a - b));
  });
});
