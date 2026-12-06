import { lazy } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Empty, PageHeader } from "./components/ui";
import { ThemeProvider } from "./theme/ThemeContext";
import { PlatformUiProvider } from "./platform/PlatformContext";
import { OverviewPage } from "./pages/Overview";
import "./styles.css";

const LivePage = lazy(() => import("./pages/Live"));
const ProxiesPage = lazy(() => import("./pages/Proxies"));
const CoveragePage = lazy(() => import("./pages/Coverage"));
const MarketPage = lazy(() => import("./pages/Market"));
const DealsPage = lazy(() => import("./pages/Deals"));
const ItemsPage = lazy(() => import("./pages/Items"));

function NotFound() {
  return (
    <>
      <PageHeader title="Page introuvable" />
      <Empty>Cette adresse ne correspond à aucune page du dashboard.</Empty>
    </>
  );
}

export function App() {
  return (
    <ThemeProvider>
      <PlatformUiProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<OverviewPage />} />
            <Route path="live" element={<LivePage />} />
            <Route path="proxies" element={<ProxiesPage />} />
            <Route path="couverture" element={<CoveragePage />} />
            <Route path="marche" element={<MarketPage />} />
            <Route path="affaires" element={<DealsPage />} />
            <Route path="annonces" element={<ItemsPage />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </BrowserRouter>
      </PlatformUiProvider>
    </ThemeProvider>
  );
}
