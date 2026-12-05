// Données factices qui respectent exactement les formes de docs/api.md.
// Déterministes (graine fixe) pour que les captures soient comparables d'un thème à l'autre.
import type {
  Api,
  CatalogNode,
  Coverage,
  CoverageCatalog,
  Deal,
  Item,
  ItemsQuery,
  LogEvent,
  LogLevel,
  Market,
  MetricBucket,
  Overview,
  ProxyHealth,
} from "./types";

function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const pick = <T,>(r: () => number, xs: readonly T[]): T => xs[Math.floor(r() * xs.length)];
const iso = (ms: number) => new Date(ms).toISOString();

const T0 = Date.now();
const MIN = 60_000;
const HOUR = 60 * MIN;

// --- Arbre des catégories -------------------------------------------------------------------
const TREE: Record<string, Record<string, string[]>> = {
  Femmes: {
    Vêtements: ["Manteaux et vestes", "Robes", "Jeans", "Pulls et sweats", "Tops et t-shirts", "Jupes"],
    Chaussures: ["Baskets", "Bottes", "Sandales", "Escarpins"],
    Sacs: ["Sacs à main", "Sacs à dos", "Pochettes"],
  },
  Hommes: {
    Vêtements: ["Manteaux et vestes", "Jeans", "Sweats à capuche", "T-shirts", "Chemises"],
    Chaussures: ["Baskets", "Chaussures de ville", "Bottes"],
    Accessoires: ["Montres", "Casquettes", "Ceintures"],
  },
  Enfants: {
    Filles: ["Robes", "Manteaux", "Chaussures"],
    Garçons: ["Sweats", "Pantalons", "Chaussures"],
  },
  Maison: {
    Décoration: ["Bougies", "Cadres", "Vases"],
    Cuisine: ["Vaisselle", "Ustensiles"],
  },
};

function buildCatalogs(): CatalogNode[] {
  const out: CatalogNode[] = [];
  let id = 1000;
  for (const [l1, sub] of Object.entries(TREE)) {
    const id1 = id++;
    out.push({ id: id1, parent_id: null, title: l1, path: l1, depth: 0, is_leaf: false });
    for (const [l2, leaves] of Object.entries(sub)) {
      const id2 = id++;
      out.push({ id: id2, parent_id: id1, title: l2, path: `${l1} > ${l2}`, depth: 1, is_leaf: false });
      for (const l3 of leaves) {
        out.push({ id: id++, parent_id: id2, title: l3, path: `${l1} > ${l2} > ${l3}`, depth: 2, is_leaf: true });
      }
    }
  }
  return out;
}
const CATALOGS = buildCatalogs();
const LEAVES = CATALOGS.filter((c) => c.is_leaf);

const BRANDS = ["Nike", "Zara", "Adidas", "H&M", "Levi's", "Sézane", "Jacadi", "Ralph Lauren", "The North Face", "Kiabi", "Mango", "Petit Bateau", "Carhartt", "New Balance", "Sans marque"] as const;
const CONDITIONS = ["Neuf avec étiquette", "Neuf sans étiquette", "Très bon état", "Bon état", "Satisfaisant"] as const;
const SIZES = ["XS", "S", "M", "L", "XL", "38", "40", "42", "Taille unique"] as const;
// Article type (titre et photo factice) selon la catégorie feuille.
const KINDS_BY_LEAF: [RegExp, string[], number][] = [
  [/Manteaux|Capes|vestes/i, ["Doudoune", "Veste en jean", "Trench", "Parka", "Blouson"], 6],
  [/Robes|Jupes/i, ["Robe midi", "Robe fleurie", "Robe pull", "Jupe plissée"], 2],
  [/Jeans|Pantalons/i, ["Jean droit", "Jean slim", "Jean mom", "Pantalon cargo"], 5],
  [/Baskets|Bottes|Sandales|Escarpins|Chaussures/i, ["Baskets", "Sneakers", "Bottines", "Mocassins"], 4],
  [/Sacs|Pochettes|Ceintures|Casquettes|Montres/i, ["Sac cabas", "Sac bandoulière", "Pochette", "Accessoire"], 3],
  [/Sweats|Pulls|T-shirts|Tops|Chemises/i, ["Sweat", "Pull en laine", "T-shirt", "Chemise", "Hoodie"], 1],
];
function kindOf(leafTitle: string): { nouns: string[]; photo: number } {
  for (const [re, nouns, photo] of KINDS_BY_LEAF) if (re.test(leafTitle)) return { nouns, photo };
  return { nouns: ["Lot", "Objet déco", "Pièce vintage"], photo: 3 };
}

