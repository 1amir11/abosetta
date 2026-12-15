import { useMemo } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Tooltip, XAxis, YAxis } from "recharts";
import D from "../data.json";
import { CHART_COLORS, fmt, getCreditLimit, monthLabel, pct, short } from "../utils.js";
import { useOps } from "../components/OpsContext.jsx";
import { ChartCard, ChartTooltip, EvidenceTag, Icons, KpiCard, PageHeader, Section } from "../components/Ui.jsx";
import { OwnerInbox } from "../components/Queues.jsx";

const K = D.kpi;
const W = D.work;

const SEV_RANK = { high: 0, medium: 1, low: 2 };

export default function OverviewPage({ go }) {
  const { dec, st, live } = useOps();
  const outstanding = K.outstanding_retail + K.outstanding_wholesale;

  const monthlyData = useMemo(
    () =>
      D.monthly.map((m) => ({
        ...m,
        label: monthLabel(m.month),
      })),
    []
  );

  const topAlerts = useMemo(
    () =>
      [...D.alerts]
        .sort((a, b) => (SEV_RANK[a.severity] ?? 9) - (SEV_RANK[b.severity] ?? 9))
        .slice(0, 4),
    []
  );

  const callUrgentCount = useMemo(
    () => W.collection.filter((r) => r.stage === "call").length,
    []
  );

  const queues = useMemo(() => {
    const creditInitialOver = W.credit.filter((r) => r.owed > r.suggested_limit);
    const creditOpenRows = W.credit.filter((r) => {
      const { limit } = getCreditLimit(r, dec, st);
      return r.owed > limit && dec("credit", r.party_id)?.decision !== "hold";
    });
    const creditOverOwed = creditOpenRows.reduce((acc, r) => acc + r.owed, 0);
    const creditDone = W.credit.filter((r) => !!dec("credit", r.party_id)).length;

    const standardItems = [
      {
        page: "collection",
        title: "التحصيل",
        rows: W.collection,
        kind: "collection",
        key: "invoice_id",
        hint: `${callUrgentCount} مكالمة عاجلة (+30 يوم)`,
      },
      {
        page: "prices",
        title: "التسعير",
        rows: W.prices,
        kind: "prices",
        key: "product_id",
        hint: `${W.prices.filter((r) => r.basis === "unit").length} صنف مراجعة وحدة`,
      },
      {
        page: "cross",
        title: "فرص بيع",
        rows: W.cross,
        kind: "cross",
        key: "party_id",
        hint: `من ${W.pairs.length} زوج عائلات`,
      },
      {
        page: "catalog",
        title: "تأكيد الأصناف",
        rows: W.names,
        kind: "names",
        key: "name_key",
        hint: "أسماء يدوية مستنية ربط",
      },
    ].map((q) => {
      const done = q.rows.reduce((acc, r) => (dec(q.kind, r[q.key]) ? acc + 1 : acc), 0);
      return { ...q, done, open: q.rows.length - done, total: q.rows.length };
    });

    const creditCard = {
      page: "credit",
      title: "حدود الآجل",
      kind: "credit",
      open: creditOpenRows.length,
      done: creditDone,
      total: Math.max(creditInitialOver.length, creditDone),
      hint: `عميل فوق الحد (${short(creditOverOwed)} ج)`,
    };

    return [standardItems[0], creditCard, standardItems[1], standardItems[2], standardItems[3]];
  }, [dec, st, callUrgentCount]);

  return (
    <>
      <PageHeader
        kicker={
          <>
            <span>نظرة عامة ·</span>
            <span className="num">{D.meta.window_start}</span>
            <span>←</span>
            <span className="num">{D.meta.window_end}</span>
          </>
        }
        title={
          <>
            مبيعات <span className="num">{short(K.sales_total)}</span> ج (
            <span className="num">{pct(K.sales_wholesale / K.sales_total)}</span> جملة) — واللي محتاج تدخل فوري:
            تحصيل <span className="num">{short(outstanding)}</span> ج وتسعير{" "}
            <span className="num">{K.products_without_sale_price}</span> صنف.
          </>
        }
        meta={
          <>
            تحديث الداتا: <span className="num">{D.meta.as_of}</span>
          </>
        }
      />

      <div className="grid g4">
        <KpiCard
          label="المبيعات"
          value={K.sales_total}
          isMoney
          sub={
            <>
              <span className="num">{fmt(K.invoices_sale)}</span> فاتورة · جملة{" "}
              <span className="num">{short(K.sales_wholesale)}</span> · تجزئة{" "}
              <span className="num">{short(K.sales_retail)}</span>
            </>
          }
        />
        <KpiCard
          label="المشتريات"
          value={K.purchases_total}
          isMoney
          sub={
            <>
              <span className="num">{fmt(K.purchases_n)}</span> فاتورة شراء من{" "}
              <span className="num">{K.suppliers_active}</span> مورد نشط
            </>
          }
        />
        <KpiCard
          label="لسه برّه (التحصيل)"
          value={outstanding}
          isMoney
          tone="warn"
          sub={
            <>
              <span className="num">{fmt(K.open_invoices)}</span> فاتورة مفتوحة · أكبر 3 ={" "}
              <span className="num">{pct(K.top3_share_outstanding)}</span>
            </>
          }
        />
        <KpiCard
          label="المصاريف"
          value={K.expenses_total}
          isMoney
          sub={
            <>
              <span className="num">{fmt(K.expenses_n)}</span> مصروف كاش خلال الفترة
            </>
          }
        />
      </div>

      <Section
        title="حركة الفلوس في البيزنس"
        subtitle="من الموردين للمخزون للمبيعات لحد التحصيل"
        right={<EvidenceTag tag="computed" />}
      >
        <div className="flow-strip">
          <div className="flow-node">
            <div className="flow-node-step">1 · الموردين</div>
            <div className="flow-node-val">
              <span className="num">{fmt(K.suppliers_active)}</span> مورد نشط
            </div>
            <div className="flow-node-sub">
              من أصل <span className="num">{fmt(K.suppliers_registered)}</span> مسجّل
            </div>
          </div>
          <div className="flow-node">
            <div className="flow-node-step">2 · المشتريات</div>
            <div className="flow-node-val">
              <span className="num">{short(K.purchases_total)}</span> ج
            </div>
            <div className="flow-node-sub">
              <span className="num">{fmt(K.purchases_n)}</span> فاتورة شراء
            </div>
          </div>
          <div className="flow-node">
            <div className="flow-node-step">3 · المخزون الدفتري</div>
            <div className="flow-node-val">
              <span className="num">{short(K.stock_value_book)}</span> ج
            </div>
            <div className="flow-node-sub">
              <span className="num">{K.stock_sale_moves}</span> حركة خصم بالبيع
            </div>
          </div>
          <div className="flow-node">
            <div className="flow-node-step">4 · المبيعات</div>
            <div className="flow-node-val">
              <span className="num">{short(K.sales_total)}</span> ج
            </div>
            <div className="flow-node-sub">
              <span className="num">{fmt(K.invoices_sale)}</span> فاتورة
            </div>
          </div>
          <div className="flow-node warn">
            <div className="flow-node-step">5 · التحصيل</div>
            <div className="flow-node-val">
              <span className="num">{short(outstanding)}</span> ج
            </div>
            <div className="flow-node-sub">
              <span className="num">{fmt(K.open_invoices)}</span> فاتورة لسه مفتوحة
            </div>
          </div>
        </div>
      </Section>

      <Section title="اللي محتاج تدخل النهارده" subtitle="اضغط على أي طابور عشان تفتح قراراته مباشرة">
        <div className="grid g5">
          {queues.map((q) => (
            <button
              type="button"
              key={q.kind}
              className="card card-interactive queue-summary-card"
              onClick={() => go(q.page)}
            >
              <div className="queue-summary-top">
                <span className="queue-summary-title">{q.title}</span>
                <span className="queue-summary-arrow">{Icons.arrowLeft(16)}</span>
              </div>
              <div className="queue-summary-num num">{fmt(q.open)}</div>
              <div className="queue-summary-sub">
                مستني قرار{live ? ` · اتخلص ${fmt(q.done)}` : ` · ${q.hint}`}
              </div>
              <div className="progress-track">
                <div
                  className="progress-fill"
                  style={{ width: `${q.total ? (100 * q.done) / q.total : 0}%` }}
                />
              </div>
            </button>
          ))}
        </div>
        <div style={{ marginTop: 12 }}>
          <OwnerInbox go={go} />
        </div>
      </Section>

      <div className="grid g2 section">
        <ChartCard
          title="المبيعات الشهرية (تجزئة مقابل جملة)"
          subtitle="أكتوبر جزئي وديسمبر 10 أيام فقط"
          tag="computed"
          height={275}
        >
          <BarChart data={monthlyData} margin={{ top: 10, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid stroke={CHART_COLORS.grid} strokeDasharray="3 3" vertical={false} />
            <XAxis
              dataKey="label"
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 12, fill: CHART_COLORS.axis }}
            />
            <YAxis
              tickFormatter={short}
              axisLine={false}
              tickLine={false}
              width={48}
              tick={{ fontSize: 12, fill: CHART_COLORS.axis }}
            />
            <Tooltip content={<ChartTooltip />} />
            <Legend wrapperStyle={{ fontSize: 12.5, paddingTop: 8 }} />
            <Bar
              isAnimationActive={false}
              dataKey="wholesale"
              name="جملة بالآجل"
              stackId="sales"
              fill={CHART_COLORS.teal}
              radius={[0, 0, 0, 0]}
              maxBarSize={56}
            />
            <Bar
              isAnimationActive={false}
              dataKey="retail"
              name="تجزئة"
              stackId="sales"
              fill={CHART_COLORS.amber}
              radius={[6, 6, 0, 0]}
              maxBarSize={56}
            />
          </BarChart>
        </ChartCard>

        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="section-head" style={{ marginBottom: 2 }}>
            <div>
              <h2 className="section-title">أهم التنبيهات</h2>
              <p className="section-sub">أعلى 4 تنبيهات حسب الخطورة</p>
            </div>
            <button type="button" className="link-btn" onClick={() => go("automation")}>
              إدارة التنبيهات {Icons.arrowLeft(14)}
            </button>
          </div>
          <div className="alert-list">
            {topAlerts.map((a, idx) => (
              <div className="alert-row" key={`${a.type}-${a.subject}-${idx}`}>
                <span className={`alert-sev ${a.severity}`} />
                <div className="alert-body">
                  <div className="alert-title">
                    <span>{a.title_ar}</span>
                    <EvidenceTag tag={a.tag} />
                  </div>
                  <p className="alert-detail">{a.detail_ar}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </>
  );
}
