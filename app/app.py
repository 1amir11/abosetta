import datetime
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

ROOT = Path(os.environ["ABOSETTA_ROOT"]) if "ABOSETTA_ROOT" in os.environ else Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"

st.set_page_config(page_title="لوحة تحكم أبو ستة", layout="wide")
st.markdown(
    "<style> .stApp { direction: rtl; text-align: right; } "
    ".stPlotlyChart, .stPlotlyChart svg { direction: ltr; text-align: left; }</style>",
    unsafe_allow_html=True,
)

FILE_COMMANDS = {
    "outputs/warehouse.db": "python scripts/02_build_warehouse.py <work_dir> <families_csv> <db_path>",
    "outputs/families.csv": "python scripts/02_build_warehouse.py <work_dir> <families_csv> <db_path>",
    "outputs/receivables_aging.csv": "python scripts/05_analytics.py data/clean outputs",
    "outputs/receivables_by_party.csv": "python scripts/05_analytics.py data/clean outputs",
    "outputs/receivables_summary.csv": "python scripts/05_analytics.py data/clean outputs",
    "outputs/customer_rfm.csv": "python scripts/05_analytics.py data/clean outputs",
    "outputs/concentration.csv": "python scripts/05_analytics.py data/clean outputs",
    "outputs/stock_coverage_family.csv": "python scripts/05_analytics.py data/clean outputs",
    "outputs/stock_estimate_product.csv": "python scripts/05_analytics.py data/clean outputs",
    "outputs/dq_report.csv": "python scripts/03_clean.py data/clean outputs",
    "outputs/cleaning_log.csv": "python scripts/03_clean.py data/clean outputs",
    "outputs/review_queue.csv": "python scripts/04_match_products.py data/clean outputs/product_families.csv data/manual outputs",
    "outputs/match_summary.csv": "python scripts/04_match_products.py data/clean outputs/product_families.csv data/manual outputs",
    "outputs/product_mapping.csv": "python scripts/04_match_products.py data/clean outputs/product_families.csv data/manual outputs",
}


@st.cache_data(ttl=60)
def _read_csv_cached(path):
    return pd.read_csv(path, encoding="utf-8-sig")


def _warn_missing(rel):
    st.warning(f"الملف غير موجود: {rel}\nالأمر الذي ينشئه: {FILE_COMMANDS.get(rel, 'unknown')}")


def _load_csv_file(path, rel):
    if not path.exists():
        _warn_missing(rel)
        return None
    return _read_csv_cached(str(path))


def load_csv(rel):
    return _load_csv_file(ROOT / rel, rel)


def _db_path():
    return OUT / "warehouse.db"


@st.cache_data(ttl=60)
def _cached_db_query(sql):
    conn = sqlite3.connect(str(_db_path()))
    try:
        return pd.read_sql_query(sql, conn)
    finally:
        conn.close()


def _load_db_table(table):
    if not _db_path().exists():
        _warn_missing("outputs/warehouse.db")
        return None
    try:
        return _cached_db_query(f"SELECT * FROM {table}")
    except Exception:
        st.warning(f"الجدول غير موجود في قاعدة البيانات: {table}")
        return None


def load_db(table):
    return _load_db_table(table)