function photoUrl(n: number): string {
  const origin = typeof window !== "undefined" ? window.location.origin : "http://localhost";
  return `${origin}/mock/photo-${n}.svg`;
}

/** Tirage pondéré façon Zipf : les premiers éléments sortent bien plus souvent (marché réaliste). */
function pickZipf<T>(r: () => number, xs: readonly T[], s = 0.9): T {
  const weights = xs.map((_, i) => 1 / (i + 1) ** s);
  let x = r() * weights.reduce((a, b) => a + b, 0);
  for (let i = 0; i < xs.length; i++) {
    x -= weights[i];
    if (x <= 0) return xs[i];
  }
  return xs[xs.length - 1];
}
const LEAVES_SHUFFLED = (() => {
  const r = rng(13);
  return [...LEAVES].sort(() => r() - 0.5);
})();

/** Les données factices ont toujours marque, état, catégorie… (la vraie API peut rendre null). */
type MockItem = Item & {
  brand: string;
  size: string;
  condition: string;
  catalog_id: number;
  catalog_path: string;
  photo_url: string;
};

function buildItems(): MockItem[] {
  const r = rng(42);
  const items: MockItem[] = [];
  for (let i = 0; i < 2400; i++) {
    const cat = pickZipf(r, LEAVES_SHUFFLED, 0.7);
    const brand = pickZipf(r, BRANDS, 0.8);
    const { nouns, photo } = kindOf(cat.title);
    const price = Math.round((3 + r() ** 2.2 * 140) * 100 / 50) * 50;
    const first = T0 - Math.floor(r() * 7 * 24 * HOUR);
    const id = 11_097_000_000 + i * 137;
    items.push({
      id,
      title: `${pick(r, nouns)} ${brand}`,
      price_cents: price,
      total_price_cents: price + 70 + Math.round(price * 0.05),
      brand,
      size: pick(r, SIZES),
      condition: pick(r, CONDITIONS),
      catalog_id: cat.id,
      catalog_path: cat.path,
      url: `https://www.vinted.fr/items/${id}`,
      photo_url: photoUrl(photo),
      favourite_count: Math.floor(r() ** 3 * 60),
      first_seen_at: iso(first),
      last_seen_at: iso(Math.min(T0, first + Math.floor(r() * 12 * HOUR))),
    });
  }
  return items;
}
let ITEMS: MockItem[] | null = null;
const items = () => (ITEMS ??= buildItems());

// --- Proxies ---------------------------------------------------------------------------------
function buildProxies(): ProxyHealth[] {
  const r = rng(7);
  return Array.from({ length: 10 }, (_, i) => {
    const cooling = i === 3 || i === 8;
    const weak = i === 6;
    const req1h = 600 + Math.floor(r() * 400);
    const success = cooling ? 0.71 + r() * 0.1 : weak ? 0.86 : 0.95 + r() * 0.045;
    const total = 8000 + Math.floor(r() * 6000);
    const hex = Math.floor(r() * 0xffff).toString(16).padStart(4, "0");
    return {
      proxy: `p${String(i + 1).padStart(2, "0")}-${hex}`,
      healthy: !cooling,
      score: cooling ? 0.31 + r() * 0.1 : weak ? 0.62 : 0.9 + r() * 0.09,
      interval_s: cooling ? 6 : weak ? 3.2 : 1.1 + r() * 0.6,
      cooldown_until: cooling ? iso(T0 + (i === 3 ? 4 : 11) * MIN + 17_000) : null,
      consecutive_failures: cooling ? 3 + (i % 3) : weak ? 1 : 0,
      last_status: cooling ? (i === 3 ? "http_429" : "http_403") : "ok",
      last_used_at: iso(T0 - Math.floor(r() * 20_000)),
      requests_total: total,
      ok_total: Math.floor(total * (0.96 + r() * 0.03)),
      requests_1h: req1h,
      success_rate_1h: success,
      latency_ms_avg_1h: 110 + Math.floor(r() * 140),
    };
  });
}
const PROXIES = buildProxies();

