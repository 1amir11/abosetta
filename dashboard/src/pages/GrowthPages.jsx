import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import D from "../data.json";
import {
  CHART_COLORS,
  CH,
  fmt,
  getCreditLimit,
  getCreditStatus,
  monthLabel,
  pct,
  short,
  shortFamilyLabel,
} from "../utils.js";
import { useOps } from "../components/OpsContext.jsx";
import { ActionBtn, CRE_LABELS, CreditQueue, CrossQueue, DecisionChip, OfflineHint, REP_LABELS } from "../components/Queues.jsx";
import { Callout, ChartCard, ChartTooltip, EvidenceTag, KpiCard, Money, PageHeader, Section } from "../components/Ui.jsx";

const K = D.kpi;
const W = D.work;

/* ==================== Credit Limits Page ==================== */
export function CreditPage() {
  const { dec, st } = useOps();
  const [statusFilter, setStatusFilter] = useState("");

  const stats = useMemo(() => {
    let totalOwed = 0;
    let aboveMonthCount = 0;
    let zeroOwedCount = 0;
    let overCount = 0;
    let nearCount = 0;
    let okCount = 0;
    let heldCount = 0;
    let overTotalOwed = 0;
    let excessAboveLimit = 0;
    let hasOwnerLimits = false;

    for (const r of W.credit) {
      totalOwed += r.owed;
      if (r.owed > r.monthly) aboveMonthCount += 1;
      if (r.owed === 0) zeroOwedCount += 1;

      const { limit, isOwner } = getCreditLimit(r, dec, st);
      if (isOwner) hasOwnerLimits = true;
      const status = getCreditStatus(r.owed, limit);
      const d = dec("credit", r.party_id);
      if (d?.decision === "hold") heldCount += 1;

      if (status.key === "over") {
        overCount += 1;
        overTotalOwed += r.owed;
        excessAboveLimit += Math.max(0, r.owed - limit);
      } else if (status.key === "near") {
        nearCount += 1;
      } else {
        okCount += 1;
      }
    }

    return {
      totalOwed,
      aboveMonthCount,
      zeroOwedCount,
      overCount,
      nearCount,
      okCount,
      heldCount,
      overTotalOwed,
      excessAboveLimit,
      hasOwnerLimits,
    };
  }, [dec, st]);

  return (
    <>
      <PageHeader
        kicker="حدود الآجل · الجملة"
        title={
          <>
            عملاء الجملة عليهم <span className="num">{fmt(stats.totalOwed)}</span> ج —{" "}
            <span className="num">{fmt(stats.aboveMonthCount)}</span> منهم فوق شهر من مشترياتهم
          </>
        }
        subtitle={
          <>
            الحد المقترح = شهر من مشترياته؛ المالك يغيّره —{" "}
            <strong className="num">{fmt(stats.overCount)}</strong> عميل حاليًا فوق الحد الفعّال.
          </>
        }
        meta={
          <>
            <span className="num">{fmt(W.credit.length)}</span> عميل آجل · نافذة{" "}
            <span className="num">{W.window_days}</span> يوم
          </>
        }
      />

      <div className="grid g4">
        <KpiCard
          label="إجمالي آجل الجملة"
          value={stats.totalOwed}
          isMoney
          tag="computed"
          sub={
            <>
              <span className="num">{fmt(W.credit.length)}</span> عميل ·{" "}
              <span className="num">{fmt(stats.zeroOwedCount)}</span> رصيدهم 0
            </>
          }
        />
        <KpiCard
          label="عملاء فوق الحد"
          value={stats.overCount}
          tone="crit"
          tag={stats.hasOwnerLimits ? "computed" : "scenario"}
          active={statusFilter === "over"}
          onClick={() => setStatusFilter((prev) => (prev === "over" ? "" : "over"))}
          sub={
            <>
              إجمالي مديونيتهم <span className="num">{fmt(stats.overTotalOwed)}</span> ج
            </>
          }
        />
        <KpiCard
          label="الزيادة فوق الحدود"
          value={stats.excessAboveLimit}
          isMoney
          tone="warn"
          tag={stats.hasOwnerLimits ? "computed" : "scenario"}
          sub={
            <>
              المطلوب يتغطّى من أصل <span className="num">{fmt(stats.overTotalOwed)}</span> ج
            </>
          }
        />
        <KpiCard
          label="قريب من الحد (≥80%)"
          value={stats.nearCount}
          tag="scenario"
          active={statusFilter === "near"}
          onClick={() => setStatusFilter((prev) => (prev === "near" ? "" : "near"))}
          sub={
            <>
              تمام: <span className="num">{fmt(stats.okCount)}</span> · موقوف:{" "}
              <span className="num">{fmt(stats.heldCount)}</span>
            </>
          }
        />
      </div>

      <div style={{ marginTop: 14 }}>
        <Callout tone="info">
          <strong>قاعدة الحد المقترح:</strong> الحد المقترح = شهر من مشترياته (متوسط آخر{" "}
          <span className="num">{W.window_days}</span> يوم مقرّب لأقرب{" "}
          <span className="num">1,000</span> ج)؛ المالك يغيّره أو يوقف الآجل ويوصّل التنبيه على n8n.
        </Callout>
      </div>

      <Section
        title={`حدود عملاء الجملة (${fmt(W.credit.length)})`}
        subtitle="مرتبين من أعلى مديونية — الشريط بيقارن الرصيد المستحق بالحد الفعّال"
        right={<EvidenceTag tag="scenario" customTip="الحد المقترح scenario وأرصدة المديونية computed" />}
      >
        <CreditQueue statusFilter={statusFilter} onStatusFilterChange={setStatusFilter} />
      </Section>
    </>
  );
}

