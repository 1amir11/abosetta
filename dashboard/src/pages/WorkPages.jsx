import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Tooltip, XAxis, YAxis } from "recharts";
import D from "../data.json";
import { CHART_COLORS, fmt, pct, short } from "../utils.js";
import {
  BASIS_META,
  CollectionQueue,
  NameQueue,
  PriceQueue,
  STAGE_META,
} from "../components/Queues.jsx";
import { Callout, ChartCard, ChartTooltip, EvidenceTag, KpiCard, Money, PageHeader, Section } from "../components/Ui.jsx";

const K = D.kpi;
const W = D.work;

/* ==================== 2. Collection ==================== */
export function CollectionPage() {
  const [stage, setStage] = useState("");
  const totalOutstanding = K.outstanding_retail + K.outstanding_wholesale;

  const stages = useMemo(
    () =>
      ["call", "second", "first", "new"].map((key) => {
        const rows = W.collection.filter((r) => r.stage === key);
        const amount = rows.reduce((acc, r) => acc + r.outstanding, 0);
        return { key, count: rows.length, amount, meta: STAGE_META[key] };
      }),
    []
  );

  const stageTone = { call: "crit", second: "warn", first: "info", new: "" };

  return (
    <>
      <PageHeader
        kicker="التحصيل"
        title="تحصيل المديونيات المفتوحة"
        subtitle={
          <>
            مفيش تاريخ استحقاق متسجل في الفواتير — المراحل محسوبة بعمر الفاتورة على افتراض 30 يوم سداد، وأكبر 3 مديونين عليهم{" "}
            <span className="num">{pct(K.top3_share_outstanding)}</span> من المبلغ.
          </>
        }
        meta={
          <>
            <span className="num">{fmt(K.open_invoices)}</span> فاتورة · <span className="num">{fmt(totalOutstanding)}</span> ج
          </>
        }
      />

      <div className="grid g4">
        {stages.map((s) => (
          <KpiCard
            key={s.key}
            label={s.meta.label}
            value={s.amount}
            isMoney
            tag="scenario"
            tone={s.key === "call" ? "crit" : s.key === "second" ? "warn" : ""}
            className={`stage-card ${stageTone[s.key]}`}
            active={stage === s.key}
            onClick={() => setStage((prev) => (prev === s.key ? "" : s.key))}
            sub={
              <>
                <span className="num">{fmt(s.count)}</span> فاتورة مفتوحة
              </>
            }
          />
        ))}
      </div>

      <Section
        title="طابور التحصيل"
        subtitle="الأقدم أولًا — «ابعت تذكير واتساب» بيفتح واتساب على رقم العميل والرسالة جاهزة، والوعد بيرجع يوم ميعاده، والتحصيل بيروح سجل المحاسب"
        right={<EvidenceTag tag="computed" customTip="مبالغ الفواتير computed وتصنيف المرحلة scenario" />}
      >
        <CollectionQueue stage={stage} onStageChange={setStage} />
      </Section>
    </>
  );
}

/* ==================== 3. Pricing ==================== */
export function PricesPage() {
  const [basis, setBasis] = useState("");

  const counts = useMemo(
    () => ({
      sold: W.prices.filter((r) => r.basis === "sold").length,
      unit: W.prices.filter((r) => r.basis === "unit").length,
      markup: W.prices.filter((r) => r.basis === "markup").length,
    }),
    []
  );

  return (
    <>
      <PageHeader
        kicker="التسعير"
        title="تسعير أصناف الكتالوج"
        subtitle={`الـ ${fmt(K.products)} صنف في الكتالوج كلهم من غير سعر بيع في السيستم، فمفيش هامش ربح محسوب لحد دلوقتي.`}
        meta={`مطلوب موافقة المالك`}
      />

      <div className="grid g3">
        <KpiCard
          label={BASIS_META.sold.label}
          value={counts.sold}
          tag="computed"
          active={basis === "sold"}
          onClick={() => setBasis((prev) => (prev === "sold" ? "" : "sold"))}
          sub="وسيط سعر البيع الفعلي قريب من التكلفة"
        />
        <KpiCard
          label={BASIS_META.unit.label}
          value={counts.unit}
          tag="scenario"
          tone="warn"
          active={basis === "unit"}
          onClick={() => setBasis((prev) => (prev === "unit" ? "" : "unit"))}
          sub="اتباع بأقل من التكلفة (بكرة مقابل متر)"
        />
        <KpiCard
          label={BASIS_META.markup.label}
          value={counts.markup}
          tag="scenario"
          active={basis === "markup"}
          onClick={() => setBasis((prev) => (prev === "markup" ? "" : "markup"))}
          sub={
            <>
              معامل <span className="num">{fmt(W.markup, 2)}×</span> (وسيط{" "}
              <span className="num">{W.markup_n}</span> صنف متسق)
            </>
          }
        />
      </div>

      <div style={{ marginTop: 14 }}>
        <Callout tone="warn">
          <strong>توضيح اختلاف الوحدة:</strong> مثال «ستان 4سم» تكلفته المسجلة{" "}
          <span className="num">32,300</span> ج واتباع بوسيط <span className="num">100</span> ج — ده مش بيع بخسارة،
          غالبًا التكلفة لبكرة كاملة والبيع بالمتر. راجع الوحدة قبل اعتماد السعر.
        </Callout>
      </div>

      <Section title="طابور الأسعار" subtitle="الأسعار والوحدات المعتمدة بتتحفظ في approved_prices.csv">
        <PriceQueue basis={basis} onBasisChange={setBasis} />
      </Section>
    </>
  );
}

