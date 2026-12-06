import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useEffect } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, test, vi } from "vitest";
import type { CatalogNode, Deal, DealsQuery, Item, ItemsQuery, Platform } from "../api/types";
import { PlatformUiProvider } from "./PlatformContext";
import { resolvePlatformUi, type PlatformUi } from "./platforms";

const calls = vi.hoisted(() => ({
  items: [] as ItemsQuery[],
  deals: [] as DealsQuery[],
  catalogs: [] as Array<string | undefined>,
}));

const item = (platform: Platform, id: number, city: string | null = null): Item => ({
  platform,
  id,
  title: `${platform === "vinted" ? "Veste" : "Commode"} ${id}`,
  price_cents: 1500,
  total_price_cents: null,
  brand: "Marque",
  size: null,
  condition: "Bon état",
  catalog_id: 1,
  catalog_path: "Mode > Vêtements",
  url: `https://example.org/${platform}/${id}`,
  photo_url: null,
  favourite_count: null,
  city,
  zipcode: city ? "69003" : null,
  first_seen_at: "2026-12-05T16:00:00Z",
  last_seen_at: "2026-12-05T16:00:00Z",
});

const deal = (platform: Platform, id: number, city: string | null): Deal => ({
  platform,
  id,
  title: `Affaire ${id}`,
  price_cents: 1000,
  median_cents: 3000,
  ratio: 0.33,
  group_n: 40,
  brand: "Marque",
  condition: "Bon état",
  size: null,
  catalog_id: 1,
  catalog_path: "Mode > Vêtements",
  url: `https://example.org/${platform}/${id}`,
  photo_url: null,
  city,
  first_seen_at: "2026-12-05T16:00:00Z",
});

const CATALOGS: CatalogNode[] = [
  { platform: "vinted", id: 1000, parent_id: null, title: "Femmes", path: "Femmes", depth: 0, is_leaf: false },
  { platform: "vinted", id: 1001, parent_id: 1000, title: "Robes", path: "Femmes > Robes", depth: 1, is_leaf: true },
  { platform: "leboncoin", id: 9001, parent_id: null, title: "Maison", path: "Maison", depth: 0, is_leaf: false },
  { platform: "leboncoin", id: 19, parent_id: 9001, title: "Ameublement", path: "Maison > Ameublement", depth: 1, is_leaf: true },
];

vi.mock("../api", () => ({
  isMock: () => false,
  api: {
    items: (q: ItemsQuery = {}) => {
      calls.items.push(q);
      const all = [item("vinted", 1), item("leboncoin", 2, "Lyon")];
      const items = all.filter((i) => !q.platform || i.platform === q.platform);
      return Promise.resolve({ total: items.length, items });
    },
    deals: (q: DealsQuery = {}) => {
      calls.deals.push(q);
      const all = [deal("vinted", 1, null), deal("leboncoin", 2, "Lyon")];
      return Promise.resolve(all.filter((d) => !q.platform || d.platform === q.platform));
    },
    market: () => Promise.resolve({ top_catalogs: [], top_brands: [], conditions: [], price_histogram: [], daily: [] }),
    catalogs: (platform?: string) => {
      calls.catalogs.push(platform);
      return Promise.resolve(CATALOGS.filter((c) => !platform || c.platform === platform));
    },
  },
}));

const { Layout } = await import("../components/Layout");
const { default: ItemsPage } = await import("../pages/Items");
const { default: DealsPage } = await import("../pages/Deals");

const seen = { location: "" };
function Probe() {
  const l = useLocation();
  useEffect(() => {
    seen.location = l.pathname + l.search;
  });
  return null;
}