// --- Métriques -------------------------------------------------------------------------------
function buildMetrics(windowMs: number, bucketMin: number): MetricBucket[] {
  const r = rng(99 + bucketMin);
  const n = Math.max(1, Math.floor(windowMs / (bucketMin * MIN)));
  const end = Math.floor(T0 / (bucketMin * MIN)) * bucketMin * MIN;
  return Array.from({ length: n }, (_, i) => {
    const t = end - (n - 1 - i) * bucketMin * MIN;
    const hour = new Date(t).getHours() + new Date(t).getMinutes() / 60;
    // Activité de Vinted : creux la nuit, pic en soirée.
    const wave = 0.55 + 0.45 * Math.sin(((hour - 9) / 24) * 2 * Math.PI);
    const requests = Math.round(bucketMin * 42 * (0.8 + 0.2 * r()) * (0.85 + 0.15 * wave));
    const burst = r() < 0.06;
    const h429 = Math.round(requests * (burst ? 0.09 : 0.012 * r()));
    const h403 = Math.round(requests * (burst ? 0.02 : 0.003 * r()));
    const other = Math.round(requests * 0.002 * r());
    const net = Math.round(requests * 0.006 * r());
    return {
      t: iso(t),
      requests,
      ok: requests - h429 - h403 - other - net,
      http_429: h429,
      http_403: h403,
      http_other: other,
      net_errors: net,
      items_new: Math.round(bucketMin * 90 * wave * (0.7 + 0.5 * r())),
      items_updated: Math.round(bucketMin * 240 * (0.7 + 0.5 * r())),
      latency_ms_avg: Math.round(140 + 80 * r() + (burst ? 120 : 0)),
    };
  });
}

// --- Événements ------------------------------------------------------------------------------
const KINDS = ["catalog_feed", "newest_feed", "backfill"] as const;
let nextEventId = 1;

function makeEvent(r: () => number, ts: number): LogEvent {
  const p = pick(r, PROXIES).proxy;
  const cat = pick(r, LEAVES).id;
  const roll = r();
  let level: LogLevel = "info";
  let component = "client";
  let event = "request.ok";
  let data: Record<string, unknown>;
  if (roll < 0.62) {
    data = { proxy: p, status: 200, latency_ms: 80 + Math.floor(r() * 260), items: 96, kind: pick(r, KINDS), catalog_id: cat, page: 1 + Math.floor(r() * 4) };
  } else if (roll < 0.7) {
    level = "debug";
    data = { proxy: p, status: 200, latency_ms: 60 + Math.floor(r() * 120), items: Math.floor(r() * 96), kind: "newest_feed", page: 1 };
  } else if (roll < 0.8) {
    component = "planner";
    event = "feed.done";
    data = { kind: "catalog_feed", catalog_id: cat, pages: 1 + Math.floor(r() * 3), new: Math.floor(r() * 40), updated: Math.floor(r() * 120), interval_s: pick(r, [300, 600, 900, 1800]) };
  } else if (roll < 0.86) {
    level = "warning";
    event = "request.blocked";
    const status = r() < 0.75 ? 429 : 403;
    data = { proxy: p, status, latency_ms: 40 + Math.floor(r() * 90), kind: pick(r, KINDS), catalog_id: cat };
  } else if (roll < 0.9) {
    level = "warning";
    component = "proxies";
    event = "proxy.cooldown";
    data = { proxy: p, status: 429, cooldown_s: pick(r, [30, 60, 120, 300]), consecutive_failures: 2 + Math.floor(r() * 3) };
  } else if (roll < 0.93) {
    level = "error";
    event = "request.failed";
    data = { proxy: p, error: pick(r, ["ConnectTimeout", "ReadTimeout", "ProxyError"]), latency_ms: 10_000, kind: pick(r, KINDS) };
  } else if (roll < 0.96) {
    component = "backfill";
    event = pick(r, ["backfill.page", "backfill.split"]);
    data = { catalog_id: cat, price_from_cents: 0, price_to_cents: pick(r, [500, 1000, 2000]), pages: 1 + Math.floor(r() * 30) };
  } else if (roll < 0.98) {
    component = "session";
    event = pick(r, ["session.new", "session.expired"]);
    data = { proxy: p };
  } else {
    component = "stats";
    event = "stats.done";
    data = { groups: 1800 + Math.floor(r() * 400), duration_ms: 900 + Math.floor(r() * 800) };
  }
  return { id: nextEventId++, ts: iso(ts), level, component, event, data };
}

