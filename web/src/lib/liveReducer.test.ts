import type { LogEvent, LogLevel } from "../api/types";
import { initialLiveState, liveReducer, matchesFilter, type LiveAction, type LiveState } from "./liveReducer";

const ev = (id: number, level: LogLevel = "info", component = "client", data: Record<string, unknown> = {}): LogEvent => ({
  id,
  ts: new Date(1_765_000_000_000 + id * 1000).toISOString(),
  level,
  component,
  event: "request.ok",
  data,
});
const ids = (xs: LogEvent[]) => xs.map((e) => e.id);
const run = (actions: LiveAction[], s: LiveState = initialLiveState(5)) => actions.reduce(liveReducer, s);

describe("liveReducer", () => {
  test("ajoute dans l'ordre et garde au plus `max` lignes (les plus récentes)", () => {
    const s = run([{ type: "receive", events: [1, 2, 3, 4, 5, 6, 7].map((i) => ev(i)) }]);
    expect(ids(s.lines)).toEqual([3, 4, 5, 6, 7]);
    expect(s.dropped).toBe(2);
    expect(s.lastId).toBe(7);
  });

  test("ignore les doublons et les rejeux (id déjà vu)", () => {
    const s = run([
      { type: "receive", events: [ev(1), ev(2)] },
      { type: "receive", events: [ev(2), ev(1), ev(3)] },
    ]);
    expect(ids(s.lines)).toEqual([1, 2, 3]);
  });

  test("lot sans nouveauté : même objet (pas de re-rendu)", () => {
    const s1 = run([{ type: "receive", events: [ev(1)] }]);
    expect(liveReducer(s1, { type: "receive", events: [ev(1)] })).toBe(s1);
  });

  test("pause : les lignes attendent, reprise : elles arrivent dans l'ordre", () => {
    const paused = run([{ type: "receive", events: [ev(1)] }, { type: "pause" }, { type: "receive", events: [ev(2), ev(3)] }]);
    expect(ids(paused.lines)).toEqual([1]);
    expect(ids(paused.pending)).toEqual([2, 3]);
    const resumed = liveReducer(paused, { type: "resume" });
    expect(ids(resumed.lines)).toEqual([1, 2, 3]);
    expect(resumed.pending).toEqual([]);
    expect(resumed.paused).toBe(false);
  });

  test("pause longue : le tampon est borné lui aussi", () => {
    const s = run([{ type: "pause" }, { type: "receive", events: [1, 2, 3, 4, 5, 6, 7, 8].map((i) => ev(i)) }, { type: "resume" }]);
    expect(ids(s.lines)).toEqual([4, 5, 6, 7, 8]);
    expect(s.lines.length).toBeLessThanOrEqual(5);
  });

  test("historique (du plus récent au plus ancien) fusionné avec le flux déjà reçu", () => {
    const s = run([
      { type: "receive", events: [ev(10), ev(11)] },
      { type: "seed", events: [ev(11), ev(9), ev(8)] },
    ]);
    expect(ids(s.lines)).toEqual([8, 9, 10, 11]);
    expect(s.lastId).toBe(11);
  });

  test("effacer vide l'écran mais n'accepte pas de rejouer les anciens ids", () => {
    const s = run([{ type: "receive", events: [ev(1), ev(2)] }, { type: "clear" }, { type: "receive", events: [ev(2), ev(3)] }]);
    expect(ids(s.lines)).toEqual([3]);
  });

  test("propriété : invariants sur une suite aléatoire d'actions", () => {
    let seed = 1;
    const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    let s = initialLiveState(50);
    let next = 1;
    for (let step = 0; step < 2000; step++) {
      const r = rand();
      let a: LiveAction;
      if (r < 0.7) {
        const batch = Array.from({ length: Math.floor(rand() * 8) }, () => ev(rand() < 0.1 ? Math.max(1, next - 3) : next++));
        a = { type: "receive", events: batch };
      } else if (r < 0.8) a = { type: "pause" };
      else if (r < 0.95) a = { type: "resume" };
      else a = { type: "clear" };
      s = liveReducer(s, a);
      // bornes
      expect(s.lines.length).toBeLessThanOrEqual(50);
      expect(s.pending.length).toBeLessThanOrEqual(50);
      // ordre strictement croissant, donc sans doublon
      const all = [...s.lines, ...s.pending];
      for (let i = 1; i < all.length; i++) expect(all[i].id).toBeGreaterThan(all[i - 1].id);
      if (!s.paused) expect(s.pending).toEqual([]);
    }
  });
});

describe("matchesFilter", () => {
  const f = (over: Partial<Parameters<typeof matchesFilter>[1]> = {}) => ({ minLevel: "debug" as LogLevel, components: new Set<string>(), text: "", ...over });

  test("niveau minimum", () => {
    expect(matchesFilter(ev(1, "info"), f({ minLevel: "warning" }))).toBe(false);
    expect(matchesFilter(ev(1, "error"), f({ minLevel: "warning" }))).toBe(true);
  });
  test("composants (vide = tous)", () => {
    expect(matchesFilter(ev(1, "info", "planner"), f())).toBe(true);
    expect(matchesFilter(ev(1, "info", "planner"), f({ components: new Set(["client"]) }))).toBe(false);
  });
  test("texte cherché dans les données", () => {
    expect(matchesFilter(ev(1, "info", "client", { proxy: "p03-ab12", status: 429 }), f({ text: "p03" }))).toBe(true);
    expect(matchesFilter(ev(1, "info", "client", { proxy: "p03-ab12" }), f({ text: "p04" }))).toBe(false);
  });
});
