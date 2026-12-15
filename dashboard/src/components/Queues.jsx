import { useCallback, useMemo, useState } from "react";
import D from "../data.json";
import {
  ACTORS,
  CH,
  SALE_UNITS,
  fmt,
  formatUnitsValue,
  getCreditLimit,
  getCreditStatus,
  parseUnitsValue,
  pct,
  roundPrice,
} from "../utils.js";
import { useOps } from "./OpsContext.jsx";
import { Callout, EvidenceTag, Icons } from "./Ui.jsx";

const W = D.work;

const SORTED_PRICES = [...W.prices].sort((a, b) => {
  const rank = (x) => (x.basis === "unit" ? 0 : x.basis === "sold" ? 1 : 2);
  return rank(a) - rank(b);
});

const SORTED_CREDIT = [...W.credit].sort((a, b) => b.owed - a.owed);
const SORTED_CROSS = [...W.cross].sort((a, b) => b.value - a.value);

export const STAGE_META = {
  call: { label: "مكالمة المالك (+30 يوم)", short: "+30 يوم · مكالمة", pill: "crit" },
  second: { label: "تذكير تاني (15–30 يوم)", short: "15–30 يوم · تذكير تاني", pill: "warn" },
  first: { label: "تذكير أول (8–14 يوم)", short: "8–14 يوم · تذكير أول", pill: "teal" },
  new: { label: "جديد (أقل من 7 أيام)", short: "أقل من 7 أيام · جديد", pill: "" },
};

export const BASIS_META = {
  sold: { label: "من سعر البيع الفعلي", tag: "computed" },
  unit: { label: "الوحدة غالبًا مختلفة", tag: "scenario" },
  markup: { label: "تكلفة × نسبة الزيادة", tag: "scenario" },
};

const COL_LABELS = { collected: "اتحصّل", promised: "وعد بالدفع يوم", remind: "اتبعت تذكير واتساب", dispute: "نزاع عند المالك" };
const NAM_LABELS = { accept: "الاقتراح صح", family: "عائلة تانية", not_product: "مش صنف" };
const PRI_LABELS = { approve: "اعتمد المقترح", edit: "سعر تاني", units: "سعر بالوحدة" };
export const CRE_LABELS = { set_limit: "تحديد حد", hold: "الآجل اتوقف + رسالة واتساب", release: "الآجل رجع + رسالة واتساب" };
export const CRO_LABELS = { offered: "العرض اتبعت واتساب · مستني النتيجة", bought: "اشترى", not_interested: "مش مهتم" };
export const REP_LABELS = { set_target: "هدف شهري" };

function formatDecisionValue(kind, decision, value) {
  if (!value) return "";
  if (kind === "prices" && decision === "units") return formatUnitsValue(value);
  if (
    (kind === "credit" && decision === "set_limit") ||
    (kind === "reps" && decision === "set_target") ||
    (kind === "prices" && (decision === "approve" || decision === "edit")) ||
    (kind === "collection" && decision === "collected")
  ) {
    const n = Number(value);
    if (Number.isFinite(n)) return `${fmt(n, Number.isInteger(n) ? 0 : 2)} ج`;
  }
  return value;
}

export function OfflineHint() {
  const { live } = useOps();
  if (live) return null;
  return (
    <Callout tone="info">
      الطابور ده للقراية بس دلوقتي. شغّل <code>python app/server.py</code> عشان الزراير تشتغل وتتسجل القرارات.
    </Callout>
  );
}

export function ActionBtn({ children, variant = "default", ...props }) {
  const { live, busy } = useOps();
  if (!live) return null;
  const cls =
    variant === "primary"
      ? "btn primary sm"
      : variant === "danger"
      ? "btn danger sm"
      : variant === "ghost"
      ? "btn ghost sm"
      : "btn sm";
  return (
    <button type="button" className={cls} disabled={busy || props.disabled} {...props}>
      {children}
    </button>
  );
}

export function Contact({ r }) {
  const { phoneOf, setPhone, live, busy } = useOps();
  const [editing, setEditing] = useState(false);
  const [val, setVal] = useState("");
  const { phone, ok, fixed } = phoneOf(r);
  if (!r.name && !phone) return <span className="mono">{r.party_id}</span>;
  return (
    <span className="contact">
      {r.name ? <b className="contact-name">{r.name}</b> : null}
      {phone ? (
        <a className="contact-phone mono" href={`tel:${phone}`} dir="ltr" title={r.party_id}>
          {phone}
        </a>
      ) : null}
      {fixed ? <span className="pill teal">رقم متصحّح</span> : null}
      {!ok && !editing ? (
        <>
          <span className="pill warn" title="الرقم مش شكل موبايل مصري (01 + 9 أرقام)، فمينفعش نبعتله واتساب">
            رقم غلط
          </span>
          {live && (
            <button type="button" className="link-btn" onClick={() => setEditing(true)}>
              صحّح الرقم
            </button>
          )}
        </>
      ) : null}
      {editing && (
        <span className="inline-form">
          <input
            className="input inbox-input num"
            dir="ltr"
            placeholder="01xxxxxxxxx"
            value={val}
            onChange={(e) => setVal(e.target.value)}
          />
          <button
            type="button"
            className="btn primary sm"
            disabled={busy || !val}
            onClick={async () => {
              const res = await setPhone(r.party_id, val);
              if (res && res.ok !== false) {
                setEditing(false);
                setVal("");
              }
            }}
          >
            احفظ الرقم
          </button>
          <button type="button" className="link-btn" onClick={() => setEditing(false)}>
            إلغاء
          </button>
        </span>
      )}
    </span>
  );
}

function useWaReady() {
  const { phoneOf } = useOps();
  return (r) => phoneOf(r).ok;
}

export function DecisionChip({ kind, id, labels }) {
  const { dec, decide, live, busy, msgOf } = useOps();
  const d = dec(kind, id);
  if (!d) return null;
  const sentFailed = d.sent && d.sent.startsWith("failed");
  const valText = formatDecisionValue(kind, d.decision, d.value);
  const liveMsg = msgOf(kind, id);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <div className="decision-chip">
        <strong>{labels[d.decision] || d.decision}</strong>
        {valText ? <span className="num">({valText})</span> : null}
        <span>· {ACTORS[d.actor] || d.actor}</span>
        <span className="num">· {d.at ? d.at.slice(5, 16) : ""}</span>
        {d.sent ? (
          <span className={sentFailed ? "sent-bad" : ""}>{sentFailed ? "· سجل n8n فشل" : "· اتسجلت في n8n"}</span>
        ) : null}
        {d.note ? <span>· «{d.note}»</span> : null}
        {live && (
          <button
            type="button"
            className="link-btn"
            style={{ fontSize: 12, marginInlineStart: 4 }}
            disabled={busy}
            onClick={() => decide(kind, id, "reopen")}
          >
            رجّع
          </button>
        )}
      </div>
      {liveMsg ? <div className="msg-preview">{liveMsg}</div> : null}
    </div>
  );
}

