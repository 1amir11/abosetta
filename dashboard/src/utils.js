import D from "./data.json";

export const fmt = (n, d = 0) =>
  n == null || Number.isNaN(+n)
    ? "—"
    : (+n).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d });

export const egp = (n) => (n == null || Number.isNaN(+n) ? "—" : `${fmt(n)} ج`);

export const pct = (x, d = 0) => (x == null || Number.isNaN(+x) ? "—" : `${fmt(x * 100, d)}%`);

export const short = (n) => {
  if (n == null || Number.isNaN(+n)) return "—";
  if (Math.abs(n) >= 1e6) return `${fmt(n / 1e6, 2)}M`;
  if (Math.abs(n) >= 1e3) return `${fmt(n / 1e3, 0)}K`;
  return fmt(n);
};

export const CH = {
  retail: "تجزئة",
  wholesale_credit: "جملة بالآجل",
};

export const ACTORS = {
  owner: "المالك",
  accountant: "المحاسب",
  sales: "المبيعات",
};

export const MONTH_LABELS = {
  "2026-10": "أكتوبر (جزئي)",
  "2026-11": "نوفمبر",
  "2026-12": "ديسمبر (10 أيام)",
};

export const monthLabel = (m) => MONTH_LABELS[m] || m;

export const famName = (f) => D.fam_label[f] || f;

export const tagOf = (t = "") =>
  t.startsWith("hypothesis") ? "hypothesis" : t.startsWith("scenario") ? "scenario" : "computed";

export const TAG_META = {
  computed: { label: "computed", tip: "محسوب من الداتا ومتراجع بطريقتين" },
  scenario: { label: "scenario", tip: "مبني على افتراض مكتوب (زي 30 يوم سداد أو نسبة زيادة)" },
  hypothesis: { label: "hypothesis", tip: "تفسير مرجّح من الداتا ومستني تأكيد المالك" },
};

const CHART_LIGHT = {
  teal: "#0f766e",
  tealSoft: "#5eead4",
  amber: "#d97706",
  indigo: "#6366f1",
  slate: "#94a3b8",
  red: "#dc2626",
  grid: "#eceae3",
  axis: "#7c786e",
  text2: "#3f3d38",
};

const CHART_DARK = {
  teal: "#2dd4bf",
  tealSoft: "#99f6e4",
  amber: "#f59e0b",
  indigo: "#818cf8",
  slate: "#64748b",
  red: "#f87171",
  grid: "#2b302e",
  axis: "#8f8c83",
  text2: "#c2c0b8",
};

// Mutated in place on theme switch; pages read it during render.
export const CHART_COLORS = { ...CHART_LIGHT };

export function applyTheme(theme) {
  Object.assign(CHART_COLORS, theme === "dark" ? CHART_DARK : CHART_LIGHT);
  document.documentElement.setAttribute("data-theme", theme);
}

export const SALE_UNITS = ["متر", "قطعة", "جرام", "كيلو", "علبة", "دستة", "لفة", "كيس"];

export const shortFamilyLabel = (s = "") => s.replace(/\s*\([^)]*\)/g, "").trim();

export function roundPrice(p) {
  if (!Number.isFinite(p) || p <= 0) return 0;
  if (p < 2) return Math.max(0.25, Math.round(p * 4) / 4);
  if (p < 10) return Math.round(p * 2) / 2;
  if (p < 100) return Math.round(p);
  return Math.round(p / 5) * 5;
}

export function getCreditLimit(row, dec, st) {
  const latest = dec("credit", row.party_id);
  if (latest?.decision === "set_limit" && latest.value) {
    const val = Number(latest.value);
    if (Number.isFinite(val) && val > 0) return { limit: val, isOwner: true };
  }
  if (latest && st?.log) {
    for (const entry of st.log) {
      if (entry.kind !== "credit" || entry.item_id !== row.party_id) continue;
      if (entry.decision === "reopen") break;
      if (entry.decision === "set_limit" && entry.value) {
        const val = Number(entry.value);
        if (Number.isFinite(val) && val > 0) return { limit: val, isOwner: true };
      }
    }
  }
  return { limit: row.suggested_limit, isOwner: false };
}

export function getCreditStatus(owed, limit) {
  const ratio = limit > 0 ? owed / limit : 0;
  if (owed > limit) return { key: "over", label: "فوق الحد", pill: "crit", ratio };
  if (ratio >= 0.8) return { key: "near", label: "قريب ≥80%", pill: "warn", ratio };
  return { key: "ok", label: "تمام", pill: "teal", ratio };
}

export function parseUnitsValue(raw) {
  if (!raw) return null;
  if (typeof raw === "object") return raw;
  try {
    const u = JSON.parse(raw);
    if (u && typeof u === "object" && u.unit && u.price != null) return u;
    return null;
  } catch {
    return null;
  }
}

export function formatUnitsValue(raw) {
  const u = parseUnitsValue(raw);
  if (!u) return raw || "";
  const p = Number(u.price);
  const per = Number(u.per_pack);
  const priceText = fmt(p, Number.isInteger(p) ? 0 : 2);
  const perText = fmt(per, Number.isInteger(per) ? 0 : 2);
  return `${priceText} ج / ${u.unit} (${perText} في الوحدة)`;
}
