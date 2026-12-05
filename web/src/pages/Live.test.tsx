import { act, render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { LogEvent } from "../api/types";

const calls = vi.hoisted(() => ({
  events: [] as Array<{ resolve: (e: LogEvent[]) => void; reject: (e: Error) => void }>,
  streams: [] as Array<number | undefined>,
  closed: 0,
}));

vi.mock("../api", () => ({
  api: {
    events: () =>
      new Promise<LogEvent[]>((resolve, reject) => {
        calls.events.push({ resolve, reject });
      }),
    stream: (_on: unknown, _st: unknown, lastId?: number) => {
      calls.streams.push(lastId);
      return () => {
        calls.closed += 1;
      };
    },
  },
}));

const { default: Live } = await import("./Live");

const ev = (id: number): LogEvent => ({
  id,
  ts: "2026-12-05T16:00:00Z",
  level: "info",
  component: "client",
  event: "request.ok",
  data: {},
});

beforeEach(() => {
  calls.events = [];
  calls.streams = [];
  calls.closed = 0;
  vi.useFakeTimers();
});
afterEach(() => vi.useRealTimers());

const mount = () =>
  render(
    <MemoryRouter>
      <Live />
    </MemoryRouter>,
  );

test("le flux s'ouvre après l'historique, depuis son plus grand id", async () => {
  mount();
  expect(calls.streams).toEqual([]);
  await act(async () => calls.events[0].resolve([ev(7), ev(9), ev(8)]));
  expect(calls.streams).toEqual([9]);
});

test("aucun flux si la page est quittée avant l'historique", async () => {
  const view = mount();
  view.unmount();
  await act(async () => calls.events[0].resolve([ev(1)]));
  expect(calls.streams).toEqual([]);
});

test("historique en échec : flux tout de suite, historique redemandé, un seul flux", async () => {
  mount();
  await act(async () => calls.events[0].reject(new Error("502")));
  expect(calls.streams).toEqual([undefined]);
  await act(async () => vi.advanceTimersByTime(2000));
  expect(calls.events).toHaveLength(2);
  await act(async () => calls.events[1].resolve([ev(3)]));
  expect(calls.streams).toEqual([undefined]);
});