function useQueue(rows, kind, keyField, { filter, search, placeholder = "دوّر…", initialLimit = 10, isOpen }) {
  const { dec } = useOps();
  const [status, setStatus] = useState("open");
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(initialLimit);

  const doneCount = useMemo(
    () => rows.reduce((acc, r) => {
      const d = dec(kind, r[keyField]);
      return (isOpen ? !isOpen(r, d) : d) ? acc + 1 : acc;
    }, 0),
    [rows, dec, kind, keyField, isOpen]
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return rows.filter((r) => {
      const d = dec(kind, r[keyField]);
      const open = isOpen ? isOpen(r, d) : !d;
      if (status === "open" && !open) return false;
      if (status === "done" && open) return false;
      if (filter && !filter(r)) return false;
      if (q && !search(r).toLowerCase().includes(q)) return false;
      return true;
    });
  }, [rows, status, query, filter, search, dec, kind, keyField, isOpen]);

  const toolbar = (
    <div className="toolbar">
      <div className="chip-row">
        <button type="button" className={`chip ${status === "open" ? "on" : ""}`} onClick={() => setStatus("open")}>
          مستني قرار (<span className="num">{fmt(rows.length - doneCount)}</span>)
        </button>
        <button type="button" className={`chip ${status === "done" ? "on" : ""}`} onClick={() => setStatus("done")}>
          اتاخد فيه قرار (<span className="num">{fmt(doneCount)}</span>)
        </button>
        <button type="button" className={`chip ${status === "all" ? "on" : ""}`} onClick={() => setStatus("all")}>
          الكل (<span className="num">{fmt(rows.length)}</span>)
        </button>
      </div>
      <div className="search-wrap">
        {Icons.search()}
        <input
          className="input"
          placeholder={placeholder}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
    </div>
  );

  const footer =
    filtered.length > limit ? (
      <div className="inbox-footer">
        <button type="button" className="btn sm" onClick={() => setLimit((n) => n + 20)}>
          {`عرض 20 زيادة (باقي ${fmt(filtered.length - limit)})`}
        </button>
      </div>
    ) : null;

  return {
    toolbar,
    list: filtered.slice(0, limit),
    footer,
    total: filtered.length,
    dec,
  };
}

/* ==================== 1. Collection Queue ==================== */
// Older "collected" decisions have no amount: they mean paid in full.
const paidOf = (d, r) => (d.value ? Number(d.value) : r.outstanding);

const COL_FORM = {
  promised: { btn: "سجّل الوعد", hint: "الفاتورة هترجع الطابور يوم الميعاد لو الفلوس موصلتش" },
  collected: { btn: "سجّل التحصيل", hint: "بيتسجل في سجل التحصيل اللي المحاسب بيدخله على السيستم" },
  dispute: { btn: "ابعت للمالك", hint: "بيظهر عند المالك في «محتاج المالك» في نظرة عامة" },
};

function CollectionSummary() {
  const { st, live } = useOps();
  if (!live) return null;
  const today = st.today;
  const rows = Object.entries(st.decisions?.collection || {});
  const item = (id) => W.collection.find((r) => r.invoice_id === id);
  let collected = 0, nCollected = 0, waiting = 0, due = 0, disputes = 0, reminded = 0;
  for (const [id, d] of rows) {
    if (d.decision === "collected") {
      collected += item(id) ? paidOf(d, item(id)) : 0;
      nCollected += 1;
    } else if (d.decision === "promised") {
      if (d.value <= today) due += 1;
      else waiting += 1;
    } else if (d.decision === "dispute") disputes += 1;
    else if (d.decision === "remind" && item(id)) reminded += 1;
  }
  return (
    <div className="result-bar">
      <span>
        اتحصّل من الطابور: <b className="num">{fmt(collected)}</b> ج (<span className="num">{nCollected}</span> فاتورة)
      </span>
      <span>
        اتبعت تذكير واتساب: <b className="num">{reminded}</b>
      </span>
      <span>
        وعود مستنية: <b className="num">{waiting}</b>
      </span>
      <span className={due ? "result-alert" : ""}>
        وعود جه ميعادها: <b className="num">{due}</b>
      </span>
      <span>
        نزاعات عند المالك: <b className="num">{disputes}</b>
      </span>
      {st.files?.collections_log ? (
        <a className="btn sm" href="api/download/collections_log">
          {Icons.download ? Icons.download() : null}
          نزّل سجل التحصيل للمحاسب (CSV)
        </a>
      ) : null}
    </div>
  );
}

