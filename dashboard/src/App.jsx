import { useEffect, useState } from "react";
import D from "./data.json";
import { applyTheme, fmt, getCreditLimit } from "./utils.js";
import { ActorPick, OpsProvider, Toast, useOps } from "./components/OpsContext.jsx";
import { Icons } from "./components/Ui.jsx";
import OverviewPage from "./pages/OverviewPage.jsx";
import { CatalogPage, CollectionPage, PricesPage, StockPage } from "./pages/WorkPages.jsx";
import { CreditPage, CrossSellPage, RepsPage } from "./pages/GrowthPages.jsx";
import { AutomationPage, DataExplorerPage } from "./pages/SystemPages.jsx";

const K = D.kpi;
const W = D.work;

const MAIN_NAV = [
  { key: "overview", label: "نظرة عامة", icon: Icons.overview, Component: OverviewPage },
  {
    key: "collection",
    label: "التحصيل",
    icon: Icons.collection,
    Component: CollectionPage,
    queue: ["collection", W.collection, "invoice_id"],
    warn: true,
  },
  {
    key: "credit",
    label: "حدود الآجل",
    icon: Icons.credit,
    Component: CreditPage,
    badgeFn: (dec, st) =>
      W.credit.filter((r) => {
        const { limit } = getCreditLimit(r, dec, st);
        return r.owed > limit && dec("credit", r.party_id)?.decision !== "hold";
      }).length,
    warn: true,
  },
  {
    key: "prices",
    label: "التسعير",
    icon: Icons.prices,
    Component: PricesPage,
    queue: ["prices", W.prices, "product_id"],
  },
  {
    key: "cross",
    label: "فرص بيع",
    icon: Icons.cross,
    Component: CrossSellPage,
    queue: ["cross", W.cross, "party_id"],
  },
  {
    key: "catalog",
    label: "الأصناف",
    icon: Icons.catalog,
    Component: CatalogPage,
    queue: ["names", W.names, "name_key"],
  },
  { key: "reps", label: "المندوبين", icon: Icons.reps, Component: RepsPage },
  { key: "stock", label: "المخزون", icon: Icons.stock, Component: StockPage },
  { key: "automation", label: "الأتمتة", icon: Icons.automation, Component: AutomationPage },
];

const UTIL_NAV = [{ key: "data", label: "الداتا", icon: Icons.data, Component: DataExplorerPage }];

const ALL_NAV = [...MAIN_NAV, ...UTIL_NAV];
const PAGES = Object.fromEntries(ALL_NAV.map((item) => [item.key, item.Component]));
const ALIASES = { story: "overview", today: "overview", collect: "collection", customers: "cross" };

function resolvePage(rawHash) {
  const clean = (rawHash || "").replace(/^#/, "").trim();
  const mapped = ALIASES[clean] || clean;
  return PAGES[mapped] ? mapped : "overview";
}

function Shell() {
  const { dec, st } = useOps();
  const [page, setPage] = useState(() => resolvePage(location.hash));
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [theme, setTheme] = useState(() => {
    try {
      return (
        localStorage.getItem("abosetta-theme") ||
        (window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light")
      );
    } catch {
      return "light";
    }
  });
  applyTheme(theme);
  useEffect(() => {
    try {
      localStorage.setItem("abosetta-theme", theme);
    } catch {}
  }, [theme]);

  useEffect(() => {
    const onHash = () => {
      setPage(resolvePage(location.hash));
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const go = (key) => {
    location.hash = key;
    setPage(resolvePage(key));
    setDrawerOpen(false);
  };

  const badgeCount = (item) => {
    if (item.badgeFn) {
      const n = item.badgeFn(dec, st);
      return n > 0 ? n : null;
    }
    if (!item.queue) return null;
    const [kind, rows, keyField] = item.queue;
    const open = rows.reduce((acc, r) => (dec(kind, r[keyField]) ? acc : acc + 1), 0);
    return open > 0 ? open : null;
  };

  const ActivePage = PAGES[page] || OverviewPage;

  return (
    <div className="app">
      {drawerOpen && <div className="mobile-backdrop" onClick={() => setDrawerOpen(false)} />}

      <header className="topbar">
        <div className="topbar-row">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <div className="brand-mark" style={{ width: 30, height: 30, fontSize: 14, borderRadius: 8 }}>
              أ
            </div>
            <div>
              <strong style={{ fontSize: 14.5 }}>أبو ستة</strong>
              <span style={{ fontSize: 11.5, color: "var(--muted)", marginInlineStart: 8 }}>لوحة الإدارة</span>
            </div>
          </div>
          <button
            type="button"
            className="btn sm"
            onClick={() => setDrawerOpen((v) => !v)}
            aria-label="القائمة والحساب"
          >
            {drawerOpen ? Icons.close() : Icons.menu()}
            <span>المسؤول</span>
          </button>
        </div>

        <nav className="topbar-nav" aria-label="التنقل السريع">
          {ALL_NAV.map((item) => {
            const cnt = badgeCount(item);
            return (
              <button
                key={item.key}
                type="button"
                className={`topbar-pill ${page === item.key ? "active" : ""}`}
                onClick={() => go(item.key)}
              >
                <span>{item.label}</span>
                {cnt ? <span className="num" style={{ opacity: 0.75 }}>({cnt})</span> : null}
              </button>
            );
          })}
        </nav>
      </header>

      <aside className={`sidebar ${drawerOpen ? "mobile-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark">أ</div>
          <div className="brand-text">
            <b>أبو ستة</b>
            <span>خامات الحرف والتزيين</span>
          </div>
        </div>

        <nav className="nav-list" aria-label="القائمة الرئيسية">
          {MAIN_NAV.map((item) => {
            const Icon = item.icon;
            const cnt = badgeCount(item);
            return (
              <button
                key={item.key}
                type="button"
                className={`nav-item ${page === item.key ? "active" : ""}`}
                onClick={() => go(item.key)}
              >
                <span className="nav-item-main">
                  <Icon />
                  <span>{item.label}</span>
                </span>
                {cnt ? (
                  <span className={`nav-badge num ${item.warn ? "warn" : ""}`}>{fmt(cnt)}</span>
                ) : null}
              </button>
            );
          })}

          <div className="nav-divider" />

          {UTIL_NAV.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.key}
                type="button"
                className={`nav-item ${page === item.key ? "active" : ""}`}
                onClick={() => go(item.key)}
              >
                <span className="nav-item-main">
                  <Icon />
                  <span>{item.label}</span>
                </span>
              </button>
            );
          })}
        </nav>

        <div className="sidebar-bottom">
          <ActorPick />
          <button
            type="button"
            className="theme-toggle"
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            aria-label="تبديل الوضع الليلي"
          >
            {theme === "dark" ? "☀ الوضع النهاري" : "☾ الوضع الليلي"}
          </button>
          <div className="dq-footer">
            <b>ثقة الأرقام:</b>{" "}
            <span className="num">
              {K.dq_checks_clean_pass}/{K.dq_checks_clean}
            </span>{" "}
            فحص تنضيف و
            <span className="num">
              {K.dq_checks_wh_pass}/{K.dq_checks_wh}
            </span>{" "}
            فحص warehouse عدّوا · كل رقم عليه tag
          </div>
        </div>
      </aside>

      <main className="main">
        <div className="container" key={theme}>
          <ActivePage go={go} />
        </div>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <OpsProvider>
      <Shell />
      <Toast />
    </OpsProvider>
  );
}