@st.cache_data(ttl=60)
def _load_md_cached(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def load_problems_md():
    p = ROOT / "docs" / "03_PROBLEMS.md"
    if not p.exists():
        _warn_missing("docs/03_PROBLEMS.md")
        return None
    return _load_md_cached(str(p))


def is_ready(df):
    return df is not None and not df.empty


def money(x):
    try:
        return f"{float(x):,.0f}"
    except Exception:
        return "—"


def pct(x):
    try:
        return f"{float(x):.1f}%"
    except Exception:
        return "—"


def tag_caption(tag, text):
    st.caption(f"[{tag}] {text}")


def clean_str(v):
    if v is None:
        return ""
    s = str(v).strip()
    if s in ("", "nan", "None"):
        return ""
    return s


def render_overview():
    kpi_sales = load_db("kpi_sales_monthly")
    kpi_purchases = load_db("kpi_purchase_monthly")
    kpi_expenses = load_db("kpi_expense_monthly")
    rec_summary = load_csv("outputs/receivables_summary.csv")
    party_summary = load_db("kpi_party_summary")

    total_sales = 0.0
    retail_val = 0.0
    wholesale_val = 0.0
    if not is_ready(kpi_sales):
        st.info("البيانات غير متاحة: kpi_sales_monthly")
    else:
        total_sales = float(kpi_sales["value"].sum())
        retail_val = float(kpi_sales.loc[kpi_sales["channel"] == "retail", "value"].sum())
        wholesale_val = float(kpi_sales.loc[kpi_sales["channel"] == "wholesale_credit", "value"].sum())

    total_purchases = 0.0
    if not is_ready(kpi_purchases):
        st.info("البيانات غير متاحة: kpi_purchase_monthly")
    else:
        total_purchases = float(kpi_purchases["value"].sum())

    total_expenses = 0.0
    if not is_ready(kpi_expenses):
        st.info("البيانات غير متاحة: kpi_expense_monthly")
    else:
        total_expenses = float(kpi_expenses["value"].sum())

    total_outstanding = 0.0
    open_invoices = 0
    if not is_ready(rec_summary):
        aging = load_csv("outputs/receivables_aging.csv")
        if is_ready(aging):
            total_outstanding = float(aging["outstanding"].sum())
            open_invoices = int((aging["outstanding"] > 0).sum())
        else:
            st.info("البيانات غير متاحة: receivables_summary / receivables_aging")
    else:
        d = dict(zip(rec_summary["key"], rec_summary["value"]))
        total_outstanding = float(d.get("total_outstanding_retail", 0) or 0) + float(d.get("total_outstanding_wholesale", 0) or 0)
        open_invoices = int(float(d.get("open_invoices", 0) or 0))

    st.metric("إجمالي المبيعات", money(total_sales))
    tag_caption("computed", "مجموع قيم kpi_sales_monthly")
    st.metric("مبيعات retail", money(retail_val))
    tag_caption("computed", "تقسيم القناة retail")
    st.metric("مبيعات wholesale_credit", money(wholesale_val))
    tag_caption("computed", "تقسيم القناة wholesale_credit")
    st.metric("إجمالي المشتريات", money(total_purchases))
    tag_caption("computed", "مجموع قيم kpi_purchase_monthly")
    st.metric("إجمالي المصاريف", money(total_expenses))
    tag_caption("computed", "مجموع قيم kpi_expense_monthly")
    st.metric("إجمالي المديونيات", money(total_outstanding))
    tag_caption("computed", "total_outstanding من receivables_summary")
    st.metric("الفواتير المفتوحة", str(open_invoices))
    tag_caption("computed", "open_invoices من receivables_summary")

    if is_ready(kpi_sales):
        fig = px.bar(kpi_sales, x="month", y="value", color="channel", barmode="stack")
        fig.update_layout(template="plotly_white")
        st.plotly_chart(fig)
        tag_caption("computed", "مبيعات شهرية حسب القناة (مكدس)")

    wk = load_db("kpi_sales_weekly")
    if is_ready(wk):
        w = wk.groupby("week", as_index=False)["value"].sum()
        fig = px.line(w, x="week", y="value")
        fig.update_layout(template="plotly_white")
        st.plotly_chart(fig)
        tag_caption("computed", "إجمالي المبيعات الأسبوعية")

    if is_ready(party_summary):
        fd = str(party_summary["first_day"].min())
        ld = str(party_summary["last_day"].max())
        st.caption(f"[hypothesis] نافذة الزمنية: {fd} → {ld} | 10 أسابيع بس - النمو ≠ طلب")


def render_receivables():
    aging = load_csv("outputs/receivables_aging.csv")
    by_party = load_csv("outputs/receivables_by_party.csv")
    terms = st.number_input("شرط السداد بالأيام (scenario)", min_value=0, value=30, step=1)

    if not is_ready(aging):
        st.info("البيانات غير متاحة: receivables_aging")
    else:
        bucket = aging.groupby("bucket", as_index=False)["outstanding"].sum()
        fig = px.bar(bucket, x="bucket", y="outstanding")
        fig.update_layout(template="plotly_white")
        st.plotly_chart(fig)
        tag_caption("computed", "توزيع الإجباريات حسب الفترة")

        total_out = float(aging["outstanding"].sum())
        overdue = float(aging.loc[aging["age_days"] > terms, "outstanding"].sum())
        share = (overdue / total_out) if total_out else 0.0
        st.metric("المبلغ المتأخر (scenario)", money(overdue))
        tag_caption("scenario", f"إجمالي الإجباريات حيث age_days > {terms}")
        st.metric("نسبة المتأخر", pct(share))
        tag_caption("scenario", "نسبة من إجمالي الإجباريات")

    if is_ready(by_party):
        top15 = by_party.sort_values("rank").head(15) if "rank" in by_party.columns else by_party.head(15)
        st.dataframe(top15)
        tag_caption("computed", "أعلى 15 طرف من الإجباريات (receivables_by_party)")

    st.caption("[scenario] لا يوجد تحديد لمواعيد الاستحقاق؛ أي أجل متأخر هو سيناريو (scenario).")


def render_customers():
    conc = load_csv("outputs/concentration.csv")
    rfm = load_csv("outputs/customer_rfm.csv")

    if is_ready(conc):
        st.dataframe(conc)
        tag_caption("computed", "توزيع الاحتكار حسب القناة")
        for _, r in conc.iterrows():
            if clean_str(r.get("alert")) == "HIGH":
                st.markdown("<span style='color:#b30000'>HIGH</span>", unsafe_allow_html=True)

    channels = sorted(set(rfm["channel"])) if is_ready(rfm) else []
    segs = sorted(set(rfm["segment"])) if is_ready(rfm) else []
    ch_sel = st.selectbox("القناة", channels) if channels else None
    seg_sel = st.multiselect("الشريحة", segs) if segs else None

    filtered = None
    if is_ready(rfm):
        f = rfm
        if ch_sel is not None:
            f = f[f["channel"] == ch_sel]
        if seg_sel is not None and len(seg_sel) > 0:
            f = f[f["segment"].isin(seg_sel)]
        if is_ready(f):
            filtered = f
    if filtered is None or filtered.empty:
        if not is_ready(rfm):
            st.info("البيانات غير متاحة: customer_rfm")
        else:
            st.info("لا توجد بيانات بعد الفلترة")

    if filtered is not None and not filtered.empty:
        st.dataframe(filtered[["channel", "party_id", "recency_days", "frequency", "monetary", "rfm_sum", "segment"]])
        tag_caption("computed", "جدول RFM بعد فلترة القناة والشريحة")
        top10 = filtered.sort_values("monetary", ascending=False).head(10)
        fig = px.bar(top10, x="party_id", y="monetary")
        fig.update_layout(template="plotly_white")
        st.plotly_chart(fig)
        tag_caption("computed", "أعلى 10 عملاء من القيمة")

    if is_ready(rfm):
        for ch, g in rfm.groupby("channel"):
            tot = float(g["monetary"].sum())
            if tot > 0:
                share = float(g["monetary"].max()) / tot
                if share > 0.5:
                    st.warning(f"غالبًا حساب نقدي افتراضي: {ch} — أعلى طرف يحمل {pct(share)}")


def render_families():
    fam_sales = load_db("kpi_family_sales")
    fams = load_csv("outputs/families.csv")
    match = load_csv("outputs/match_summary.csv")
    cov = load_csv("outputs/stock_coverage_family.csv")

    if is_ready(fam_sales):
        label_map = {}
        if is_ready(fams):
            for _, r in fams.iterrows():
                label_map[str(r["code"])] = str(r["label_ar"])
        tmp = fam_sales.copy()
        tmp["label"] = [label_map.get(str(x), str(x)) for x in tmp["family"]]
        fig = px.bar(tmp, x="label", y="value")
        fig.update_layout(template="plotly_white")
        st.plotly_chart(fig)
        tag_caption("computed", "مبيعات العائلات (بالأسماء العربية)")

    if is_ready(match):
        st.dataframe(match)
        tag_caption("computed", "كيف يُحل الأسماء (match_summary)")

    if is_ready(cov):
        st.dataframe(cov)
        tag_caption("computed", "تغطية المخزون حسب العائلة")
        unres = float(cov["share_of_sold_revenue_unresolved_family"].sum())
        if unres > 0:
            st.warning(f"توزيع غير مكتمل: {unres:.1%} من إيراد الأصناف ينتمي لعائلات غير مكتملة (مثل F99)")


def render_stock_estimates():
    est = load_csv("outputs/stock_estimate_product.csv")
    snap = load_db("kpi_stock_snapshot")

    if not is_ready(est):
        st.info("البيانات غير متاحة: stock_estimate_product")
    else:
        est_sorted = est.sort_values("estimated_balance", ascending=True)
        st.dataframe(est_sorted)
        st.caption("مقدّر - البيع مش بيخصم من النظام (P3)")
        tag_caption("estimated", "رصيد مقدّر لكل منتج (من الربط والمشتريات فقط)")

    if not is_ready(snap):
        st.info("البيانات غير متاحة: kpi_stock_snapshot")
    else:
        total_stock = float(snap["stock_value"].sum())
        st.metric("إجمالي قيمة المخزون", money(total_stock))
        tag_caption("computed", "مجموع قيم المخزون في kpi_stock_snapshot")


def save_overrides(entries, name):
    if not name or not str(name).strip():
        st.warning("الاسم مطلوب (اسمك)")
        return
    path = ROOT / "data" / "manual" / "mapping_overrides.csv"
    cols = ["name_key", "product_id", "family", "decided_by", "decided_at", "note"]
    existing = []
    if path.exists():
        df = pd.read_csv(path, encoding="utf-8-sig")
        existing = df.to_dict("records")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
    existing_keys = set(clean_str(r.get("name_key")) for r in existing)
    new_rows = []
    for e in entries:
        if not e["chk"]:
            continue
        row = e["row"]
        nk = clean_str(row.get("name_key"))
        if nk in existing_keys:
            continue
        pid = clean_str(row.get("product_id")) or clean_str(row.get("suggested_product_id"))
        fam = e["fam_sel"] if e["fam_sel"] is not None else clean_str(row.get("family"))
        new_rows.append({
            "name_key": nk,
            "product_id": pid,
            "family": fam,
            "decided_by": name,
            "decided_at": datetime.date.today().isoformat(),
            "note": clean_str(row.get("note")),
        })
    if not new_rows:
        st.info("لا توجد قرارات جديدة للحفظ")
        return
    all_rows = existing + new_rows
    df = pd.DataFrame(all_rows, columns=cols)
    df.to_csv(path, index=False, encoding="utf-8-sig")


def render_review_queue():
    queue = load_csv("outputs/review_queue.csv")
    fams = load_csv("outputs/families.csv")
    pm = load_csv("outputs/product_mapping.csv")

    family_codes = []
    if is_ready(fams):
        family_codes = [str(c) for c in fams["code"].tolist()]

    fam_map = {}
    if is_ready(pm):
        for _, r in pm.iterrows():
            fam_map[str(r["name_key"])] = clean_str(r.get("family"))

    name = st.text_input("اسمك", key="reviewer_name")

    top = pd.DataFrame()
    if is_ready(queue):
        top = queue.sort_values("priority_rank", ascending=True).head(50).reset_index(drop=True)

    for _, row in top.iterrows():
        name_key = clean_str(row.get("name_key"))
        sample_name = clean_str(row.get("sample_name")) or clean_str(row.get("name_key"))
        sug_name = clean_str(row.get("suggested_product_name"))
        sug_fam = clean_str(row.get("suggested_family"))
        vt = row.get("value_total") if "value_total" in row else None
        st.caption(f"{sample_name} | {sug_name} | العائلة: {sug_fam} | القيمة: {money(vt)}")
        current_fam = clean_str(row.get("family"))
        mapped_fam = fam_map.get(name_key, "")
        default_fam = sug_fam if sug_fam in family_codes else (mapped_fam if mapped_fam in family_codes else (current_fam if current_fam in family_codes else (family_codes[0] if family_codes else None)))
        idx = family_codes.index(default_fam) if default_fam is not None else 0
        if family_codes:
            st.selectbox("العائلة", family_codes, index=idx, key=f"fam_{name_key}")
        st.checkbox("اعتمد", value=False, key=f"approve_{name_key}")

    entries = []
    for _, row in top.iterrows():
        name_key = clean_str(row.get("name_key"))
        chk_key = f"approve_{name_key}"
        if chk_key not in st.session_state or not st.session_state[chk_key]:
            continue
        fam_key = f"fam_{name_key}"
        fam_sel = st.session_state[fam_key] if (family_codes and fam_key in st.session_state) else None
        entries.append({"row": row, "chk": True, "fam_sel": fam_sel})

    if st.button("احفظ القرارات"):
        save_overrides(entries, name)

    if st.button("أعد التشغيل"):
        rerun_scripts()


def rerun_scripts():
    cmds = [
        [sys.executable, "scripts/04_match_products.py", "data/clean", "outputs/product_families.csv", "data/manual", "outputs"],
        [sys.executable, "scripts/05_analytics.py", "data/clean", "outputs"],
    ]
    for cmd in cmds:
        st.write(f"الأمر: {' '.join(cmd)}")
        try:
            res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            st.warning("انتهت المهلة (timeout = 300s)")
            continue
        st.write(f"كود الإرجاع: {res.returncode}")
        lines = (res.stdout or "").strip().splitlines()
        for line in lines[-8:]:
            st.write(line)
        if res.stderr:
            st.write("stderr:")
            for line in res.stderr.strip().splitlines()[-8:]:
                st.write(line)
    st.cache_data.clear()


def render_data_quality():
    dq = load_db("dq_checks")
    if not is_ready(dq):
        st.info("البيانات غير متاحة: dq_checks")
    else:
        pass_col = "pass" if "pass" in dq.columns else ("passed" if "passed" in dq.columns else None)
        for _, r in dq.iterrows():
            if pass_col is not None:
                ok = r[pass_col] == 1
            else:
                ok = clean_str(r.get("expected")) == clean_str(r.get("actual"))
            status = "PASS" if ok else "FAIL"
            color = "#0a7a0a" if ok else "#b30000"
            st.markdown(
                f"{clean_str(r.get('check_name'))} | expected={clean_str(r.get('expected'))} | actual={clean_str(r.get('actual'))} | <span style='color:{color}'>{status}</span>",
                unsafe_allow_html=True,
            )

    dqr = load_csv("outputs/dq_report.csv")
    if is_ready(dqr):
        st.dataframe(dqr)
        tag_caption("computed", "قائمة فحوصات DQ (dq_report)")

    cl = load_csv("outputs/cleaning_log.csv")
    if is_ready(cl):
        st.dataframe(cl)
        tag_caption("computed", "سجل قواعد التنظيف (cleaning_log)")

    md = load_problems_md()
    if md is not None:
        st.markdown(md)


def main():
    titles = [
        "نظرة عامة",
        "مديونيات",
        "العملاء",
        "الأصناف والعائلات",
        "مخزون مقدّر",
        "طابور مراجعة الأصناف",
        "جودة البيانات والمشاكل",
    ]
    funcs = [
        render_overview,
        render_receivables,
        render_customers,
        render_families,
        render_stock_estimates,
        render_review_queue,
        render_data_quality,
    ]
    page = st.sidebar.radio("الصفحات", titles)

    dbp = ROOT / "outputs" / "warehouse.db"
    if dbp.exists():
        mtime = datetime.datetime.fromtimestamp(dbp.stat().st_mtime)
        st.sidebar.markdown(f"آخر تحديث للـwarehouse: {mtime:%Y-%m-%d %H:%M}")
    else:
        st.sidebar.markdown("آخر تحديث للـwarehouse: غير متوفر")

    ps = load_db("kpi_party_summary")
    if is_ready(ps):
        st.sidebar.markdown(f"نافذة البيانات: {ps['first_day'].min()} → {ps['last_day'].max()}")

    idx = titles.index(page) if page in titles else 0
    funcs[idx]()


if __name__ == "__main__":
    main()