export function CollectionQueue({ stage: controlledStage, onStageChange }) {
  const { decide, st } = useOps();
  const waReady = useWaReady();
  const [innerStage, setInnerStage] = useState("");
  const [form, setForm] = useState({});
  const stage = controlledStage !== undefined ? controlledStage : innerStage;
  const setStage = onStageChange || setInnerStage;
  const today = st?.today || new Date().toISOString().slice(0, 10);

  const filter = useCallback((r) => !stage || r.stage === stage, [stage]);
  const search = useCallback((r) => `${r.number} ${r.party_id} ${r.invoice_date} ${r.name || ""} ${r.phone || ""}`, []);
  // A due promise or a partial payment puts the invoice back in the open queue.
  const isOpen = useCallback(
    (r, d) =>
      !d ||
      (d.decision === "promised" && d.value <= today) ||
      (d.decision === "collected" && paidOf(d, r) < r.outstanding - 0.5),
    [today]
  );

  const { toolbar, list, footer, total, dec } = useQueue(W.collection, "collection", "invoice_id", {
    filter,
    search,
    isOpen,
    placeholder: "دوّر باسم العميل أو رقمه أو رقم الفاتورة…",
  });

  const stageCounts = useMemo(() => {
    const counts = { call: 0, second: 0, first: 0, new: 0 };
    for (const r of W.collection) counts[r.stage] = (counts[r.stage] || 0) + 1;
    return counts;
  }, []);

  const toggle = (id, type, val) =>
    setForm((p) => (p[id]?.type === type ? { ...p, [id]: undefined } : { ...p, [id]: { type, val } }));

  const submit = async (r) => {
    const f = form[r.invoice_id];
    const extra = f.type === "dispute" ? { note: f.val || "" } : { value: f.val };
    const res = await decide("collection", r.invoice_id, f.type, extra);
    if (res && res.ok !== false) setForm((p) => ({ ...p, [r.invoice_id]: undefined }));
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <OfflineHint />
      <CollectionSummary />
      <div className="chip-row">
        <button type="button" className={`chip ${!stage ? "on" : ""}`} onClick={() => setStage("")}>
          كل المراحل
        </button>
        {Object.entries(STAGE_META).map(([k, meta]) => (
          <button key={k} type="button" className={`chip ${stage === k ? "on" : ""}`} onClick={() => setStage(k)}>
            {meta.short} (<span className="num">{stageCounts[k]}</span>)
          </button>
        ))}
      </div>
      {toolbar}
      <div className="inbox">
        {list.map((r) => {
          const stMeta = STAGE_META[r.stage] || STAGE_META.new;
          const d = dec("collection", r.invoice_id);
          const promiseDue = d?.decision === "promised" && d.value <= today;
          const partial = d?.decision === "collected" && paidOf(d, r) < r.outstanding - 0.5;
          const decided = !!d && !promiseDue && !partial;
          const f = form[r.invoice_id];
          const canWa = waReady(r);
          return (
            <div className={`inbox-row ${decided ? "decided" : ""}`} key={r.invoice_id}>
              <div className="inbox-main">
                <div className="inbox-top">
                  <span className={`pill ${stMeta.pill}`}>{stMeta.short}</span>
                  {promiseDue && <span className="pill crit">الوعد جه ميعاده ({d.value})</span>}
                  {partial && (
                    <span className="pill warn">
                      اتدفع <span className="num">{fmt(paidOf(d, r))}</span> · باقي{" "}
                      <span className="num">{fmt(r.outstanding - paidOf(d, r))}</span> ج
                    </span>
                  )}
                  <span className="inbox-title">
                    <span className="num">{fmt(r.outstanding)}</span> ج
                  </span>
                  <span style={{ color: "var(--muted)", fontSize: 13 }}>
                    باقي من <span className="num">{fmt(r.total)}</span> ج · عمرها{" "}
                    <b className="num">{r.age_days}</b> يوم
                  </span>
                </div>
                <div className="inbox-meta">
                  <Contact r={r} />
                  <span>·</span>
                  <span>{CH[r.channel] || r.channel}</span>
                  <span>·</span>
                  <span>
                    فاتورة <span className="mono">{r.number}</span>
                  </span>
                  <span>·</span>
                  <span className="num">{r.invoice_date}</span>
                </div>
                <DecisionChip kind="collection" id={r.invoice_id} labels={COL_LABELS} />
                {f && (
                  <div className="inline-form">
                    {f.type === "promised" && (
                      <input
                        className="input inbox-input"
                        type="date"
                        min={today}
                        value={f.val || ""}
                        onChange={(e) => setForm((p) => ({ ...p, [r.invoice_id]: { ...f, val: e.target.value } }))}
                      />
                    )}
                    {f.type === "collected" && (
                      <input
                        className="input inbox-input num"
                        type="number"
                        min="1"
                        max={r.outstanding}
                        value={f.val}
                        onChange={(e) => setForm((p) => ({ ...p, [r.invoice_id]: { ...f, val: e.target.value } }))}
                      />
                    )}
                    {f.type === "dispute" && (
                      <input
                        className="input"
                        style={{ minWidth: 240 }}
                        placeholder="سبب النزاع (مثلًا: العميل بيقول دفع جزء كاش)"
                        value={f.val || ""}
                        onChange={(e) => setForm((p) => ({ ...p, [r.invoice_id]: { ...f, val: e.target.value } }))}
                      />
                    )}
                    <ActionBtn
                      variant="primary"
                      disabled={!f.val || (f.type === "dispute" && f.val.trim().length < 3)}
                      onClick={() => submit(r)}
                    >
                      {COL_FORM[f.type].btn}
                    </ActionBtn>
                    <button type="button" className="link-btn" onClick={() => toggle(r.invoice_id, f.type)}>
                      إلغاء
                    </button>
                    <span className="inline-hint">{COL_FORM[f.type].hint}</span>
                  </div>
                )}
              </div>
              <div className="inbox-actions">
                <ActionBtn
                  variant="primary"
                  disabled={!canWa}
                  title={canWa ? "بيفتح واتساب على رقم العميل والرسالة جاهزة" : "صحّح رقم العميل الأول"}
                  onClick={() => decide("collection", r.invoice_id, "remind")}
                >
                  ابعت تذكير واتساب
                </ActionBtn>
                <ActionBtn variant="ghost" onClick={() => toggle(r.invoice_id, "promised", "")}>
                  وعد بميعاد
                </ActionBtn>
                <ActionBtn
                  variant="ghost"
                  onClick={() =>
                    toggle(r.invoice_id, "collected", String(partial ? r.outstanding - paidOf(d, r) : r.outstanding))
                  }
                >
                  اتحصّلت
                </ActionBtn>
                <ActionBtn variant="ghost" onClick={() => toggle(r.invoice_id, "dispute", "")}>
                  نزاع
                </ActionBtn>
              </div>
            </div>
          );
        })}
        {!total && <div className="empty-state">مفيش فواتير مطابقة للبحث أو الفلتر ده.</div>}
        {footer}
      </div>
    </div>
  );
}

/* ==================== 2. Names -> Catalog Queue ==================== */
function ApplyNamesBanner() {
  const { st, live, run, busy } = useOps();
  const pending = st?.pending_names || 0;
  if (!live || !pending) return null;
  return (
    <div className="result-bar">
      <span>
        <b className="num">{pending}</b> قرار أسماء مستني يتطبق. التطبيق بيعيد الربط والتحليل ويحدّث الداشبورد، فالأرقام
        والطابور هنا هيتغيروا قدامك (حوالي نص دقيقة).
      </span>
      <button type="button" className="btn primary sm" disabled={busy} onClick={() => run("names")}>
        {busy ? "بيتطبق…" : "طبّق القرارات دلوقتي"}
      </button>
    </div>
  );
}

export function NameQueue() {
  const { decide, live } = useOps();
  const [pick, setPick] = useState({});
  const [method, setMethod] = useState("");

  const filter = useCallback((r) => !method || r.method === method, [method]);
  const search = useCallback(
    (r) => `${r.sample_name} ${r.suggested_product_name || ""} ${r.suggested_family || ""} ${r.family}`,
    []
  );

  const { toolbar, list, footer, total, dec } = useQueue(W.names, "names", "name_key", {
    filter,
    search,
    placeholder: "دوّر باسم الصنف المكتوب أو المقترح…",
  });

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <OfflineHint />
      <ApplyNamesBanner />
      <div className="chip-row">
        <button type="button" className={`chip ${!method ? "on" : ""}`} onClick={() => setMethod("")}>
          الكل
        </button>
        <button type="button" className={`chip ${method === "family_only" ? "on" : ""}`} onClick={() => setMethod("family_only")}>
          اتعرفت العائلة (<span className="num">{W.names.filter((r) => r.method === "family_only").length}</span>)
        </button>
        <button type="button" className={`chip ${method === "unresolved" ? "on" : ""}`} onClick={() => setMethod("unresolved")}>
          غير واضح (<span className="num">{W.names.filter((r) => r.method === "unresolved").length}</span>)
        </button>
      </div>
      {toolbar}
      <div className="inbox">
        {list.map((r) => {
          const decided = !!dec("names", r.name_key);
          const hasSuggestion = Boolean(r.suggested_product_id || r.suggested_family);
          const famCode = r.suggested_family || r.family;
          const famText = D.fam_label[famCode] || famCode;
          return (
            <div className={`inbox-row ${decided ? "decided" : ""}`} key={r.name_key}>
              <div className="inbox-main">
                <div className="inbox-top">
                  <span className="inbox-title">«{r.sample_name}»</span>
                  <span className="pill">
                    اتباع <span className="num">{fmt(r.times_sold)}</span> مرة
                  </span>
                  <span className="num" style={{ fontWeight: 600 }}>
                    {fmt(r.value_total)}
                  </span>{" "}
                  <span style={{ fontWeight: 600 }}>ج</span>
                </div>
                <div className="inbox-meta">
                  {hasSuggestion ? (
                    <>
                      <span>الاقتراح:</span>
                      {r.suggested_product_name && <strong>{r.suggested_product_name}</strong>}
                      <span>
                        · {famCode} ({famText})
                      </span>
                    </>
                  ) : (
                    <span>بدون اقتراح محدد · التصنيف الحالي: {famCode} ({famText})</span>
                  )}
                </div>
                <DecisionChip kind="names" id={r.name_key} labels={NAM_LABELS} />
              </div>
              <div className="inbox-actions">
                {hasSuggestion && (
                  <ActionBtn variant="primary" onClick={() => decide("names", r.name_key, "accept")}>
                    الاقتراح صح
                  </ActionBtn>
                )}
                {live && (
                  <select
                    className="select inbox-select"
                    aria-label="اختيار عائلة تانية"
                    value={pick[r.name_key] || ""}
                    onChange={(e) => setPick((p) => ({ ...p, [r.name_key]: e.target.value }))}
                  >
                    <option value="">عائلة تانية…</option>
                    {Object.entries(D.fam_label).map(([k, v]) => (
                      <option key={k} value={k}>
                        {k} · {v}
                      </option>
                    ))}
                  </select>
                )}
                <ActionBtn
                  variant="ghost"
                  disabled={!pick[r.name_key]}
                  onClick={() => decide("names", r.name_key, "family", { value: pick[r.name_key] })}
                >
                  سجّل العائلة
                </ActionBtn>
                <ActionBtn variant="ghost" onClick={() => decide("names", r.name_key, "not_product")}>
                  مش صنف
                </ActionBtn>
              </div>
            </div>
          );
        })}
        {!total && <div className="empty-state">مفيش أسماء مطابقة للبحث أو الفلتر ده.</div>}
        {footer}
      </div>
    </div>
  );
}