function mount(url: string, ui: PlatformUi = "a") {
  return render(
    <PlatformUiProvider initial={ui}>
      <MemoryRouter initialEntries={[url]}>
        <Probe />
        <Routes>
          <Route element={<Layout />}>
            <Route path="annonces" element={<ItemsPage />} />
            <Route path="affaires" element={<DealsPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </PlatformUiProvider>,
  );
}

const last = <T,>(xs: T[]) => xs[xs.length - 1];

beforeEach(() => {
  calls.items = [];
  calls.deals = [];
  calls.catalogs = [];
  seen.location = "";
});

describe.each(["a", "b"] as const)("variante %s", (ui) => {
  test("le sélecteur met l'URL à jour, passe la plateforme à l'API et survit à la navigation", async () => {
    mount("/annonces", ui);
    await screen.findByText("Veste 1");
    expect(last(calls.items).platform).toBeUndefined();

    const group = screen.getByRole("group", { name: "Plateforme" });
    expect(within(group).getByRole("button", { name: /Tous/ })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(within(group).getByRole("button", { name: /Leboncoin/ }));

    expect(seen.location).toBe("/annonces?p=leboncoin");
    await waitFor(() => expect(last(calls.items).platform).toBe("leboncoin"));
    await waitFor(() => expect(screen.queryByText("Veste 1")).toBeNull());
    expect(within(group).getByRole("button", { name: /Leboncoin/ })).toHaveAttribute("aria-pressed", "true");

    fireEvent.click(screen.getByRole("link", { name: "Bonnes affaires" }));
    expect(seen.location).toBe("/affaires?p=leboncoin");
    await waitFor(() => expect(last(calls.deals).platform).toBe("leboncoin"));

    // Retour à Tous : le paramètre disparaît.
    fireEvent.click(within(screen.getByRole("group", { name: "Plateforme" })).getByRole("button", { name: /Tous/ }));
    expect(seen.location).toBe("/affaires");
    await waitFor(() => expect(last(calls.deals).platform).toBeUndefined());
  });

  test("badge plateforme et ville sur chaque ligne d'annonce et chaque affaire", async () => {
    mount("/annonces", ui);
    const row = (await screen.findByText("Commode 2")).closest("tr")!;
    expect(within(row).getByText("Leboncoin")).toHaveClass("platform-badge");
    expect(within(row).getByText(/Lyon/)).toBeInTheDocument();
    const vRow = screen.getByText("Veste 1").closest("tr")!;
    expect(within(vRow).getByText("Vinted")).toHaveClass("platform-badge");

    fireEvent.click(screen.getByRole("link", { name: "Bonnes affaires" }));
    const card = (await screen.findByText("Affaire 2")).closest(".deal") as HTMLElement;
    expect(within(card).getByText("Leboncoin")).toHaveClass("platform-badge");
    expect(within(card).getByText("Lyon")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: /Voir l'annonce sur Leboncoin/ })).toHaveAttribute("href", "https://example.org/leboncoin/2");
    const vCard = screen.getByText("Affaire 1").closest(".deal") as HTMLElement;
    expect(within(vCard).getByRole("link", { name: /Voir l'annonce sur Vinted/ })).toBeInTheDocument();
    expect(screen.queryByText(/Voir sur Vinted/)).toBeNull();
  });
});

test("vue Tous : filtre catégorie désactivé, expliqué, et aucune catégorie demandée sans plateforme", async () => {
  mount("/annonces");
  await screen.findByText("Veste 1");
  const select = screen.getByRole("combobox", { name: /Catégorie/ });
  expect(select).toBeDisabled();
  expect(select).toHaveAccessibleDescription(/appartient à une seule plateforme/);
  expect(calls.catalogs).not.toContain(undefined);
  expect(calls.items.every((q) => q.catalog_id === undefined)).toBe(true);
});

test("vue Vinted : catégories de Vinted seulement ; changer de plateforme efface la catégorie", async () => {
  mount("/annonces?p=vinted");
  const select = screen.getByRole("combobox", { name: /Catégorie/ });
  expect(select).toBeEnabled();
  await screen.findByRole("option", { name: "Robes" });
  expect(screen.queryByRole("option", { name: "Ameublement" })).toBeNull();

  fireEvent.change(select, { target: { value: "1001" } });
  await waitFor(() => expect(last(calls.items)).toMatchObject({ catalog_id: 1001, platform: "vinted" }));

  await act(async () => {
    fireEvent.click(within(screen.getByRole("group", { name: "Plateforme" })).getByRole("button", { name: /Leboncoin/ }));
  });
  await waitFor(() => expect(last(calls.items).platform).toBe("leboncoin"));
  expect(last(calls.items).catalog_id).toBeUndefined();
  await screen.findByRole("option", { name: "Ameublement" });
  expect(screen.queryByRole("option", { name: "Robes" })).toBeNull();
});

test("variante : ?ui= l'emporte, puis le choix retenu, puis A", () => {
  expect(resolvePlatformUi("?ui=b", "a")).toBe("b");
  expect(resolvePlatformUi("", "b")).toBe("b");
  expect(resolvePlatformUi("?ui=z", null)).toBe("a");
  expect(resolvePlatformUi("", null)).toBe("a");
});