const LEVEL_RANK: Record<LogLevel, number> = { debug: 0, info: 1, warning: 2, error: 3, critical: 4 };
const HISTORY: LogEvent[] = (() => {
  const r = rng(5);
  const out: LogEvent[] = [];
  for (let i = 600; i > 0; i--) out.push(makeEvent(r, T0 - i * 900));
  return out.reverse(); // du plus récent au plus ancien, comme l'API
})();

function mockRate(): number {
  if (typeof window === "undefined") return 300;
  const v = Number(new URLSearchParams(window.location.search).get("mockrate"));
  return Number.isFinite(v) && v >= 5 ? v : 300;
}

// --- Marché et bonnes affaires ----------------------------------------------------------------
function median(xs: number[]): number {
  if (!xs.length) return 0;
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : Math.round((s[m - 1] + s[m]) / 2);
}

function groupBy<K>(xs: MockItem[], key: (i: MockItem) => K): Map<K, MockItem[]> {
  const m = new Map<K, MockItem[]>();
  for (const x of xs) {
    const k = key(x);
    const arr = m.get(k);
    if (arr) arr.push(x);
    else m.set(k, [x]);
  }
  return m;
}

// Les volumes factices sont mis à l'échelle d'un scraper réel (~180 000 annonces).
const SCALE = 75;

function buildMarket(catalogId?: number): Market {
  const all = catalogId ? items().filter((i) => i.catalog_id === catalogId) : items();
  const top_catalogs = [...groupBy(all, (i) => i.catalog_id)]
    .map(([id, xs]) => ({ catalog_id: id, path: xs[0].catalog_path, n: xs.length * SCALE, median_cents: median(xs.map((x) => x.price_cents)) }))
    .sort((a, b) => b.n - a.n)
    .slice(0, 10);
  const top_brands = [...groupBy(all, (i) => i.brand)]
    .map(([brand, xs]) => ({ brand, n: xs.length * SCALE, median_cents: median(xs.map((x) => x.price_cents)) }))
    .sort((a, b) => b.n - a.n)
    .slice(0, 10);
  const conditions = CONDITIONS.map((c) => {
    const xs = all.filter((i) => i.condition === c);
    return { condition: c, n: xs.length * SCALE, median_cents: median(xs.map((x) => x.price_cents)) };
  });
  const edges = [0, 500, 1000, 1500, 2000, 3000, 4000, 5000, 7500, 10000, 15000];
  const price_histogram = edges.map((from, i) => {
    const to = edges[i + 1] ?? 100000;
    return { from_cents: from, to_cents: to, n: all.filter((x) => x.price_cents >= from && x.price_cents < to).length * SCALE };
  });
  const r = rng(11);
  const daily = Array.from({ length: 30 }, (_, i) => {
    const d = new Date(T0 - (29 - i) * 24 * HOUR);
    const weekend = d.getDay() === 0 || d.getDay() === 6;
    return {
      day: d.toISOString().slice(0, 10),
      new_items: Math.round((weekend ? 118_000 : 92_000) * (0.85 + 0.3 * r())),
      median_cents: 1300 + Math.round(r() * 300),
    };
  });
  return { top_catalogs, top_brands, conditions, price_histogram, daily };
}

