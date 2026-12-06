// Formes exactes de docs/api.md. Montants en centimes, dates ISO 8601 UTC.

/** Plateformes scrapées. `undefined` dans une requête = toutes. */
export type Platform = "vinted" | "leboncoin";

export interface ScraperState {
  /** `null` seulement pour le repli « jamais démarré » sans plateforme demandée. */
  platform: Platform | null;
  state: string;
  healthy: boolean;
  version: string | null;
  started_at: string | null;
  last_beat_at: string | null;
}

export interface PlatformInfo {
  platform: Platform;
  items: number;
  scraper: ScraperState | null;
}

export interface Overview {
  /** Scraper de la plateforme demandée (le premier sans filtre, `never_started` s'il n'y en a aucun). */
  scraper: ScraperState;
  /** Un par plateforme qui a déjà battu (filtré par `platform`). */
  scrapers: ScraperState[];
  items: { total: number; last_hour: number; last_24h: number; with_catalog: number };
  requests: {
    per_min: number;
    last_hour: number;
    error_rate_1h: number;
    outcomes_1h: Outcomes;
  };
  proxies: { total: number; healthy: number };
  coverage: { leaves: number; polled_24h: number; overdue: number };
  backfill: { pending: number; done: number; split: number };
}

export interface Outcomes {
  ok: number;
  http_429: number;
  http_403: number;
  http_other: number;
  net_errors: number;
}

export type MetricsWindow = "1h" | "24h" | "7d";

export interface MetricBucket extends Outcomes {
  t: string;
  requests: number;
  items_new: number;
  items_updated: number;
  latency_ms_avg: number;
}

export type LogLevel = "debug" | "info" | "warning" | "error" | "critical";

export interface LogEvent {
  id: number;
  ts: string;
  level: LogLevel;
  component: string;
  event: string;
  /** Absent seulement sur les événements d'avant la migration 006. */
  platform?: Platform;
  data: Record<string, unknown>;
}

export interface EventsQuery {
  limit?: number;
  level?: LogLevel;
  component?: string;
  before_id?: number;
  platform?: Platform;
}

export interface ProxyHealth {
  platform: Platform;
  proxy: string;
  healthy: boolean;
  score: number;
  interval_s: number;
  cooldown_until: string | null;
  consecutive_failures: number;
  last_status: string;
  last_used_at: string | null;
  requests_total: number;
  ok_total: number;
  requests_1h: number;
  success_rate_1h: number;
  latency_ms_avg_1h: number;
}

export interface CoverageCatalog {
  platform: Platform;
  catalog_id: number;
  path: string;
  last_run_at: string | null;
  next_run_at: string | null;
  interval_s: number;
  last_new: number;
  items: number;
  backfill: { pending: number; done: number };
}

export interface Coverage {
  summary: { leaves: number; polled_24h: number; overdue: number; never: number };
  catalogs: CoverageCatalog[];
}

export interface CoverageQuery {
  sort?: string;
  limit?: number;
  offset?: number;
  platform?: Platform;
}

export interface Market {
  top_catalogs: { platform: Platform; catalog_id: number; path: string; n: number; median_cents: number }[];
  top_brands: { brand: string; n: number; median_cents: number }[];
  conditions: { condition: string; n: number; median_cents: number }[];
  price_histogram: { from_cents: number; to_cents: number; n: number }[];
  daily: { day: string; new_items: number; median_cents: number }[];
}

export interface MarketQuery {
  catalog_id?: number;
  days?: number;
  platform?: Platform;
}

export interface Deal {
  platform: Platform;
  id: number;
  title: string;
  price_cents: number;
  median_cents: number;
  ratio: number;
  group_n: number;
  brand: string;
  condition: string;
  size: string | null;
  catalog_id: number;
  catalog_path: string | null;
  url: string;
  photo_url: string | null;
  /** Leboncoin seulement, sinon `null`. */
  city: string | null;
  first_seen_at: string;
}

export interface DealsQuery {
  catalog_id?: number;
  brand?: string;
  max_ratio?: number;
  limit?: number;
  platform?: Platform;
}

export type ItemsSort = "recent" | "price_asc" | "price_desc" | "favourites";

export interface Item {
  platform: Platform;
  id: number;
  title: string;
  price_cents: number;
  total_price_cents: number | null;
  brand: string | null;
  size: string | null;
  condition: string | null;
  catalog_id: number | null;
  catalog_path: string | null;
  url: string;
  photo_url: string | null;
  favourite_count: number | null;
  /** Leboncoin seulement, sinon `null`. */
  city: string | null;
  zipcode: string | null;
  first_seen_at: string;
  last_seen_at: string;
}

export interface ItemsPage {
  total: number;
  /** Vrai si `total` est plafonné (10 000 et plus). */
  total_capped?: boolean;
  items: Item[];
}

export interface ItemsQuery {
  q?: string;
  catalog_id?: number;
  brand?: string;
  min_price?: number;
  max_price?: number;
  sort?: ItemsSort;
  limit?: number;
  offset?: number;
  platform?: Platform;
}

export interface CatalogNode {
  platform: Platform;
  id: number;
  parent_id: number | null;
  title: string;
  path: string;
  depth: number;
  is_leaf: boolean;
}

/** Ce que les pages consomment : le client réel et le mock l'implémentent tous deux. */
export interface Api {
  platforms(): Promise<PlatformInfo[]>;
  overview(platform?: Platform): Promise<Overview>;
  metrics(window: MetricsWindow, bucket: number, platform?: Platform): Promise<MetricBucket[]>;
  events(q?: EventsQuery): Promise<LogEvent[]>;
  proxies(platform?: Platform): Promise<ProxyHealth[]>;
  coverage(q?: CoverageQuery): Promise<Coverage>;
  market(q?: MarketQuery): Promise<Market>;
  deals(q?: DealsQuery): Promise<Deal[]>;
  items(q?: ItemsQuery): Promise<ItemsPage>;
  catalogs(platform?: Platform): Promise<CatalogNode[]>;
  /** Abonnement au flux live ; rend une fonction de désabonnement. */
  /**
   * Flux live. `lastId` : plus grand id déjà reçu (historique) ; le serveur rejoue la suite.
   * `platform` : le serveur ne rend que cette plateforme (rattrapage compris).
   * Reconnexion automatique, qui reprend après le dernier id vu.
   */
  stream(
    onEvent: (e: LogEvent) => void,
    onStatus?: (s: StreamStatus) => void,
    lastId?: number,
    platform?: Platform,
  ): () => void;
}

export type StreamStatus = "connecting" | "open" | "error";
