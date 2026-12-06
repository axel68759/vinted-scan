import { Suspense } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { ErrorBoundary } from "./ErrorBoundary";
import { BadgePercent, ChartColumn, LayoutDashboard, Network, Radar, ScrollText, Tags } from "lucide-react";
import { useTheme } from "../theme/ThemeContext";
import { THEMES, THEME_IDS, type ThemeId } from "../theme/themes";
import { isMock } from "../api";
import { LoadState } from "./ui";
import { PlatformRail } from "./Platform";
import { PLATFORM_PARAM, usePlatform, usePlatformUi } from "../platform/PlatformContext";

const NAV = [
  { to: "/", label: "Vue d'ensemble", Icon: LayoutDashboard, end: true },
  { to: "/live", label: "Live", Icon: ScrollText },
  { to: "/proxies", label: "Proxies", Icon: Network },
  { to: "/couverture", label: "Couverture", Icon: Radar },
  { to: "/marche", label: "Marché", Icon: ChartColumn },
  { to: "/affaires", label: "Bonnes affaires", Icon: BadgePercent },
  { to: "/annonces", label: "Annonces", Icon: Tags },
] as const;

function ThemeSwitcher() {
  const { theme, setTheme } = useTheme();
  const choose = (id: ThemeId) => {
    setTheme(id);
    const url = new URL(window.location.href);
    if (url.searchParams.has("theme")) {
      url.searchParams.set("theme", id);
      window.history.replaceState(window.history.state, "", url);
    }
  };
  return (
    <div className="theme-switch" role="group" aria-label="Variante visuelle">
      {THEME_IDS.map((id) => (
        <button
          key={id}
          type="button"
          className="theme-switch-btn"
          aria-pressed={theme.id === id}
          title={`Variante ${id.toUpperCase()} : ${THEMES[id].name} (${THEMES[id].hint})`}
          aria-label={`Variante ${id.toUpperCase()} : ${THEMES[id].name}`}
          onClick={() => choose(id)}
        >
          {id.toUpperCase()}
        </button>
      ))}
    </div>
  );
}

export function Layout() {
  const location = useLocation();
  const mock = isMock();
  const ui = usePlatformUi();
  const [platform] = usePlatform();
  // Les liens reportent la plateforme choisie : le choix survit à la navigation.
  const search = platform ? `?${PLATFORM_PARAM}=${platform}` : "";
  return (
    <div className="app">
      <a className="skip-link" href="#contenu">
        Aller au contenu
      </a>
      <nav className="sidebar" aria-label="Navigation principale">
        <div className="brand" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M4 6l5 12 3-7 3 7 5-12" />
          </svg>
          <span className="brand-name">vscan</span>
        </div>
        <ul className="nav">
          {NAV.map(({ to, label, Icon, ...rest }) => (
            <li key={to}>
              <NavLink to={{ pathname: to, search }} end={"end" in rest} className="nav-link" title={label} aria-label={label}>
                <Icon size={20} strokeWidth={1.75} aria-hidden="true" />
                <span className="nav-label">{label}</span>
              </NavLink>
            </li>
          ))}
        </ul>
        {ui === "b" && <PlatformRail />}
        <div className="sidebar-foot">
          {mock && (
            <span className="mock-badge" title="Mode mock : données factices générées dans le navigateur">
              Factice
            </span>
          )}
          <ThemeSwitcher />
        </div>
      </nav>
      <main id="contenu" className="main">
        <ErrorBoundary resetKey={location.pathname}>
          <Suspense fallback={<LoadState />}>
            <Outlet />
          </Suspense>
        </ErrorBoundary>
      </main>
    </div>
  );
}