/* ==================== 3. Pricing Queue + Unit Calculator ==================== */
function approvedPrices(st) {
  const byId = Object.fromEntries(W.prices.map((r) => [r.product_id, r]));
  return Object.entries(st?.decisions?.prices || {})
    .filter(([id, d]) => byId[id] && ["approve", "edit", "units"].includes(d.decision))
    .map(([id, d]) => {
      const it = byId[id];
      const u = d.decision === "units" ? parseUnitsValue(d.value) : null;
      const price = u ? u.price : Number(d.value);
      const per = u ? u.per_pack : 1;
      const unitCost = it.costPrice / (per || 1);
      return { id, name: it.name, sku: it.sku, price, unit: u ? u.unit : "", per, unitCost,
               margin: price ? (price - unitCost) / price : null, by: ACTORS[d.actor] || d.actor };
    });
}

function printPriceList(rows) {
  const w = window.open("", "_blank");
  if (!w) return;
  const body = rows
    .map((r) => `<tr><td>${r.name}</td><td>${r.sku}</td><td>${fmt(r.price, 2)} ج${r.unit ? " / " + r.unit : ""}</td></tr>`)
    .join("");
  w.document.write(`<html dir="rtl" lang="ar"><head><meta charset="utf-8"><title>قايمة أسعار أبو ستة</title>
<style>body{font-family:Segoe UI,Tahoma,sans-serif;padding:24px}h1{font-size:20px}table{border-collapse:collapse;width:100%}
td,th{border:1px solid #ccc;padding:6px 10px;text-align:right}th{background:#f2f2f2}</style></head><body>
<h1>قايمة أسعار محل أبو ستة</h1><p>${new Date().toLocaleDateString("ar-EG")}</p>
<table><thead><tr><th>الصنف</th><th>SKU</th><th>سعر البيع</th></tr></thead><tbody>${body}</tbody></table></body></html>`);
  w.document.close();
  w.focus();
  w.print();
}

