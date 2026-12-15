import { useEffect, useMemo, useState } from "react";
import D from "../data.json";
import { fmt } from "../utils.js";
import { DecisionLog, FlowCards } from "../components/Queues.jsx";
import { Icons, PageHeader, Section } from "../components/Ui.jsx";

/* ==================== 7. Automation ==================== */
const WORKFLOW_MAP = [
  {
    problem: "P5 · P14 — مديونيات بدون متابعة",
    tool: "طابور التحصيل",
    page: "collection",
    effect: "تذكير واتساب للعميل + سجل في n8n · وعد بميعاد بيرجع يوم الميعاد · التحصيل في سجل المحاسب CSV · النزاع عند المالك",
    owner: "المحاسب / المالك",
  },
  {
    problem: "تجاوز حدود الآجل لعملاء الجملة",
    tool: "حدود الآجل",
    page: "credit",
    effect: "وقف/رجوع الآجل برسالة واتساب للعميل + سجل في n8n · الحالة في «محتاج المالك»",
    owner: "المالك / المحاسب",
  },
  {
    problem: "P2 — كتالوج من غير سعر بيع واختلاف الوحدة",
    tool: "التسعير وحاسبة الوحدة",
    page: "prices",
    effect: "قايمة الأسعار المعتمدة بهامش الربح · تنزيل CSV للسيستم · طباعة للمحل",
    owner: "المالك",
  },
  {
    problem: "P6 · P19 — تركّز العملاء وفرص البيع المتقاطع",
    tool: "فرص بيع",
    page: "cross",
    effect: "عرض واتساب للعميل + سجل في n8n · نسبة نجاح العروض",
    owner: "المالك / المبيعات",
  },
  {
    problem: "أهداف المندوبين بصفر ومتابعة الأكواد",
    tool: "المندوبين",
    page: "reps",
    effect: "متابعة التقدم الشهري لكل كود مقابل هدف المالك",
    owner: "المالك / المبيعات",
  },
  {
    problem: "P1 · P4 — أصناف مكتوبة بالإيد",
    tool: "طابور الأصناف",
    page: "catalog",
    effect: "«طبّق القرارات» بيعيد الربط والتحليل والداشبورد والأرقام بتتحدث",
    owner: "المالك / الأدمن",
  },
  {
    problem: "P3 — البيع مش بيخصم من المخزون",
    tool: "مخزون مقدّر",
    page: "stock",
    effect: "تنبيه stock_unreliable ← Daily Digest",
    owner: "المشتريات",
  },
  {
    problem: "رؤية يومية مجمّعة",
    tool: "نظرة عامة",
    page: "overview",
    effect: "Daily Digest يوميًا الساعة 08:00",
    owner: "المالك",
  },
];