/* ==================== 4. Catalog ==================== */
const MATCH_META = {
  exact: { label: "مطابقة بالظبط", get color() { return CHART_COLORS.teal; } },
  fuzzy: { label: "مطابقة بالتشابه", get color() { return CHART_COLORS.tealSoft; } },
  family_only: { label: "اتعرفت العائلة بس", get color() { return CHART_COLORS.indigo; } },
  unresolved: { label: "مش واضح", get color() { return CHART_COLORS.amber; } },
};

const shortFamilyLabel = (s = "") => s.replace(/\s*\([^)]*\)/g, "").trim();

export function CatalogPage() {
  const matchItems = useMemo(() => {
    const order = ["exact", "fuzzy", "family_only", "unresolved"];
    const byMethod = Object.fromEntries(D.match.map((m) => [m.method, m]));
    return order.map((k) => ({ ...byMethod[k], meta: MATCH_META[k] })).filter((x) => x.method);
  }, []);

  const topFamilies = useMemo(
    () =>
      D.families.slice(0, 8).map((f) => ({
        ...f,
        shortName: shortFamilyLabel(f.label),
      })),
    []
  );

  return (
    <>
      <PageHeader
        kicker="الأصناف"
        title="ربط أسماء الفواتير بالكتالوج"
        subtitle={`كل بنود الفواتير (${fmt(K.lines)} بند بـ ${fmt(K.distinct_names)} اسم مختلف) مكتوبة بالإيد ومش مربوطة بصنف — ${fmt(D.review_count)} اسم مستني مراجعة.`}
        meta={`${fmt(K.families)} عائلة`}
      />

      <div className="card">
        <div className="chart-head" style={{ marginBottom: 6 }}>
          <div>
            <div className="chart-title">تغطية الربط من إجمالي قيمة المبيعات</div>
            <div className="chart-sub">نسبة القيمة اللي اتعرّف صنفها أو عائلته من البنود المسجلة</div>
          </div>
          <EvidenceTag tag="computed" />
        </div>

        <div className="coverage-bar" role="img" aria-label="توزيع مطابقة أسماء الأصناف">
          {matchItems.map((m) => (
            <div
              key={m.method}
              className="coverage-seg"
              style={{ width: `${m.value_share * 100}%`, background: m.meta.color }}
              title={`${m.meta.label}: ${pct(m.value_share, 1)}`}
            />
          ))}
        </div>

        <div className="coverage-legend">
          {matchItems.map((m) => (
            <div className="coverage-item" key={m.method}>
              <div className="coverage-item-head">
                <span className="chart-tooltip-dot" style={{ background: m.meta.color }} />
                <span>{m.meta.label}</span>
              </div>
              <div className="coverage-item-pct num">{pct(m.value_share, 1)}</div>
              <div className="coverage-item-sub">
                <span className="num">{fmt(m.lines)}</span> بند · <span className="num">{fmt(m.distinct_names)}</span> اسم
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="section">
        <ChartCard
          title="أعلى 8 عائلات في المبيعات"
          subtitle="بالجنيه على البنود المسجلة"
          tag="computed"
          height={310}
        >
          <BarChart data={topFamilies} layout="vertical" margin={{ top: 4, right: 16, left: 16, bottom: 4 }}>
            <CartesianGrid stroke={CHART_COLORS.grid} strokeDasharray="3 3" horizontal={false} />
            <XAxis
              type="number"
              tickFormatter={short}
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 12, fill: CHART_COLORS.axis }}
            />
            <YAxis
              type="category"
              dataKey="shortName"
              orientation="right"
              width={205}
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 12, fill: CHART_COLORS.text2 }}
            />
            <Tooltip
              content={
                <ChartTooltip
                  labelFormatter={(lbl) => {
                    const found = topFamilies.find((f) => f.shortName === lbl);
                    return found ? found.label : lbl;
                  }}
                />
              }
            />
            <Bar
              isAnimationActive={false}
              dataKey="value"
              name="المبيعات"
              fill={CHART_COLORS.teal}
              radius={[6, 0, 0, 6]}
              barSize={20}
            />
          </BarChart>
        </ChartCard>
      </div>

      <Section
        title={`طابور مراجعة الأسماء (${fmt(D.review_count)})`}
        subtitle="القرار بيتسجل في mapping_overrides.csv ويتطبق في تشغيل الربط الجاي"
      >
        <NameQueue />
      </Section>
    </>
  );
}