function ApprovedPriceList() {
  const { st, live } = useOps();
  if (!live) return null;
  const rows = approvedPrices(st);
  if (!rows.length)
    return (
      <div className="result-bar">
        <span>لما المالك يعتمد سعر، الصنف بيظهر هنا في قايمة الأسعار المعتمدة، وتقدر تنزّلها أو تطبعها للمحل.</span>
      </div>
    );
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="result-bar" style={{ border: 0, padding: 0, background: "none" }}>
        <b>قايمة الأسعار المعتمدة (<span className="num">{rows.length}</span> صنف)</b>
        <a className="btn sm" href="api/download/approved_prices">
          نزّل CSV للسيستم
        </a>
        <button type="button" className="btn sm" onClick={() => printPriceList(rows)}>
          اطبع قايمة الأسعار
        </button>
      </div>
      <div className="table-wrap" style={{ maxHeight: 260, marginTop: 10 }}>
        <table>
          <thead>
            <tr>
              <th>الصنف</th>
              <th>سعر البيع</th>
              <th>تكلفة الوحدة</th>
              <th>هامش الربح</th>
              <th>اعتمده</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{r.name}</td>
                <td className="num">
                  {fmt(r.price, 2)} ج{r.unit ? ` / ${r.unit}` : ""}
                </td>
                <td className="num">{fmt(r.unitCost, 2)} ج</td>
                <td className={`num ${r.margin < 0 ? "sent-bad" : ""}`}>{r.margin == null ? "—" : pct(r.margin)}</td>
                <td>{r.by}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function PriceQueue({ basis: controlledBasis, onBasisChange }) {
  const { decide, actor, live } = useOps();
  const [val, setVal] = useState({});
  const [calc, setCalc] = useState({});
  const [innerBasis, setInnerBasis] = useState("");
  const basis = controlledBasis !== undefined ? controlledBasis : innerBasis;
  const setBasis = onBasisChange || setInnerBasis;

  const filter = useCallback((r) => !basis || r.basis === basis, [basis]);
  const search = useCallback((r) => `${r.name} ${r.sku}`, []);

  const { toolbar, list, footer, total, dec } = useQueue(SORTED_PRICES, "prices", "product_id", {
    filter,
    search,
    placeholder: "دوّر باسم الصنف أو الـ SKU…",
    initialLimit: 15,
  });

  const basisCounts = useMemo(() => {
    const counts = { sold: 0, unit: 0, markup: 0 };
    for (const r of W.prices) counts[r.basis] = (counts[r.basis] || 0) + 1;
    return counts;
  }, []);

  const patchCalc = (id, patch) => {
    setCalc((prev) => ({
      ...prev,
      [id]: { ...(prev[id] || {}), ...patch },
    }));
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <OfflineHint />
      <div className="chip-row">
        <button type="button" className={`chip ${!basis ? "on" : ""}`} onClick={() => setBasis("")}>
          الكل
        </button>
        {Object.entries(BASIS_META).map(([k, meta]) => (
          <button key={k} type="button" className={`chip ${basis === k ? "on" : ""}`} onClick={() => setBasis(k)}>
            {meta.label} (<span className="num">{basisCounts[k]}</span>)
          </button>
        ))}
      </div>
      {toolbar}
      {live && actor && actor !== "owner" && (
        <Callout tone="warn">اعتماد أسعار البيع للمالك فقط — اختار «المالك» من الشريط الجانبي عشان تعتمد.</Callout>
      )}
      <ApprovedPriceList />
      <div className="inbox">
        {list.map((r) => {
          const d = dec("prices", r.product_id);
          const decided = !!d;
          const meta = BASIS_META[r.basis] || BASIS_META.markup;
          const savedUnits = d?.decision === "units" ? parseUnitsValue(d.value) : null;
          const rowState = calc[r.product_id] || {};

          const perPackStr = rowState.perPack ?? (savedUnits ? String(savedUnits.per_pack) : "1");
          const unitStr = rowState.unit ?? (savedUnits ? savedUnits.unit : "");
          const markupStr = rowState.markup ?? String(W.markup);

          const perPackNum = Number(perPackStr);
          const markupNum = Number(markupStr);
          const unitCost = Number.isFinite(perPackNum) && perPackNum > 0 ? r.costPrice / perPackNum : null;
          const calcPrice =
            unitCost != null && Number.isFinite(markupNum) && markupNum > 0
              ? roundPrice(unitCost * markupNum)
              : null;

          const usingSavedPrice =
            savedUnits && rowState.perPack === undefined && rowState.markup === undefined && rowState.customPrice === undefined;
          const finalPriceStr =
            rowState.customPrice ?? (usingSavedPrice ? String(savedUnits.price) : calcPrice ? String(calcPrice) : "");
          const finalPriceNum = Number(finalPriceStr);
          const isLossRisk = r.sold_median != null && unitCost != null && r.sold_median < unitCost;
          const unitCostText = unitCost == null ? "—" : fmt(unitCost, unitCost < 10 ? 2 : 1);
          const unitsValid =
            Boolean(unitStr) &&
            Number.isFinite(perPackNum) &&
            perPackNum > 0 &&
            perPackNum <= 100000 &&
            Number.isFinite(finalPriceNum) &&
            finalPriceNum > 0 &&
            finalPriceNum < 1e6;

          return (
            <div
              className={`inbox-row price-row ${r.basis === "unit" ? "priority-unit" : ""} ${decided ? "decided" : ""}`}
              key={r.product_id}
            >
              <div className="price-row-head">
                <div className="inbox-main">
                  <div className="inbox-top">
                    <span className="inbox-title">{r.name}</span>
                    <span className="mono" style={{ color: "var(--muted)" }}>{r.sku}</span>
                    {r.basis === "unit" && <span className="pill warn">الأهم · راجع الوحدة</span>}
                  </div>
                  <div className="inbox-meta">
                    <span>
                      تكلفة وحدة الشراء: <strong className="num">{fmt(r.costPrice)}</strong> ج
                    </span>
                    <span>·</span>
                    {r.sold_lines ? (
                      <span>
                        اتباع <b className="num">{fmt(r.sold_lines)}</b> مرة (الوسيط{" "}
                        <b className="num">{fmt(r.sold_median)}</b> ج · من <span className="num">{fmt(r.sold_min)}</span> لـ{" "}
                        <span className="num">{fmt(r.sold_max)}</span>)
                      </span>
                    ) : (
                      <span>مفيش مبيعات مربوطة بيه</span>
                    )}
                    <span>·</span>
                    <span>
                      المقترح: <strong className="num">{fmt(r.suggested)}</strong> <strong>ج</strong>
                    </span>
                    <EvidenceTag tag={meta.tag} customTip={meta.label} />
                  </div>
                </div>
                <div className="inbox-actions">
                  {r.basis !== "unit" && (
                    <ActionBtn
                      variant={r.basis === "sold" ? "primary" : "default"}
                      onClick={() => decide("prices", r.product_id, "approve")}
                    >
                      اعتمد المقترح (<span className="num">{fmt(r.suggested)}</span> ج)
                    </ActionBtn>
                  )}
                  {live && (
                    <input
                      className="input inbox-input num"
                      type="number"
                      min="1"
                      placeholder="سعر تاني"
                      value={val[r.product_id] || ""}
                      onChange={(e) => setVal((p) => ({ ...p, [r.product_id]: e.target.value }))}
                    />
                  )}
                  <ActionBtn
                    variant="ghost"
                    disabled={!val[r.product_id]}
                    onClick={() => decide("prices", r.product_id, "edit", { value: val[r.product_id] })}
                  >
                    سجّل
                  </ActionBtn>
                </div>
              </div>

              <div className="unit-calc">
                <div className="unit-calc-title">حاسبة السعر بالوحدة</div>
                <div className="unit-calc-grid">
                  <label className="calc-field">
                    <span>عدد في وحدة الشراء</span>
                    <input
                      className="input num calc-input"
                      type="number"
                      min="0.01"
                      step="any"
                      value={perPackStr}
                      onChange={(e) => patchCalc(r.product_id, { perPack: e.target.value, customPrice: undefined })}
                    />
                  </label>

                  <div className="calc-stat">
                    <span>تكلفة الوحدة</span>
                    <strong className="num">{unitCostText} ج</strong>
                  </div>

                  <label className="calc-field">
                    <span>معامل الزيادة</span>
                    <input
                      className="input num calc-input sm"
                      type="number"
                      min="1"
                      step="0.01"
                      value={markupStr}
                      onChange={(e) => patchCalc(r.product_id, { markup: e.target.value, customPrice: undefined })}
                    />
                  </label>

                  <label className="calc-field">
                    <span>سعر البيع للوحدة (ج)</span>
                    <input
                      className="input num calc-input"
                      type="number"
                      min="0.1"
                      step="any"
                      value={finalPriceStr}
                      onChange={(e) => patchCalc(r.product_id, { customPrice: e.target.value })}
                    />
                  </label>

                  <label className="calc-field">
                    <span>وحدة البيع</span>
                    <select
                      className="select calc-select"
                      aria-label="وحدة البيع"
                      value={unitStr}
                      onChange={(e) => patchCalc(r.product_id, { unit: e.target.value })}
                    >
                      <option value="">اختار الوحدة…</option>
                      {SALE_UNITS.map((u) => (
                        <option key={u} value={u}>
                          {u}
                        </option>
                      ))}
                    </select>
                  </label>

                  {live && (
                    <div className="calc-action">
                      <ActionBtn
                        variant={r.basis === "unit" ? "primary" : "default"}
                        disabled={!unitsValid}
                        onClick={() =>
                          decide("prices", r.product_id, "units", {
                            value: { per_pack: perPackNum, unit: unitStr, price: finalPriceNum },
                          })
                        }
                      >
                        اعتمد السعر والوحدة
                      </ActionBtn>
                    </div>
                  )}
                </div>
                {isLossRisk && (
                  <div className="loss-warn">
                    ⚠ بيتباع بخسارة غالبًا — وسيط البيع الفعلي (<span className="num">{fmt(r.sold_median)}</span> ج) أقل من
                    تكلفة الوحدة المحسوبة (<span className="num">{unitCostText}</span> ج)
                  </div>
                )}
              </div>

              <DecisionChip kind="prices" id={r.product_id} labels={PRI_LABELS} />
            </div>
          );
        })}
        {!total && <div className="empty-state">مفيش أصناف مطابقة للبحث أو الفلتر ده.</div>}
        {footer}
      </div>
    </div>
  );
}

/* ==================== 4. Credit Limits Queue ==================== */
export function CreditQueue({ statusFilter: controlledStatus, onStatusFilterChange }) {
  const { dec, decide, st, actor, live } = useOps();
  const waReady = useWaReady();
  const [innerStatus, setInnerStatus] = useState("");
  const [query, setQuery] = useState("");
  const [limitCount, setLimitCount] = useState(20);
  const [draft, setDraft] = useState({});

  const statusFilter = controlledStatus !== undefined ? controlledStatus : innerStatus;
  const setStatusFilter = onStatusFilterChange || setInnerStatus;

  const enriched = useMemo(
    () =>
      SORTED_CREDIT.map((r) => {
        const { limit, isOwner } = getCreditLimit(r, dec, st);
        const status = getCreditStatus(r.owed, limit);
        const d = dec("credit", r.party_id);
        return { r, limit, isOwner, status, d, isHeld: d?.decision === "hold" };
      }),
    [dec, st]
  );

  const counts = useMemo(() => {
    const c = { over: 0, near: 0, ok: 0, held: 0, decided: 0 };
    for (const item of enriched) {
      c[item.status.key] += 1;
      if (item.isHeld) c.held += 1;
      if (item.d) c.decided += 1;
    }
    return c;
  }, [enriched]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return enriched.filter((item) => {
      if (statusFilter === "over" && item.status.key !== "over") return false;
      if (statusFilter === "near" && item.status.key !== "near") return false;
      if (statusFilter === "ok" && item.status.key !== "ok") return false;
      if (statusFilter === "held" && !item.isHeld) return false;
      if (statusFilter === "decided" && !item.d) return false;
      if (q && !`${item.r.party_id} ${item.r.last} ${item.r.name || ""} ${item.r.phone || ""}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [enriched, statusFilter, query]);

  const visible = filtered.slice(0, limitCount);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <OfflineHint />
      <div className="toolbar">
        <div className="chip-row">
          <button type="button" className={`chip ${!statusFilter ? "on" : ""}`} onClick={() => setStatusFilter("")}>
            الكل (<span className="num">{fmt(enriched.length)}</span>)
          </button>
          <button
            type="button"
            className={`chip ${statusFilter === "over" ? "on" : ""}`}
            onClick={() => setStatusFilter("over")}
          >
            فوق الحد (<span className="num">{fmt(counts.over)}</span>)
          </button>
          <button
            type="button"
            className={`chip ${statusFilter === "near" ? "on" : ""}`}
            onClick={() => setStatusFilter("near")}
          >
            قريب ≥80% (<span className="num">{fmt(counts.near)}</span>)
          </button>
          <button
            type="button"
            className={`chip ${statusFilter === "ok" ? "on" : ""}`}
            onClick={() => setStatusFilter("ok")}
          >
            تمام (<span className="num">{fmt(counts.ok)}</span>)
          </button>
          {counts.held > 0 && (
            <button
              type="button"
              className={`chip ${statusFilter === "held" ? "on" : ""}`}
              onClick={() => setStatusFilter("held")}
            >
              موقوف (<span className="num">{fmt(counts.held)}</span>)
            </button>
          )}
          {counts.decided > 0 && (
            <button
              type="button"
              className={`chip ${statusFilter === "decided" ? "on" : ""}`}
              onClick={() => setStatusFilter("decided")}
            >
              اتاخد قرار (<span className="num">{fmt(counts.decided)}</span>)
            </button>
          )}
        </div>
        <div className="search-wrap">
          {Icons.search()}
          <input
            className="input"
            placeholder="دوّر بالاسم أو الرقم أو الكود…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>

      {live && actor && actor !== "owner" && (
        <Callout tone="warn">تحديد الحد ووقف الآجل ورجوعه للمالك بس، لأنهم بيبعتوا رسالة للعميل باسم المحل.</Callout>
      )}

      <div className="inbox">
        {visible.map(({ r, limit, isOwner, status, d, isHeld }) => {
          const excess = Math.max(0, r.owed - limit);
          const meterWidth = Math.min(100, status.ratio * 100);
          const meterTone = status.key === "over" ? "crit" : status.key === "near" ? "warn" : "";
          const draftVal = draft[r.party_id] ?? "";
          const draftNum = Number(draftVal);

          return (
            <div className={`inbox-row credit-row ${d ? "decided" : ""}`} key={r.party_id}>
              <div className="inbox-main" style={{ width: "100%" }}>
                <div className="inbox-top">
                  <span className={`pill ${status.pill}`}>{status.label}</span>
                  {isHeld && <span className="pill crit">الآجل موقوف</span>}
                  <span className="inbox-title"><Contact r={r} /></span>
                  <span style={{ color: "var(--muted)", fontSize: 12.5 }}>
                    <span className="num">{fmt(r.invoices)}</span> فاتورة · إجمالي{" "}
                    <span className="num">{fmt(r.bought)}</span> ج · آخر فاتورة <span className="num">{r.last}</span>
                  </span>
                </div>

                <div className="inbox-meta">
                  <span>
                    عليه: <strong className="num" style={{ color: "var(--text)" }}>{fmt(r.owed)}</strong> ج
                  </span>
                  <span>·</span>
                  <span>
                    الحد: <strong className="num" style={{ color: "var(--text)" }}>{fmt(limit)}</strong> ج{" "}
                    {isOwner ? (
                      <span className="pill teal" style={{ padding: "0 7px", fontSize: 10.5 }}>
                        حد المالك
                      </span>
                    ) : (
                      <EvidenceTag tag="scenario" customTip="الحد المقترح = شهر من مشترياته" />
                    )}
                  </span>
                  <span>·</span>
                  <span>
                    شراء شهري: <b className="num">{fmt(r.monthly)}</b> ج
                  </span>
                  <span>·</span>
                  <span>
                    الرصيد = <b className="num">{fmt(r.owed_months, 2)}</b> شهر شراء
                  </span>
                </div>

                <div className="meter-row">
                  <div className="meter-track" title={`${fmt(status.ratio * 100, 0)}% من الحد`}>
                    <div className={`meter-fill ${meterTone}`} style={{ width: `${meterWidth}%` }} />
                  </div>
                  <span className={`meter-label num ${meterTone}`}>
                    {fmt(status.ratio * 100, 0)}% من الحد
                    {excess > 0 ? ` (+${fmt(excess)} ج زيادة)` : ""}
                  </span>
                </div>

                <DecisionChip kind="credit" id={r.party_id} labels={CRE_LABELS} />
              </div>

              {live && (
                <div className="inbox-actions credit-actions">
                  <input
                    className="input inbox-input num"
                    type="number"
                    min="1"
                    step="500"
                    placeholder={String(limit)}
                    aria-label={`تحديد حد ${r.party_id}`}
                    value={draftVal}
                    onChange={(e) => setDraft((p) => ({ ...p, [r.party_id]: e.target.value }))}
                  />
                  <ActionBtn
                    variant="default"
                    disabled={!draftVal || !Number.isFinite(draftNum) || draftNum <= 0}
                    onClick={async () => {
                      const res = await decide("credit", r.party_id, "set_limit", { value: draftNum });
                      if (res && res.ok !== false) {
                        setDraft((p) => ({ ...p, [r.party_id]: "" }));
                      }
                    }}
                  >
                    حدّد
                  </ActionBtn>
                  {!isHeld ? (
                    <ActionBtn
                      variant={status.key === "over" ? "danger" : "default"}
                      disabled={!waReady(r)}
                      title={waReady(r) ? "بيوقف الآجل ويفتح واتساب برسالة للعميل" : "صحّح رقم العميل الأول"}
                      onClick={() => decide("credit", r.party_id, "hold")}
                    >
                      وقف الآجل + واتساب
                    </ActionBtn>
                  ) : (
                    <ActionBtn
                      variant="primary"
                      disabled={!waReady(r)}
                      title="بيرجّع الآجل ويفتح واتساب برسالة للعميل"
                      onClick={() => decide("credit", r.party_id, "release")}
                    >
                      رجّع الآجل + واتساب
                    </ActionBtn>
                  )}
                </div>
              )}
            </div>
          );
        })}
        {!filtered.length && <div className="empty-state">مفيش عملاء مطابقين للبحث أو الفلتر ده.</div>}
        {filtered.length > limitCount && (
          <div className="inbox-footer">
            <button type="button" className="btn sm" onClick={() => setLimitCount((n) => n + 25)}>
              {`عرض باقي العملاء (${fmt(filtered.length - limitCount)})`}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

/* ==================== 5. Cross-Sell Queue ==================== */
function CrossSummary() {
  const { st, live } = useOps();
  if (!live) return null;
  const ds = Object.values(st.decisions?.cross || {});
  const offered = ds.length;
  const bought = ds.filter((d) => d.decision === "bought").length;
  const no = ds.filter((d) => d.decision === "not_interested").length;
  const waiting = ds.filter((d) => d.decision === "offered").length;
  return (
    <div className="result-bar">
      <span>
        عروض اتبعتت: <b className="num">{offered}</b>
      </span>
      <span>
        مستني الرد: <b className="num">{waiting}</b>
      </span>
      <span>
        اشترى: <b className="num">{bought}</b>
      </span>
      <span>
        مش مهتم: <b className="num">{no}</b>
      </span>
      <span>
        نسبة نجاح العروض: <b className="num">{bought + no ? pct(bought / (bought + no)) : "—"}</b>
      </span>
    </div>
  );
}

export function CrossQueue({ pairFilter, onClearPairFilter }) {
  const { decide } = useOps();
  const waReady = useWaReady();
  // After the offer is sent the customer stays in the queue until we know if they bought.
  const isOpen = useCallback((r, d) => !d || d.decision === "offered", []);
  const [channel, setChannel] = useState("");

  const filter = useCallback(
    (r) => {
      if (channel && r.channel !== channel) return false;
      if (
        pairFilter &&
        !(
          (r.because === pairFilter.a && r.offer === pairFilter.b) ||
          (r.because === pairFilter.b && r.offer === pairFilter.a)
        )
      ) {
        return false;
      }
      return true;
    },
    [channel, pairFilter]
  );

  const search = useCallback(
    (r) => `${r.party_id} ${r.name || ""} ${r.phone || ""} ${r.because_label} ${r.offer_label} ${CH[r.channel] || ""}`,
    []
  );

  const { toolbar, list, footer, total, dec } = useQueue(SORTED_CROSS, "cross", "party_id", {
    filter,
    search,
    isOpen,
    placeholder: "دوّر باسم العميل أو رقمه أو العائلة…",
    initialLimit: 15,
  });

  const channelCounts = useMemo(() => {
    const c = { wholesale_credit: 0, retail: 0 };
    for (const r of SORTED_CROSS) c[r.channel] = (c[r.channel] || 0) + 1;
    return c;
  }, []);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <OfflineHint />
      <CrossSummary />
      <div className="chip-row">
        <button type="button" className={`chip ${!channel ? "on" : ""}`} onClick={() => setChannel("")}>
          كل القنوات
        </button>
        <button
          type="button"
          className={`chip ${channel === "wholesale_credit" ? "on" : ""}`}
          onClick={() => setChannel("wholesale_credit")}
        >
          {CH.wholesale_credit} (<span className="num">{fmt(channelCounts.wholesale_credit)}</span>)
        </button>
        <button
          type="button"
          className={`chip ${channel === "retail" ? "on" : ""}`}
          onClick={() => setChannel("retail")}
        >
          {CH.retail} (<span className="num">{fmt(channelCounts.retail)}</span>)
        </button>
        {pairFilter && (
          <button type="button" className="chip on" onClick={onClearPairFilter}>
            زوج مختار: {pairFilter.a} ↔ {pairFilter.b} ×
          </button>
        )}
      </div>
      {toolbar}
      <div className="inbox">
        {list.map((r) => {
          const cd = dec("cross", r.party_id);
          const decided = !!cd && cd.decision !== "offered";
          const sent = cd?.decision === "offered";
          return (
            <div className={`inbox-row ${decided ? "decided" : ""}`} key={r.party_id}>
              <div className="inbox-main">
                <div className="inbox-top">
                  <span className="inbox-title"><Contact r={r} /></span>
                  <span className={`pill ${r.channel === "wholesale_credit" ? "teal" : ""}`}>
                    {CH[r.channel] || r.channel}
                  </span>
                  <span className="num" style={{ fontWeight: 700 }}>
                    {fmt(r.value)} ج
                  </span>
                  <span style={{ fontSize: 12.5, color: "var(--muted)" }}>
                    · اشترى <span className="num">{r.families_bought}</span> عائلات
                  </span>
                </div>
                <div className="inbox-meta" style={{ color: "var(--text-2)" }}>
                  <span>
                    اشترى <strong>{r.because_label}</strong>، ومشتراش <strong>{r.offer_label}</strong> —{" "}
                    <b className="num">{pct(r.confidence)}</b> من اللي بيشتروا الأولى بيشتروا التانية
                  </span>
                  <span className="pill indigo">
                    lift <span className="num">{fmt(r.lift, 2)}</span>
                  </span>
                  <EvidenceTag tag="hypothesis" customTip="فرصة بيع مقترحة للتجربة مع العميل" />
                </div>
                <DecisionChip kind="cross" id={r.party_id} labels={CRO_LABELS} />
              </div>
              <div className="inbox-actions">
                {!sent && !decided && (
                  <ActionBtn
                    variant="primary"
                    disabled={!waReady(r)}
                    title={waReady(r) ? "بيفتح واتساب برسالة العرض للعميل" : "صحّح رقم العميل الأول"}
                    onClick={() => decide("cross", r.party_id, "offered")}
                  >
                    ابعت العرض واتساب
                  </ActionBtn>
                )}
                <ActionBtn variant={sent ? "primary" : "ghost"} onClick={() => decide("cross", r.party_id, "bought")}>
                  اشترى
                </ActionBtn>
                <ActionBtn variant="ghost" onClick={() => decide("cross", r.party_id, "not_interested")}>
                  مش مهتم
                </ActionBtn>
              </div>
            </div>
          );
        })}
        {!total && <div className="empty-state">مفيش فرص مطابقة للبحث أو الفلتر ده.</div>}
        {footer}
      </div>
    </div>
  );
}

/* ==================== Workflows & Decision Log ==================== */
const FLOWS = [
  {
    key: "actions",
    title: "رسايل العملاء على واتساب",
    when: "مع كل «ابعت تذكير» و«وقف/رجّع الآجل» و«ابعت العرض»",
    status: "live",
    statusLabel: "شغال",
    desc: "السيرفر بيكتب رسالة العميل ويفتح واتساب على رقمه والرسالة جاهزة، وn8n (Action Requests) بيسجّل كل رسالة اتبعتت. الإرسال الأوتوماتيك من غير ضغطة مستني WhatsApp Cloud API.",
    canRun: false,
  },
  {
    key: "digest",
    title: "الملخص اليومي للمالك",
    when: "كل يوم الساعة 08:00 + «شغّل دلوقتي»",
    status: "live",
    statusLabel: "شغال على n8n",
    desc: "n8n بيجمّع أهم الحالات ويكتب ملخص بالعربي، بيظهر هنا كامل وتبعته على واتساب بضغطة.",
    canRun: true,
    runLabel: "اعمل الملخص دلوقتي",
  },
  {
    key: "alerts",
    title: "التنبيهات",
    when: "مع تشغيل الـ pipeline + «شغّل دلوقتي»",
    status: "live",
    statusLabel: "شغال على n8n",
    desc: "بيحسب تنبيهات اليوم (متأخرات، تركّز، مخزون، أسماء) ويبعتها لـ n8n، وبتظهر هنا قايمة تقدر تبعتها على واتساب.",
    canRun: true,
    runLabel: "طلّع التنبيهات دلوقتي",
  },
  {
    key: "names",
    title: "تطبيق قرارات الأسماء",
    when: "بعد قرارات صفحة الأصناف",
    status: "live",
    statusLabel: "شغال",
    desc: "بيعيد ربط الأسماء بالكتالوج بالقرارات الجديدة، ويعيد التحليل ويبني الداشبورد من جديد، فالأرقام بتتحدث قدامك.",
    canRun: true,
    runLabel: "طبّق دلوقتي",
  },
];

export function FlowCards() {
  const { run, st, live, busy } = useOps();
  const [out, setOut] = useState({});
  const lastRun = (k) => st?.runs?.find((r) => r.workflow === k);

  return (
    <div className="grid g2">
      {FLOWS.map((f) => {
        const last = lastRun(f.key);
        const res = out[f.key];
        const text = res?.summary || (last ? `${last.at}: ${last.summary}` : "");
        return (
          <div className={`card flow-card ${f.status}`} key={f.key}>
            <div className="flow-card-head">
              <div>
                <div className="flow-card-title">{f.title}</div>
                <div className="flow-card-when">{f.when}</div>
              </div>
              <span className={`pill ${f.status === "live" ? "teal" : "warn"}`}>{f.statusLabel}</span>
            </div>
            <p className="flow-card-desc">{f.desc}</p>
            {f.canRun && live && (
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn primary sm"
                  disabled={busy}
                  onClick={async () => {
                    const r = await run(f.key);
                    if (r && r.ok !== false) setOut((prev) => ({ ...prev, [f.key]: r }));
                  }}
                >
                  {Icons.play()}
                  {f.runLabel}
                </button>
                {res?.wa_url && (
                  <a className="btn sm" href={res.wa_url} target="_blank" rel="noreferrer">
                    ابعته على واتساب
                  </a>
                )}
              </div>
            )}
            {f.canRun && !live && (
              <div style={{ fontSize: 12, color: "var(--muted)" }}>
                التشغيل متاح لما الداشبورد يتفتح من <code>python app/server.py</code>
              </div>
            )}
            {text && <pre className="run-output">{text}</pre>}
            {res?.items?.length ? (
              <ul className="run-list">
                {res.items.map((t, i) => (
                  <li key={i}>{t}</li>
                ))}
              </ul>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}

/* ==================== Owner inbox (overview) ==================== */
export function OwnerInbox({ go }) {
  const { st, live } = useOps();
  if (!live) return null;
  const today = st.today;
  const col = Object.fromEntries(W.collection.map((r) => [r.invoice_id, r]));
  const cre = Object.fromEntries(W.credit.map((r) => [r.party_id, r]));
  const items = [];
  for (const [id, d] of Object.entries(st.decisions?.collection || {})) {
    const r = col[id];
    if (!r) continue;
    if (d.decision === "dispute")
      items.push({ k: "d" + id, tone: "crit", page: "collection",
        text: `نزاع: ${r.name || r.party_id} · فاتورة ${r.number} · ${fmt(r.outstanding)} ج — ${d.note ? `«${d.note}»` : "(اتسجل من غير سبب)"}` });
    if (d.decision === "promised" && d.value <= today)
      items.push({ k: "p" + id, tone: "warn", page: "collection",
        text: `وعد جه ميعاده (${d.value}): ${r.name || r.party_id} · ${fmt(r.outstanding)} ج — كلّمه أو ابعت تذكير` });
  }
  for (const [id, d] of Object.entries(st.decisions?.credit || {})) {
    if (d.decision === "hold" && cre[id])
      items.push({ k: "h" + id, tone: "", page: "credit",
        text: `آجل موقوف: ${cre[id].name || id} · عليه ${fmt(cre[id].owed)} ج — البيع له كاش لحد ما يسدد` });
  }
  return (
    <div className="card" style={{ padding: 16 }}>
      <div className="flow-card-title" style={{ marginBottom: 8 }}>
        محتاج المالك (<span className="num">{items.length}</span>)
      </div>
      {!items.length ? (
        <div style={{ color: "var(--muted)", fontSize: 13 }}>مفيش نزاعات ولا وعود جه ميعادها ولا آجل موقوف دلوقتي.</div>
      ) : (
        <ul className="run-list">
          {items.map((it) => (
            <li key={it.k}>
              {it.tone && <span className={`pill ${it.tone}`}>!</span>} {it.text}{" "}
              <button type="button" className="link-btn" onClick={() => go(it.page)}>
                افتح
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const KIND_LABELS = {
  collection: "التحصيل",
  credit: "حدود الآجل",
  prices: "التسعير",
  cross: "فرص بيع",
  names: "الأصناف",
  reps: "المندوبين",
};
const ALL_DEC_LABELS = {
  ...COL_LABELS,
  ...NAM_LABELS,
  ...PRI_LABELS,
  ...CRE_LABELS,
  ...CRO_LABELS,
  ...REP_LABELS,
  reopen: "رجّع",
};

export function DecisionLog() {
  const { st, live } = useOps();
  if (!live) {
    return (
      <Callout tone="info">
        سجل القرارات الحي بيظهر لما الداشبورد يتفتح من السيرفر (<code>python app/server.py</code>).
      </Callout>
    );
  }
  if (!st.log || !st.log.length) {
    return (
      <div className="card">
        <div className="empty-state" style={{ padding: 20 }}>
          لسه مفيش قرارات متسجلة في الجلسة دي.
        </div>
      </div>
    );
  }
  return (
    <div className="table-wrap" style={{ maxHeight: 460 }}>
      <table>
        <thead>
          <tr>
            <th>الوقت</th>
            <th>المسؤول</th>
            <th>الطابور</th>
            <th>البند</th>
            <th>القرار</th>
            <th>القيمة</th>
            <th>n8n</th>
          </tr>
        </thead>
        <tbody>
          {st.log.map((r) => (
            <tr key={r.id}>
              <td className="num">{r.at}</td>
              <td>{ACTORS[r.actor] || r.actor}</td>
              <td>{KIND_LABELS[r.kind] || r.kind}</td>
              <td className="mono">{r.item_id}</td>
              <td>
                <span className="pill">{ALL_DEC_LABELS[r.decision] || r.decision}</span>
              </td>
              <td className="num">{formatDecisionValue(r.kind, r.decision, r.value) || "—"}</td>
              <td>{r.sent ? (r.sent.startsWith("failed") ? "فشل" : "اتبعت") : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