/* ==================== Cross-Sell Page ==================== */
export function CrossSellPage() {
  const [pairFilter, setPairFilter] = useState(null);

  const concData = useMemo(
    () =>
      D.concentration.map((c) => ({
        channel: CH[c.channel] || c.channel,
        top1: +(c.top1_share * 100).toFixed(1),
        top3: +(c.top3_share * 100).toFixed(1),
        top5: +(c.top5_share * 100).toFixed(1),
      })),
    []
  );

  const pairs = useMemo(
    () =>
      W.pairs.map((p) => {
        const aShort = shortFamilyLabel(p.a_label);
        const bShort = shortFamilyLabel(p.b_label);
        const bGivenAHigher = p.p_b_given_a >= p.p_a_given_b;
        const mainFrom = bGivenAHigher ? aShort : bShort;
        const mainTo = bGivenAHigher ? bShort : aShort;
        const mainProb = bGivenAHigher ? p.p_b_given_a : p.p_a_given_b;
        return { ...p, aShort, bShort, mainFrom, mainTo, mainProb };
      }),
    []
  );

  return (
    <>
      <PageHeader
        kicker="فرص بيع · تحليل السلة والتركّز"
        title={
          <>
            فرص البيع المتقاطع (<span className="num">{fmt(W.cross.length)}</span> عميل)
          </>
        }
        subtitle={
          <>
            أعلى <span className="num">{fmt(pairs.length)}</span> زوج عائلات بيتباعوا سوا في نفس الفاتورة — مع متابعة
            تركّز العملاء في الجملة والتجزئة.
          </>
        }
        meta={
          <>
            نافذة <span className="num">{W.window_days}</span> يوم
          </>
        }
      />

      <Section
        title="أزواج العائلات اللي بتتباع سوا"
        subtitle="اضغط على أي زوج عشان تفلتر فرص العملاء تحت — lift > 1 يعني بيتباعوا مع بعض أكتر من الصدفة"
        right={<EvidenceTag tag="computed" />}
      >
        <div className="pairs-grid">
          {pairs.map((p) => {
            const active = pairFilter && pairFilter.a === p.a && pairFilter.b === p.b;
            return (
              <button
                type="button"
                key={`${p.a}-${p.b}`}
                className={`card card-interactive pair-card ${active ? "active-filter" : ""}`}
                onClick={() => setPairFilter((prev) => (prev && prev.a === p.a && prev.b === p.b ? null : p))}
              >
                <div className="pair-flow">
                  <span title={p.b_label}>{p.mainFrom}</span>
                  <span className="pair-arrow">←</span>
                  <span title={p.a_label}>{p.mainTo}</span>
                </div>
                <div className="pair-stats">
                  <span className="pill indigo">
                    lift <span className="num">{fmt(p.lift, 2)}</span>
                  </span>
                  <span className="pill teal num">{pct(p.mainProb)}</span>
                  <span className="pair-together">
                    <span className="num">{fmt(p.together)}</span> فاتورة سوا
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      </Section>

      <div className="grid g2 section">
        <ChartCard
          title="تركّز المبيعات حسب القناة"
          subtitle="نسبة أكبر عميل / أكبر 3 / أكبر 5 من إجمالي القناة"
          tag="computed"
          height={215}
        >
          <BarChart data={concData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid stroke={CHART_COLORS.grid} strokeDasharray="3 3" vertical={false} />
            <XAxis
              dataKey="channel"
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 12.5, fill: CHART_COLORS.axis }}
            />
            <YAxis
              unit="%"
              domain={[0, 100]}
              axisLine={false}
              tickLine={false}
              width={44}
              tick={{ fontSize: 12, fill: CHART_COLORS.axis }}
            />
            <Tooltip content={<ChartTooltip unit="%" decimals={0} />} />
            <Legend wrapperStyle={{ fontSize: 12, paddingTop: 4 }} />
            <Bar
              isAnimationActive={false}
              dataKey="top1"
              name="أكبر عميل"
              fill={CHART_COLORS.amber}
              radius={[6, 6, 0, 0]}
              maxBarSize={36}
            />
            <Bar
              isAnimationActive={false}
              dataKey="top3"
              name="أكبر 3 عملاء"
              fill={CHART_COLORS.teal}
              radius={[6, 6, 0, 0]}
              maxBarSize={36}
            />
            <Bar
              isAnimationActive={false}
              dataKey="top5"
              name="أكبر 5 عملاء"
              fill={CHART_COLORS.indigo}
              radius={[6, 6, 0, 0]}
              maxBarSize={36}
            />
          </BarChart>
        </ChartCard>

        <div className="card" style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 10 }}>
          <div className="chart-head" style={{ marginBottom: 0 }}>
            <div>
              <div className="chart-title">توزيع الشرايح وخطر التركّز</div>
              <div className="chart-sub">
                أكبر عميل جملة = <span className="num">{pct(K.wholesale_top1_share)}</span> · تجزئة ={" "}
                <span className="num">{pct(K.retail_top1_share)}</span>
              </div>
            </div>
            <EvidenceTag tag="computed" />
          </div>
          <div className="table-wrap" style={{ boxShadow: "none" }}>
            <table>
              <thead>
                <tr>
                  <th>القناة</th>
                  <th>الشريحة</th>
                  <th className="n">العملاء</th>
                  <th className="n">المبيعات</th>
                </tr>
              </thead>
              <tbody>
                {D.rfm_segments.map((s) => (
                  <tr key={`${s.channel}-${s.segment}`}>
                    <td>{CH[s.channel] || s.channel}</td>
                    <td>
                      <span
                        className={`pill ${
                          s.segment === "Top" ? "teal" : s.segment === "Low/At risk" ? "warn" : ""
                        }`}
                      >
                        {s.segment}
                      </span>
                    </td>
                    <td className="n num">{fmt(s.parties)}</td>
                    <td className="n">
                      <Money value={s.value} curClass="" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <Section
        title={`فرص البيع لكل عميل (${fmt(W.cross.length)})`}
        subtitle="مرتبة حسب قيمة مشتريات العميل — التوصية hypothesis للتجربة في المكالمة أو الزيارة الجاية"
        right={<EvidenceTag tag="hypothesis" />}
      >
        <CrossQueue pairFilter={pairFilter} onClearPairFilter={() => setPairFilter(null)} />
      </Section>
    </>
  );
}

/* ==================== Sales Reps Page ==================== */
const SHORT_MONTH = {
  "2026-10": "أكتوبر",
  "2026-11": "نوفمبر",
  "2026-12": "ديسمبر",
};

export function RepsPage() {
  const { dec, decide, actor, live } = useOps();
  const [draft, setDraft] = useState({});

  const allMonths = useMemo(() => D.monthly.map((m) => m.month), []);

  const repCards = useMemo(
    () =>
      W.reps.map((r) => {
        const byMonth = Object.fromEntries(r.monthly.map((m) => [m.month, m.total]));
        const chartData = allMonths.map((m) => ({
          month: m,
          label: SHORT_MONTH[m] || m,
          total: byMonth[m] || 0,
        }));
        const latest = r.monthly[r.monthly.length - 1] || { month: allMonths[allMonths.length - 1], total: 0 };
        return { ...r, chartData, latest };
      }),
    [allMonths]
  );

  const topRep = W.reps[0];
  const secondRep = W.reps[1];

  return (
    <>
      <PageHeader
        kicker="المندوبين"
        title="مبيعات الأكواد والأهداف الشهرية"
        subtitle={
          <>
            السيستم فيه <span className="num">6</span> مندوبين بهدف <span className="num">0</span> ج، والفواتير خلال{" "}
            <span className="num">{W.window_days}</span> يوم بتحمل <span className="num">{W.reps.length}</span> أكواد فقط.
          </>
        }
        meta={
          <>
            <span className="num">{fmt(K.invoices_sale)}</span> فاتورة · <span className="num">{fmt(K.sales_total)}</span> ج
          </>
        }
      />

      <OfflineHint />

      {live && actor && actor !== "owner" && (
        <div style={{ marginTop: 12 }}>
          <Callout tone="warn">تحديد الأهداف الشهرية للمالك فقط — اختار «المالك» من الشريط الجانبي.</Callout>
        </div>
      )}

      <div className="grid g2 section">
        {repCards.map((r) => {
          const d = dec("reps", r.salesCode);
          const target = d?.decision === "set_target" && d.value ? Number(d.value) : 0;
          const progress = target > 0 ? r.latest.total / target : 0;
          const draftVal = draft[r.salesCode] ?? "";
          const draftNum = Number(draftVal);

          return (
            <div className="card rep-card" key={r.salesCode}>
              <div className="rep-head">
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span className="rep-code mono">{r.salesCode}</span>
                  <span className={`pill ${r.share >= 0.5 ? "teal" : ""}`}>
                    حصة <span className="num">{pct(r.share, 1)}</span>
                  </span>
                </div>
                <EvidenceTag tag="computed" />
              </div>

              <div className="rep-stats">
                <div>
                  <span className="rep-stat-label">إجمالي المبيعات</span>
                  <strong className="rep-stat-val">
                    <Money value={r.value} curClass="kpi-cur" />
                  </strong>
                </div>
                <div>
                  <span className="rep-stat-label">الفواتير</span>
                  <strong className="rep-stat-val num">{fmt(r.invoices)}</strong>
                </div>
                <div>
                  <span className="rep-stat-label">العملاء</span>
                  <strong className="rep-stat-val num">{fmt(r.customers)}</strong>
                </div>
              </div>

              <div className="rep-chart-wrap" dir="ltr">
                <ResponsiveContainer width="100%" height={135}>
                  <BarChart data={r.chartData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                    <CartesianGrid stroke={CHART_COLORS.grid} strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="label"
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 11.5, fill: CHART_COLORS.axis }}
                    />
                    <YAxis
                      tickFormatter={short}
                      axisLine={false}
                      tickLine={false}
                      width={44}
                      tick={{ fontSize: 11, fill: CHART_COLORS.axis }}
                    />
                    <Tooltip content={<ChartTooltip />} />
                    <Bar
                      isAnimationActive={false}
                      dataKey="total"
                      name="المبيعات"
                      fill={r.share >= 0.5 ? CHART_COLORS.teal : CHART_COLORS.indigo}
                      radius={[5, 5, 0, 0]}
                      maxBarSize={42}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>

              <div className="rep-target-box">
                <div className="rep-target-head">
                  <span>
                    الشهر الحالي — {monthLabel(r.latest.month)}:{" "}
                    <strong className="num">{fmt(r.latest.total)}</strong> ج
                  </span>
                  {target > 0 ? (
                    <span className="pill teal num">{pct(progress)} من الهدف</span>
                  ) : (
                    <span className="pill warn">مفيش هدف — المالك يحدده</span>
                  )}
                </div>

                {target > 0 && (
                  <>
                    <div className="progress-track" style={{ height: 6 }}>
                      <div
                        className="progress-fill"
                        style={{ width: `${Math.min(100, progress * 100)}%` }}
                      />
                    </div>
                    <div style={{ fontSize: 12, color: "var(--muted)" }}>
                      الهدف الشهري المحدد: <strong className="num">{fmt(target)}</strong> ج
                    </div>
                  </>
                )}

                <DecisionChip kind="reps" id={r.salesCode} labels={REP_LABELS} />

                {live && (
                  <div className="rep-target-form">
                    <input
                      className="input num"
                      style={{ flex: 1, minWidth: 120 }}
                      type="number"
                      min="1"
                      step="1000"
                      placeholder={target > 0 ? `تعديل الهدف (${fmt(target)})` : "الهدف الشهري (ج)"}
                      aria-label={`الهدف الشهري لـ ${r.salesCode}`}
                      value={draftVal}
                      onChange={(e) => setDraft((p) => ({ ...p, [r.salesCode]: e.target.value }))}
                    />
                    <ActionBtn
                      variant="primary"
                      disabled={!draftVal || !Number.isFinite(draftNum) || draftNum <= 0}
                      onClick={async () => {
                        const res = await decide("reps", r.salesCode, "set_target", { value: draftNum });
                        if (res && res.ok !== false) {
                          setDraft((p) => ({ ...p, [r.salesCode]: "" }));
                        }
                      }}
                    >
                      حدّد الهدف
                    </ActionBtn>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      <div className="section">
        <Callout tone="info">
          <strong>ملاحظة مهمّة على بيانات المندوبين:</strong> السيستم متسجل فيه <span className="num">6</span> مندوبين
          كلهم بهدف <span className="num">0</span> ج، لكن فواتير المبيعات الفعلية خلال الـ{" "}
          <span className="num">{W.window_days}</span> يوم بتحمل <span className="num">{W.reps.length}</span> أكواد
          بس:{" "}
          {topRep && (
            <>
              <span className="mono">{topRep.salesCode}</span> محقق أغلب المبيعات بـ{" "}
              <strong className="num">{fmt(topRep.value)}</strong> ج في{" "}
              <span className="num">{fmt(topRep.invoices)}</span> فاتورة لـ{" "}
              <span className="num">{fmt(topRep.customers)}</span> عميل (
              <span className="num">{pct(topRep.share, 1)}</span>)،
            </>
          )}{" "}
          {secondRep && (
            <>
              و<span className="mono">{secondRep.salesCode}</span> محقق{" "}
              <strong className="num">{fmt(secondRep.value)}</strong> ج في{" "}
              <span className="num">{fmt(secondRep.invoices)}</span> فاتورة لـ{" "}
              <span className="num">{fmt(secondRep.customers)}</span> عميل (
              <span className="num">{pct(secondRep.share, 1)}</span>)
            </>
          )}
          ، وباقي الفواتير على {W.reps.slice(2).map((x) => `${x.salesCode} (${fmt(x.value)} ج)`).join(" و ")}.{" "}
          <EvidenceTag tag="computed" />
        </Callout>
      </div>
    </>
  );
}
