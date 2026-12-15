import { ResponsiveContainer } from "recharts";
import { TAG_META, fmt, tagOf } from "../utils.js";

/* ==================== Inline SVG Icons ==================== */
const Svg = ({ children, size = 18, className = "" }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="1.8"
    strokeLinecap="round"
    strokeLinejoin="round"
    className={className}
    aria-hidden="true"
  >
    {children}
  </svg>
);

export const Icons = {
  overview: () => (
    <Svg>
      <rect x="3" y="3" width="7" height="9" rx="1.5" />
      <rect x="14" y="3" width="7" height="5" rx="1.5" />
      <rect x="14" y="12" width="7" height="9" rx="1.5" />
      <rect x="3" y="16" width="7" height="5" rx="1.5" />
    </Svg>
  ),
  collection: () => (
    <Svg>
      <rect x="2" y="5" width="20" height="14" rx="2" />
      <line x1="2" y1="10" x2="22" y2="10" />
      <line x1="6" y1="15" x2="10" y2="15" />
    </Svg>
  ),
  credit: () => (
    <Svg>
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z" />
      <path d="M9 12h6" />
      <path d="M12 9v6" />
    </Svg>
  ),
  cross: () => (
    <Svg>
      <path d="M6 3h12l4 6-10 13L2 9Z" />
      <path d="M11 3 8 9l4 13 4-13-3-6" />
      <path d="M2 9h20" />
    </Svg>
  ),
  reps: () => (
    <Svg>
      <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="m16 11 2 2 4-4" />
    </Svg>
  ),
  prices: () => (
    <Svg>
      <path d="M12 2H6a2 2 0 0 0-2 2v6l9.5 9.5a2 2 0 0 0 2.8 0l4.2-4.2a2 2 0 0 0 0-2.8L12 2Z" />
      <circle cx="8.5" cy="8.5" r="1" fill="currentColor" stroke="none" />
    </Svg>
  ),
  catalog: () => (
    <Svg>
      <path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z" />
      <path d="m3.3 7 8.7 5 8.7-5" />
      <path d="M12 22V12" />
    </Svg>
  ),
  customers: () => (
    <Svg>
      <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M22 21v-2a4 4 0 0 0-3-3.87" />
      <path d="M16 3.13a4 4 0 0 1 0 7.75" />
    </Svg>
  ),
  stock: () => (
    <Svg>
      <path d="M3 21V9l9-6 9 6v12" />
      <path d="M9 21v-7h6v7" />
      <path d="M9 10h6" />
    </Svg>
  ),
  automation: () => (
    <Svg>
      <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" />
    </Svg>
  ),
  data: () => (
    <Svg>
      <ellipse cx="12" cy="5" rx="9" ry="3" />
      <path d="M3 5v14a9 3 0 0 0 18 0V5" />
      <path d="M3 12a9 3 0 0 0 18 0" />
    </Svg>
  ),
  arrowLeft: (size = 15) => (
    <Svg size={size}>
      <path d="M19 12H5" />
      <path d="m12 19-7-7 7-7" />
    </Svg>
  ),
  search: () => (
    <Svg size={15}>
      <circle cx="11" cy="11" r="8" />
      <path d="m21 21-4.3-4.3" />
    </Svg>
  ),
  alert: () => (
    <Svg size={18}>
      <path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z" />
      <path d="M12 9v4" />
      <path d="M12 17h.01" />
    </Svg>
  ),
  info: () => (
    <Svg size={18}>
      <circle cx="12" cy="12" r="10" />
      <path d="M12 16v-4" />
      <path d="M12 8h.01" />
    </Svg>
  ),
  download: () => (
    <Svg size={15}>
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="7 10 12 15 17 10" />
      <line x1="12" y1="15" x2="12" y2="3" />
    </Svg>
  ),
  menu: () => (
    <Svg size={18}>
      <line x1="4" y1="6" x2="20" y2="6" />
      <line x1="4" y1="12" x2="20" y2="12" />
      <line x1="4" y1="18" x2="20" y2="18" />
    </Svg>
  ),
  close: () => (
    <Svg size={18}>
      <path d="M18 6 6 18" />
      <path d="m6 6 12 12" />
    </Svg>
  ),
  play: () => (
    <Svg size={14}>
      <polygon points="6 3 20 12 6 21 6 3" />
    </Svg>
  ),
};