function buildDeals(): Deal[] {
  // Échantillon factice trop petit pour croiser catégorie × marque × état : on groupe par catégorie.
  const groups = groupBy(items(), (i) => i.catalog_id);
  const r = rng(3);
  const deals: Deal[] = [];
  for (const xs of groups.values()) {
    const med = median(xs.map((x) => x.price_cents));
    const groupN = xs.length;
    for (const x of xs) {
      // On force quelques prix bas pour que la page ait de la matière.
      const forced = r() < 0.08;
      const price = forced ? Math.max(100, Math.round((med * (0.32 + r() * 0.28)) / 50) * 50) : x.price_cents;
      const ratio = med ? price / med : 1;
      if (forced && ratio <= 0.6 && med >= 1500) {
        deals.push({ id: x.id, title: x.title, price_cents: price, median_cents: med, ratio: Math.round(ratio * 100) / 100, group_n: groupN, brand: x.brand, condition: x.condition, size: x.size, catalog_id: x.catalog_id, catalog_path: x.catalog_path, url: x.url, photo_url: x.photo_url, first_seen_at: x.first_seen_at });
      }
    }
  }
  return deals.sort((a, b) => a.ratio - b.ratio);
}
let DEALS: Deal[] | null = null;

function queryItems(q: ItemsQuery) {
  let xs = items();
  if (q.q) {
    const needle = q.q.toLowerCase();
    xs = xs.filter((i) => i.title.toLowerCase().includes(needle) || i.brand.toLowerCase().includes(needle));
  }
  if (q.catalog_id) xs = xs.filter((i) => i.catalog_id === q.catalog_id);
  if (q.brand) xs = xs.filter((i) => i.brand === q.brand);
  if (q.min_price != null) xs = xs.filter((i) => i.price_cents >= q.min_price!);
  if (q.max_price != null) xs = xs.filter((i) => i.price_cents <= q.max_price!);
  const sorted = [...xs];
  switch (q.sort ?? "recent") {
    case "price_asc": sorted.sort((a, b) => a.price_cents - b.price_cents); break;
    case "price_desc": sorted.sort((a, b) => b.price_cents - a.price_cents); break;
    case "favourites": sorted.sort((a, b) => b.favourite_count - a.favourite_count); break;
    default: sorted.sort((a, b) => b.first_seen_at.localeCompare(a.first_seen_at));
  }
  const offset = q.offset ?? 0;
  const limit = q.limit ?? 50;
  return { total: sorted.length, items: sorted.slice(offset, offset + limit) };
}

function buildCoverage(): Coverage {
  const r = rng(21);
  const catalogs: CoverageCatalog[] = LEAVES.map((c, i) => {
    const interval = pick(r, [300, 600, 900, 1800, 3600]);
    const never = i === 7 || i === 30;
    const overdue = !never && i % 6 === 2;
    const last = T0 - Math.floor((overdue ? 1.6 + r() * 3 : r()) * interval * 1000);
    return {
      catalog_id: c.id,
      path: c.path,
      last_run_at: never ? null : iso(last),
      next_run_at: never ? null : iso(last + interval * 1000),
      interval_s: interval,
      last_new: never ? 0 : Math.floor(r() ** 2 * 60),
      items: never ? 0 : Math.floor(400 + r() * 9000),
      backfill: { pending: Math.floor(r() * 12), done: Math.floor(4 + r() * 20) },
    };
  });
  const overdue = catalogs.filter((c) => c.next_run_at && Date.parse(c.next_run_at) < T0).length;
  const never = catalogs.filter((c) => !c.last_run_at).length;
  return { summary: { leaves: catalogs.length, polled_24h: catalogs.length - never, overdue, never }, catalogs };
}

