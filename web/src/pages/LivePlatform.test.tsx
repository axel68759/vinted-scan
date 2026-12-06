import { act, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { EventsQuery, LogEvent } from "../api/types";

const calls = vi.hoisted(() => ({
  events: [] as EventsQuery[],
  push: null as ((e: LogEvent) => void) | null,
  stream: [] as { lastId?: number; platform?: string }[],
}));

vi.mock("../api", () => ({
  api: {
    events: (q: EventsQuery) => {
      calls.events.push(q);
      return Promise.resolve([]);
    },
    stream: (on: (e: LogEvent) => void, _s: unknown, lastId?: number, platform?: string) => {
      calls.push = on;
      calls.stream.push({ lastId, platform });
      return () => {};
    },
  },
}));

const { default: Live } = await import("./Live");

const ev = (id: number, platform: "vinted" | "leboncoin"): LogEvent => ({
  id,
  ts: "2026-12-05T16:00:00Z",
  level: "info",
  component: "client",
  event: `evt.${platform}.${id}`,
  platform,
  data: {},
});

beforeEach(() => {
  calls.events = [];
  calls.push = null;
  calls.stream = [];
  vi.useFakeTimers();
});
afterEach(() => vi.useRealTimers());

async function mount(url: string) {
  render(
    <MemoryRouter initialEntries={[url]}>
      <Live />
    </MemoryRouter>,
  );
  await act(async () => {});
  await act(async () => {
    calls.push!(ev(1, "vinted"));
    calls.push!(ev(2, "leboncoin"));
    vi.advanceTimersByTime(200);
  });
}

test("vue Leboncoin : historique demandé pour leboncoin, flux filtré, pas de colonne plateforme", async () => {
  await mount("/live?p=leboncoin");
  expect(calls.events[0].platform).toBe("leboncoin");
  expect(screen.getByText("evt.leboncoin.2")).toBeInTheDocument();
  expect(screen.queryByText("evt.vinted.1")).toBeNull();
  expect(document.querySelector(".log-plat")).toBeNull();
});

test("vue Tous : toutes les lignes, avec leur badge plateforme", async () => {
  await mount("/live");
  expect(calls.events[0].platform).toBeUndefined();
  const row = screen.getByText("evt.leboncoin.2").closest(".log-row")!;
  expect(row.querySelector(".platform-badge")).toHaveTextContent("Leboncoin");
  expect(screen.getByText("evt.vinted.1")).toBeInTheDocument();
});

test("vue filtrée à l'historique vide : le flux part du direct, filtré par le serveur", async () => {
  await mount("/live?p=leboncoin");
  // Pas d'id 0 : il ferait rejouer toute la table scrape_events (revue n° 1 de #24).
  expect(calls.stream).toEqual([{ lastId: undefined, platform: "leboncoin" }]);
});