/* ==================== Core Display Components ==================== */

export function EvidenceTag({ tag = "computed", customTip }) {
  const k = tagOf(tag);
  const meta = TAG_META[k] || TAG_META.computed;
  return (
    <span className={`ev-tag ${k}`} title={customTip || meta.tip}>
      <span className="ev-dot" />
      {meta.label}
    </span>
  );
}

export function Money({ value, decimals = 0, curClass = "kpi-cur" }) {
  if (value == null || Number.isNaN(+value)) return <span>—</span>;
  return (
    <span>
      <span className="num">{fmt(value, decimals)}</span>{" "}
      <span className={curClass}>ج</span>
    </span>
  );
}

export function KpiCard({
  label,
  value,
  isMoney = false,
  sub,
  tag = "computed",
  tone = "",
  className = "",
  onClick,
  active = false,
}) {
  const TagEl = onClick ? "button" : "div";
  return (
    <TagEl
      type={onClick ? "button" : undefined}
      onClick={onClick}
      className={`card kpi ${tone} ${onClick ? "card-interactive" : ""} ${active ? "active-filter" : ""} ${className}`}
    >
      <div className="kpi-top">
        <span className="kpi-label">{label}</span>
        {tag && <EvidenceTag tag={tag} />}
      </div>
      <div className="kpi-val">
        {isMoney ? <Money value={value} /> : <span className="num">{value}</span>}
      </div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </TagEl>
  );
}

export function PageHeader({ kicker, title, subtitle, meta }) {
  return (
    <header className="page-head">
      <div>
        {kicker && <div className="page-kicker">{kicker}</div>}
        <h1 className="page-title">{title}</h1>
        {subtitle && <p className="page-sub">{subtitle}</p>}
      </div>
      {meta && <div className="page-meta">{meta}</div>}
    </header>
  );
}

export function Section({ title, subtitle, right, children, className = "" }) {
  return (
    <section className={`section ${className}`}>
      {(title || subtitle || right) && (
        <div className="section-head">
          <div>
            {title && <h2 className="section-title">{title}</h2>}
            {subtitle && <p className="section-sub">{subtitle}</p>}
          </div>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

export function Callout({ tone = "info", children }) {
  return (
    <div className={`callout ${tone}`}>
      {tone === "warn" ? Icons.alert() : Icons.info()}
      <div>{children}</div>
    </div>
  );
}

export function ChartTooltip({ active, payload, label, labelFormatter, unit = "ج", decimals = 0 }) {
  if (!active || !payload || !payload.length) return null;
  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-title">{labelFormatter ? labelFormatter(label) : label}</div>
      {payload.map((entry, idx) => (
        <div className="chart-tooltip-row" key={entry.dataKey || idx}>
          <span className="chart-tooltip-label">
            <span className="chart-tooltip-dot" style={{ background: entry.color || "var(--accent)" }} />
            {entry.name}
          </span>
          <b className="num">
            {fmt(entry.value, decimals)} {unit}
          </b>
        </div>
      ))}
    </div>
  );
}

export function ChartCard({ title, subtitle, tag, height = 270, children }) {
  return (
    <div className="card chart-card">
      <div className="chart-head">
        <div>
          <div className="chart-title">{title}</div>
          {subtitle && <div className="chart-sub">{subtitle}</div>}
        </div>
        {tag && <EvidenceTag tag={tag} />}
      </div>
      <div dir="ltr" style={{ width: "100%", height }}>
        <ResponsiveContainer width="100%" height="100%">
          {children}
        </ResponsiveContainer>
      </div>
    </div>
  );
}