const delay = <T,>(v: T, ms = 120): Promise<T> => new Promise((res) => setTimeout(() => res(v), ms));

export const mockApi: Api = {
  overview() {
    const m = buildMetrics(HOUR, 5);
    const o = m.reduce(
      (acc, b) => ({ ok: acc.ok + b.ok, http_429: acc.http_429 + b.http_429, http_403: acc.http_403 + b.http_403, http_other: acc.http_other + b.http_other, net_errors: acc.net_errors + b.net_errors }),
      { ok: 0, http_429: 0, http_403: 0, http_other: 0, net_errors: 0 },
    );
    const lastHour = m.reduce((s, b) => s + b.requests, 0);
    const cov = buildCoverage();
    const now = Date.now();
    const data: Overview = {
      scraper: { state: "running", healthy: true, version: "0.1.0", started_at: iso(T0 - 26 * HOUR - 14 * MIN), last_beat_at: iso(now - 4_000) },
      items: { total: 182_340 + Math.floor((now - T0) / 700), last_hour: 5210, last_24h: 98_012, with_catalog: 150_000 },
      requests: { per_min: Math.round((lastHour / 60) * 10) / 10, last_hour: lastHour, error_rate_1h: Math.round(((lastHour - o.ok) / lastHour) * 1000) / 1000, outcomes_1h: o },
      proxies: { total: PROXIES.length, healthy: PROXIES.filter((p) => p.healthy).length },
      coverage: { leaves: cov.summary.leaves, polled_24h: cov.summary.polled_24h, overdue: cov.summary.overdue },
      backfill: { pending: 12_000, done: 3_000, split: 800 },
    };
    return delay(data);
  },
  metrics: (window, bucket) => delay(buildMetrics(window === "1h" ? HOUR : window === "7d" ? 7 * 24 * HOUR : 24 * HOUR, bucket)),
  events(q = {}) {
    let xs = HISTORY;
    if (q.level) xs = xs.filter((e) => LEVEL_RANK[e.level] >= LEVEL_RANK[q.level!]);
    if (q.component) xs = xs.filter((e) => e.component === q.component);
    if (q.before_id) xs = xs.filter((e) => e.id < q.before_id!);
    return delay(xs.slice(0, q.limit ?? 200));
  },
  proxies: () => delay(PROXIES),
  coverage(q = {}) {
    const cov = buildCoverage();
    const late = (c: CoverageCatalog) => (c.next_run_at ? T0 - Date.parse(c.next_run_at) : Number.POSITIVE_INFINITY);
    const sorted = [...cov.catalogs].sort((a, b) => late(b) - late(a));
    const offset = q.offset ?? 0;
    return delay({ summary: cov.summary, catalogs: sorted.slice(offset, offset + (q.limit ?? 100)) });
  },
  market: (q = {}) => delay(buildMarket(q.catalog_id)),
  deals(q = {}) {
    DEALS ??= buildDeals();
    let xs = DEALS;
    if (q.catalog_id) xs = xs.filter((d) => d.catalog_id === q.catalog_id);
    if (q.brand) xs = xs.filter((d) => d.brand === q.brand);
    if (q.max_ratio != null) xs = xs.filter((d) => d.ratio <= q.max_ratio!);
    return delay(xs.slice(0, q.limit ?? 50));
  },
  items: (q = {}) => delay(queryItems(q)),
  catalogs: () => delay(CATALOGS),
  stream(onEvent, onStatus) {
    const r = rng(Date.now() & 0xffff);
    onStatus?.("connecting");
    const open = setTimeout(() => onStatus?.("open"), 150);
    const timer = setInterval(() => onEvent(makeEvent(r, Date.now())), mockRate());
    return () => {
      clearTimeout(open);
      clearInterval(timer);
    };
  },
};
