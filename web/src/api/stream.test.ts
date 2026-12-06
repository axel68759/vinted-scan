import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { httpApi } from "./client";
import { shortPath } from "../lib/format";
import { initialLiveState, liveReducer } from "../lib/liveReducer";
import type { LogEvent } from "./types";

/** Faux EventSource : enregistre les URLs ouvertes et permet d'émettre des événements. */
class FakeEventSource {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 2;
  static all: FakeEventSource[] = [];
  readyState = FakeEventSource.CONNECTING;
  private listeners = new Map<string, ((e: unknown) => void)[]>();
  constructor(readonly url: string) {
    FakeEventSource.all.push(this);
  }
  addEventListener(type: string, fn: (e: unknown) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn]);
  }
  emit(type: string, data?: unknown, lastEventId = "") {
    for (const fn of this.listeners.get(type) ?? []) fn({ data: JSON.stringify(data), lastEventId });
  }
  close() {
    this.readyState = FakeEventSource.CLOSED;
  }
}

const ev = (id: number): LogEvent => ({
  id,
  ts: "2026-12-05T16:00:00Z",
  level: "info",
  component: "client",
  event: "request.ok",
  data: {},
});

describe("flux live : reprise sans trou", () => {
  beforeEach(() => {
    FakeEventSource.all = [];
    vi.useFakeTimers();
    vi.stubGlobal("EventSource", FakeEventSource);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("s'ouvre après le dernier id de l'historique", () => {
    const off = httpApi.stream(() => {}, undefined, 42);
    expect(FakeEventSource.all[0].url).toBe("/api/events/stream?last_id=42");
    off();
  });

  it("demande au serveur de filtrer la plateforme, reconnexion comprise", () => {
    const off = httpApi.stream(() => {}, undefined, 42, "leboncoin");
    expect(FakeEventSource.all[0].url).toBe("/api/events/stream?last_id=42&platform=leboncoin");
    off();
  });

  it("une réouverture repart de l'id porté par le dernier ping", () => {
    const off = httpApi.stream(() => {}, undefined, 10, "leboncoin");
    const first = FakeEventSource.all[0];
    first.emit("log", ev(11));
    first.emit("ping", {}, "500"); // lignes Vinted vues et sautées par le serveur
    first.emit("ping", {}, "abc");
    first.readyState = FakeEventSource.CLOSED;
    first.emit("error");
    vi.advanceTimersByTime(1000);
    expect(FakeEventSource.all[1].url).toBe("/api/events/stream?last_id=500&platform=leboncoin");
    off();
  });

  it("rouvre un flux fermé pour de bon, après le dernier id reçu, avec backoff", () => {
    const got: number[] = [];
    const statuses: string[] = [];
    const off = httpApi.stream(
      (e) => got.push(e.id),
      (s) => statuses.push(s),
      10,
    );
    const first = FakeEventSource.all[0];
    first.emit("log", ev(11));
    first.emit("log", ev(12));
    first.readyState = FakeEventSource.CLOSED; // 502 pendant un redémarrage de l'API
    first.emit("error");
    expect(statuses.at(-1)).toBe("error");
    expect(FakeEventSource.all).toHaveLength(1);
    vi.advanceTimersByTime(1000);
    expect(FakeEventSource.all).toHaveLength(2);
    expect(FakeEventSource.all[1].url).toBe("/api/events/stream?last_id=12");
    // Deuxième échec : délai doublé.
    FakeEventSource.all[1].readyState = FakeEventSource.CLOSED;
    FakeEventSource.all[1].emit("error");
    vi.advanceTimersByTime(1000);
    expect(FakeEventSource.all).toHaveLength(2);
    vi.advanceTimersByTime(1000);
    expect(FakeEventSource.all).toHaveLength(3);
    expect(got).toEqual([11, 12]);
    off();
  });

  it("ne rouvre plus rien une fois arrêté", () => {
    const off = httpApi.stream(() => {});
    const first = FakeEventSource.all[0];
    off();
    first.emit("error");
    vi.advanceTimersByTime(60_000);
    expect(FakeEventSource.all).toHaveLength(1);
  });
});

describe("données incomplètes de la vraie API", () => {
  it("un chemin de catégorie absent ne plante pas", () => {
    expect(shortPath(null)).toBe("—");
    expect(shortPath("Hommes > Chaussures > Baskets")).toBe("Chaussures › Baskets");
  });
});

describe("réducteur du Live", () => {
  it("l'historique arrivé pendant la pause ne double pas les lignes en attente", () => {
    let s = liveReducer(initialLiveState(), { type: "pause" });
    s = liveReducer(s, { type: "receive", events: [ev(5), ev(6)] });
    s = liveReducer(s, { type: "seed", events: [ev(6), ev(5), ev(4)] });
    s = liveReducer(s, { type: "resume" });
    expect(s.lines.map((l) => l.id)).toEqual([4, 5, 6]);
  });
});