export function AutomationPage({ go }) {
  return (
    <>
      <PageHeader
        kicker="الأتمتة · n8n"
        title="الأتمتة وسجل القرارات"
        subtitle="كل زرار ليه نتيجة: رسالة واتساب للعميل، أو ملف للمحاسب/السيستم، أو رقم بيتغير قدامك. وكل قرار بيتسجل هنا بمين وإمتى."
      />

      <Section title="خريطة المشكلة والحل" subtitle="كل مشكلة مربوطة بأداة شغل في اللوحة وworkflow في n8n">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>المشكلة</th>
                <th>الأداة</th>
                <th>الـ workflow / الأثر</th>
                <th>المسؤول</th>
              </tr>
            </thead>
            <tbody>
              {WORKFLOW_MAP.map((row) => (
                <tr key={row.page}>
                  <td>{row.problem}</td>
                  <td>
                    <button type="button" className="link-btn" onClick={() => go(row.page)}>
                      {row.tool} {Icons.arrowLeft(14)}
                    </button>
                  </td>
                  <td>{row.effect}</td>
                  <td>{row.owner}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      <Section title="تدفقات العمل (Workflows)" subtitle="التشغيل من هنا بيكلم n8n من خلال السيرفر المحلي بأمان">
        <FlowCards />
      </Section>

      <Section title="سجل القرارات" subtitle="append-only — الأحدث هو اللي بيتطبق، ومفيش حاجة بتتمسح">
        <DecisionLog />
      </Section>
    </>
  );
}

/* ==================== 8. Data Explorer ==================== */
export function DataExplorerPage() {
  const names = useMemo(() => Object.keys(D.tables), []);
  const [tableName, setTableName] = useState(names[0]);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState(null);
  const [page, setPage] = useState(0);

  const data = D.tables[tableName] || [];
  const cols = useMemo(() => (data.length ? Object.keys(data[0]) : []), [data]);
  const numCols = useMemo(
    () =>
      Object.fromEntries(
        cols.map((c) => [c, data.some((r) => typeof r[c] === "number")])
      ),
    [data, cols]
  );

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    let list = data;
    if (q) {
      list = list.filter((row) =>
        Object.values(row).some((val) => String(val ?? "").toLowerCase().includes(q))
      );
    }
    if (sort) {
      list = [...list].sort((a, b) => {
        const x = a[sort.k];
        const y = b[sort.k];
        const cmp =
          typeof x === "number" && typeof y === "number"
            ? x - y
            : String(x ?? "").localeCompare(String(y ?? ""), "ar");
        return sort.d * cmp;
      });
    }
    return list;
  }, [data, query, sort]);

  useEffect(() => {
    setPage(0);
  }, [tableName, query, sort]);

  const perPage = 50;
  const totalPages = Math.max(1, Math.ceil(rows.length / perPage));

  const downloadCsv = () => {
    const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const csv =
      "\uFEFF" +
      [cols.map(esc).join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `abosetta_${tableName}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return (
    <>
      <PageHeader
        kicker="الداتا"
        title="مستكشف الجداول"
        subtitle="كل الجداول النضيفة والمجمّعة بدون أي بيانات شخصية (الأطراف بالـ ID فقط)."
        meta={`${names.length} جدول`}
      />

      <div className="toolbar">
        <div className="chip-row" style={{ flex: "1 1 360px" }}>
          <select
            className="select"
            aria-label="اختيار الجدول"
            value={tableName}
            onChange={(e) => {
              setTableName(e.target.value);
              setSort(null);
            }}
          >
            {names.map((n) => (
              <option key={n} value={n}>
                {n} ({fmt(D.tables[n].length)})
              </option>
            ))}
          </select>
          <div className="search-wrap">
            {Icons.search()}
            <input
              className="input"
              placeholder="دوّر في أي عمود…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
        </div>
        <button type="button" className="btn sm" onClick={downloadCsv}>
          {Icons.download()}
          تنزيل CSV (<span className="num">{fmt(rows.length)}</span> صف)
        </button>
      </div>

      <div className="table-wrap" style={{ maxHeight: 600 }}>
        <table>
          <thead>
            <tr>
              {cols.map((c) => (
                <th
                  key={c}
                  className={`sortable ${numCols[c] ? "n" : ""}`}
                  onClick={() =>
                    setSort((s) => ({ k: c, d: s && s.k === c ? -s.d : 1 }))
                  }
                >
                  {c}
                  {sort && sort.k === c ? (sort.d > 0 ? " ▲" : " ▼") : ""}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(page * perPage, page * perPage + perPage).map((r, idx) => (
              <tr key={idx}>
                {cols.map((c) => {
                  const v = r[c];
                  const isNum = typeof v === "number";
                  return (
                    <td key={c} className={isNum ? "n num" : ""}>
                      {isNum ? fmt(v, Number.isInteger(v) ? 0 : 2) : String(v ?? "")}
                    </td>
                  );
                })}
              </tr>
            ))}
            {!rows.length && (
              <tr>
                <td colSpan={Math.max(1, cols.length)} className="empty-state">
                  مفيش صفوف مطابقة للبحث ده.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="pager">
        <button type="button" className="btn sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
          السابق
        </button>
        <span>
          صفحة <span className="num">{page + 1}</span> من <span className="num">{totalPages}</span>
        </span>
        <button
          type="button"
          className="btn sm"
          disabled={page >= totalPages - 1}
          onClick={() => setPage((p) => p + 1)}
        >
          التالي
        </button>
      </div>
    </>
  );
}