/* ==================== 6. Stock ==================== */
export function StockPage() {
  const maxRatio = useMemo(
    () => Math.max(1, ...W.stock_family.map((r) => r.sold_to_purchased_ratio || 0)),
    []
  );

  const signalOf = (ratio) => {
    if (ratio == null) return { label: "مفيش شراء مسجّل", pill: "", bar: "" };
    if (ratio >= 2) return { label: "راجع الشراء الأول", pill: "teal", bar: "" };
    if (ratio < 1) return { label: "غالبًا راكد", pill: "warn", bar: "warn" };
    return { label: "متوازن", pill: "", bar: "" };
  };

  return (
    <>
      <PageHeader
        kicker="المخزون"
        title="تقدير حركة المخزون بالعائلات"
        subtitle="لحد ما خصم المخزون مع الفواتير يتفعّل، المؤشر ده بيقارن قيمة البيع بتكلفة الشراء لكل عائلة."
        meta={
          <>
            رصيد دفتري <span className="num">{fmt(K.stock_value_book)}</span> ج
          </>
        }
      />

      <Callout tone="warn">
        <strong>تنبيه مهم: المخزون المعروض تقديري.</strong> من أصل{" "}
        <span className="num">{fmt(K.stock_moves)}</span> حركة مخزون، فيه{" "}
        <strong className="num">{K.stock_sale_moves}</strong> حركة بيع. الرصيد الدفتري (
        <span className="num">{fmt(K.stock_value_book)}</span> ج) يساوي تقريبًا كل اللي اتشرى (
        <span className="num">{fmt(K.purchases_total)}</span> ج) ومينفعش يتاخد عليه قرار شراء لوحده.{" "}
        <EvidenceTag tag="computed" />
      </Callout>

      <Section
        title="إشارة الشراء لكل عائلة"
        subtitle="النسبة = قيمة البيع (بسعر البيع) ÷ تكلفة الشراء — مؤشر حركة وليس رصيد بالكمية"
        right={<EvidenceTag tag="scenario" />}
      >
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>العائلة</th>
                <th className="n">اشترينا (تكلفة)</th>
                <th className="n">بعنا (سعر بيع)</th>
                <th className="n">بنود البيع</th>
                <th className="n">النسبة</th>
                <th>الإشارة</th>
              </tr>
            </thead>
            <tbody>
              {W.stock_family.map((r) => {
                const sig = signalOf(r.sold_to_purchased_ratio);
                const pctWidth =
                  r.sold_to_purchased_ratio != null
                    ? Math.min(100, (100 * r.sold_to_purchased_ratio) / maxRatio)
                    : 0;
                return (
                  <tr key={r.family}>
                    <td>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <span className="pill mono">{r.family}</span>
                        <span>{r.family_name}</span>
                      </div>
                    </td>
                    <td className="n">
                      <Money value={r.purchased_cost} curClass="" />
                    </td>
                    <td className="n">
                      <Money value={r.sold_revenue} curClass="" />
                    </td>
                    <td className="n num">{fmt(r.lines_sold)}</td>
                    <td className="n">
                      <div className="ratio-cell">
                        <div className="ratio-track">
                          <div className={`ratio-fill ${sig.bar}`} style={{ width: `${pctWidth}%` }} />
                        </div>
                        <strong className="num">
                          {r.sold_to_purchased_ratio == null ? "—" : `${fmt(r.sold_to_purchased_ratio, 2)}×`}
                        </strong>
                      </div>
                    </td>
                    <td>
                      <span className={`pill ${sig.pill}`}>{sig.label}</span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Section>
    </>
  );
}
