"""Build dashboard/src/data.json: every number the dashboard shows, with its tag.

Reads prepared sources: outputs/warehouse.db (SQL views), outputs/*.csv, data/clean/*.csv,
docs/03_PROBLEMS.md, plus customer name + phone from the raw backup (read-only) so each queue row can be acted on.
The output holds party-level contact data, so it is gitignored. The dashboard displays this file and computes nothing.
Run from the project root:  python scripts/07_build_dashboard_data.py
"""
import datetime as dt
import json
import os
import re
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
CLEAN = ROOT / "data" / "clean"
DEST = ROOT / "dashboard" / "src" / "data.json"


def csv(path):
    return pd.read_csv(path, encoding="utf-8-sig")


def q(con, sql):
    return pd.read_sql_query(sql, con)


def rows(df, cols=None):
    df = df if cols is None else df[cols]
    return json.loads(df.to_json(orient="records", force_ascii=False))


def r2(x):
    return round(float(x), 2)


con = sqlite3.connect(OUT / "warehouse.db")
families = csv(OUT / "families.csv").rename(columns={"code": "family", "label_ar": "label"})
fam_label = dict(zip(families.family, families.label))

# ---------- sales spine (warehouse, SQL) ----------
inv = q(con, "SELECT * FROM v_sales_invoice")
inv["total"] = inv["total"].astype(float)
inv["week"] = pd.to_datetime(inv["invoiceDate"]).dt.strftime("%G-W%V")
sales_by_ch = inv.groupby("channel")["total"].sum()
window = (inv["invoiceDate"].min(), inv["invoiceDate"].max())

monthly = q(con, "SELECT month, channel, invoices, value FROM kpi_sales_monthly")
purch_m = q(con, "SELECT month, purchases, value FROM kpi_purchase_monthly")
exp = csv(CLEAN / "expenses.csv")
exp_m = exp.groupby("expense_month")["amount"].sum()
months = sorted(set(monthly.month) | set(purch_m.month))
monthly_out = []
for m in months:
    mm = monthly[monthly.month == m]
    monthly_out.append({
        "month": m,
        "retail": r2(mm.loc[mm.channel == "retail", "value"].sum()),
        "wholesale": r2(mm.loc[mm.channel == "wholesale_credit", "value"].sum()),
        "retail_invoices": int(mm.loc[mm.channel == "retail", "invoices"].sum()),
        "wholesale_invoices": int(mm.loc[mm.channel == "wholesale_credit", "invoices"].sum()),
        "purchases": r2(purch_m.loc[purch_m.month == m, "value"].sum()),
        "expenses": r2(exp_m.get(m, 0.0)),
    })

weekly = (inv.groupby(["week", "channel"])["total"].sum().unstack(fill_value=0).reset_index())
weekly_out = [{"week": w["week"], "retail": r2(w.get("retail", 0)), "wholesale": r2(w.get("wholesale_credit", 0))}
              for _, w in weekly.iterrows()]

# ---------- families ----------
fam_sales = q(con, "SELECT family, lines, qty, value FROM kpi_family_sales")
cover = csv(OUT / "stock_coverage_family.csv")
fam = families.merge(fam_sales, on="family", how="left").merge(
    cover[["family", "purchased_cost", "sold_to_purchased_ratio"]], on="family", how="left").fillna(0)
fam_total = fam["value"].sum()
fam["share"] = (fam["value"] / fam_total).round(4)
fam = fam.sort_values("value", ascending=False)

# ---------- payments ----------
pay = csv(CLEAN / "invoice_payments.csv")
pay_mix = pay.groupby("method")["amount"].agg(["count", "sum"]).reset_index().sort_values("sum", ascending=False)

# ---------- receivables ----------
rsum = dict(csv(OUT / "receivables_summary.csv").values)
aging = csv(OUT / "receivables_aging.csv")
bucket_order = ["0-7", "8-14", "15-30", "31-60", "61-90", "90+"]
aging_b = aging.groupby(["bucket", "channel"])["outstanding"].sum().unstack(fill_value=0)
aging_out = [{"bucket": b, "retail": r2(aging_b.loc[b].get("retail", 0)) if b in aging_b.index else 0,
              "wholesale": r2(aging_b.loc[b].get("wholesale_credit", 0)) if b in aging_b.index else 0}
             for b in bucket_order if b in aging_b.index]
by_party = csv(OUT / "receivables_by_party.csv").sort_values("outstanding_total", ascending=False)

# ---------- customers ----------
conc = csv(OUT / "concentration.csv")
rfm = csv(OUT / "customer_rfm.csv")
rfm_seg = rfm.groupby(["channel", "segment"]).agg(parties=("party_id", "count"), value=("monetary", "sum")).reset_index()
party_sum = q(con, "SELECT * FROM kpi_party_summary ORDER BY value DESC")

# ---------- suppliers / stock ----------
suppliers = q(con, "SELECT * FROM kpi_supplier_summary ORDER BY value DESC")
bal = q(con, "SELECT * FROM kpi_party_balance")
stock = q(con, "SELECT * FROM kpi_stock_snapshot ORDER BY stock_value DESC")
moves = csv(CLEAN / "inventory_movements.csv")
products = csv(CLEAN / "products.csv")

# ---------- catalogue / matching ----------
match = csv(OUT / "match_summary.csv")
review = csv(OUT / "review_queue.csv").sort_values("priority_rank")
approvals = csv(CLEAN / "approvals.csv")

# ---------- expenses ----------
exp_cat = exp.groupby("expense_category")["amount"].agg(["count", "sum"]).reset_index().sort_values("sum", ascending=False)

# ---------- data quality ----------
dq_clean = csv(OUT / "dq_report.csv")
dq_wh = q(con, "SELECT * FROM dq_checks")
clog = csv(OUT / "cleaning_log.csv")

# ---------- problems (single source: docs/03_PROBLEMS.md) ----------
problems = []
for line in (ROOT / "docs" / "03_PROBLEMS.md").read_text(encoding="utf-8").splitlines():
    if not re.match(r"^\| P\d", line):
        continue
    cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
    pid, title, evidence, impact, tag = cells[:5]
    problems.append({"id": pid, "title": title, "evidence": evidence, "impact": impact, "tag": tag,
                     "verified": len(cells) == 5 or "☑" in cells[5]})  # build-time table is all double-checked

# ---------- alerts (what n8n receives) ----------
alerts_path = OUT / "alerts_payload.json"
alerts = json.loads(alerts_path.read_text(encoding="utf-8"))["alerts"] if alerts_path.exists() else []

# ---------- headline KPIs ----------
sale_inv = inv[inv["is_sale"].astype(str) == "1"]
kpi = {
    "sales_total": r2(sales_by_ch.sum()),
    "sales_retail": r2(sales_by_ch.get("retail", 0)),
    "sales_wholesale": r2(sales_by_ch.get("wholesale_credit", 0)),
    "invoices_sale": int(len(inv)),
    "invoices_retail": int((inv.channel == "retail").sum()),
    "invoices_wholesale": int((inv.channel == "wholesale_credit").sum()),
    "purchases_total": r2(purch_m["value"].sum()),
    "purchases_n": int(purch_m["purchases"].sum()),
    "expenses_total": r2(exp["amount"].sum()),
    "expenses_n": int(len(exp)),
    "outstanding_retail": r2(float(rsum["total_outstanding_retail"])),
    "outstanding_wholesale": r2(float(rsum["total_outstanding_wholesale"])),
    "open_invoices": int(rsum["open_invoices"]),
    "top3_share_outstanding": float(rsum["top3_party_share_of_outstanding"]),
    "share_overdue_scenario": float(rsum["share_overdue_scenario"]),
    "terms_days_scenario": int(rsum["terms_days_scenario"]),
    "customers": int(len(csv(CLEAN / "customers.csv"))),
    "parties_billed_retail": int(conc.loc[conc.channel == "retail", "parties"].iloc[0]),
    "parties_billed_wholesale": int(conc.loc[conc.channel == "wholesale_credit", "parties"].iloc[0]),
    "importers_registered": int((csv(CLEAN / "parties.csv").type == "importer").sum()),
    "suppliers_registered": int((csv(CLEAN / "parties.csv").type == "supplier").sum()),
    "suppliers_active": int(len(suppliers)),
    "products": int(len(products)),
    "products_without_sale_price": int((products["salePrice"].fillna(0) == 0).sum()),
    "families": int((families.family != "F99").sum()),
    "lines": int(match["lines"].sum()),
    "distinct_names": int(match["distinct_names"].sum()),
    "approvals_pending": int((approvals.status == "pending").sum()),
    "stock_value_book": r2(stock["stock_value"].sum()),
    "stock_moves": int(len(moves)),
    "stock_sale_moves": int(moves["is_sale_movement"].astype(str).isin(["1", "True", "true"]).sum()),
    "retail_top1_share": float(conc.loc[conc.channel == "retail", "top1_share"].iloc[0]),
    "wholesale_top1_share": float(conc.loc[conc.channel == "wholesale_credit", "top1_share"].iloc[0]),
    "wholesale_top3_share": float(conc.loc[conc.channel == "wholesale_credit", "top3_share"].iloc[0]),
    "family_known_value_share": r2(1 - float(match.loc[match.method == "unresolved", "value_share"].iloc[0])),
    "dq_checks_clean": int(len(dq_clean)), "dq_checks_clean_pass": int((dq_clean.status == "PASS").sum()),
    "dq_checks_wh": int(len(dq_wh)), "dq_checks_wh_pass": int(dq_wh["pass"].astype(int).sum()),
}

# ---------- solutions (design; status from the repo state) ----------
solutions = [
    {"id": "S1", "title": "طبقة داتا موحّدة ونضيفة", "problems": ["P13", "P7", "P9", "P14"], "kind": "توفير وقت",
     "what": "استخراج من غير بيانات شخصية ← تنضيف بـ 47 فحص ← warehouse SQLite بـ 17 فحص. كل تعديل متسجل في cleaning log.",
     "layers": {"insight": "صفحة جودة الداتا", "automation": "التشغيل اليومي بالترتيب (Task Scheduler)", "ai": "—"},
     "owner": "المالك / المحاسب", "kpi": "فحوص PASS = 100% كل يوم", "status": "built"},
    {"id": "S2", "title": "ربط الأصناف بالكتالوج + طابور مراجعة", "problems": ["P1", "P2", "P4"], "kind": "توفير وقت",
     "what": "كل اسم مكتوب بالإيد بيتربط بعائلة (13 عائلة) أو صنف. اللي مش واضح بيروح طابور مرتب بالقيمة، والمالك يعتمد.",
     "layers": {"insight": "صفحة الأصناف والكتالوج", "automation": "تنبيه بعدد العناصر المستنية", "ai": "تصنيف الأسماء العربي بموديل (deepseek، 37/40 في الاختبار)"},
     "owner": "المالك / الأدمن", "kpi": "نسبة قيمة المبيعات المعروفة عائلتها ↑ (من 89%)", "status": "built"},
    {"id": "S3", "title": "تحصيل الآجل بالأولوية", "problems": ["P5", "P18"], "kind": "pain + فلوس",
     "what": "عمر كل دين، وترتيب العملاء بالمبلغ والأقدمية، وتنبيه يومي بالمتأخر. شروط الدفع 30 يوم افتراض لحد ما المالك يحدد.",
     "layers": {"insight": "صفحة التحصيل", "automation": "n8n: Alerts Intake + Daily Digest ← Telegram", "ai": "صياغة رسالة التذكير (مخطط)"},
     "owner": "المالك / المحاسب", "kpi": "المتأخر (سيناريو) ↓ ، أيام التحصيل ↓", "status": "partial",
     "status_note": "الـ workflows منشورين ومتجربين؛ إرسال Telegram مستني bot وchat_id"},
    {"id": "S4", "title": "إنذار التركّز وتقسيم العملاء (RFM)", "problems": ["P6", "P8", "P16+P17", "P19", "P15"], "kind": "خطر",
     "what": "تقسيم العملاء Top / Core / Low at risk بدل «عادي» للكل، وإنذار لما عميل واحد يعدّي نسبة من القناة.",
     "layers": {"insight": "صفحة العملاء", "automation": "تنبيه concentration_high", "ai": "—"},
     "owner": "المالك / المبيعات", "kpi": "حصة أكبر عميل جملة ↓ من 51%", "status": "built"},
    {"id": "S5", "title": "مخزون مقدّر لحد ما البيع يخصم", "problems": ["P3", "P2"], "kind": "فلوس",
     "what": "رصيد مقدّر = المشتريات − المبيعات المربوطة، وتغطية بالقيمة لكل عائلة. الحل الحقيقي: تفعيل خصم المخزون في السيستم.",
     "layers": {"insight": "صفحة المشتريات والمخزون", "automation": "تنبيه stock_unreliable", "ai": "—"},
     "owner": "المشتريات", "kpi": "حركات بيع في المخزون > 0", "status": "built"},
    {"id": "S6", "title": "هامش تقديري لكل عائلة", "problems": ["P2"], "kind": "فلوس",
     "what": "تكلفة الشراء من فواتير الموردين مقابل سعر البيع للأصناف المربوطة. هيفضل scenario لحد ما التكلفة تتسجل على البيع.",
     "layers": {"insight": "صفحة التسعير (مخطط)", "automation": "تنبيه بيع تحت التكلفة (مخطط)", "ai": "—"},
     "owner": "المالك", "kpi": "نسبة البنود اللي ليها تكلفة ↑", "status": "planned"},
    {"id": "S7", "title": "أهداف المندوبين", "problems": ["P10"], "kind": "إدارة",
     "what": "هدف شهري لكل مندوب يتحط من المالك، والداشبورد يقارن الفعلي بالهدف.",
     "layers": {"insight": "صفحة المبيعات (مخطط)", "automation": "ملخص أسبوعي للمندوب (مخطط)", "ai": "—"},
     "owner": "المالك", "kpi": "مندوبين ليهم هدف = 6/6", "status": "planned"},
    {"id": "S8", "title": "توقّع طلب على مستوى العائلة", "problems": ["P12"], "kind": "تخطيط",
     "what": "baseline أسبوعي لكل عائلة. 10 أسابيع وزيادة من اعتماد السيستم، فهو scenario للتخطيط مش وعد.",
     "layers": {"insight": "صفحة التوقع (مخطط)", "automation": "—", "ai": "—"},
     "owner": "المشتريات", "kpi": "خطأ التوقع بيتقاس كل أسبوع", "status": "planned"},
]

# ---------- full data explorer (PII-free) ----------
lines_res = csv(OUT / "line_resolution.csv")
items = csv(CLEAN / "invoice_items.csv").merge(lines_res[["invoiceId", "lineNo", "family", "method"]], on=["invoiceId", "lineNo"], how="left")
tables = {
    "الفواتير": rows(inv, ["number", "channel", "accountPartyId", "invoiceDate", "total", "payments_total", "outstanding", "status", "n_items"]),
    "بنود الفواتير": rows(items, ["invoiceId", "lineNo", "name", "qty", "unitPrice", "lineTotal", "family", "method"]),
    "مديونيات (عمر كل فاتورة)": rows(aging, ["number", "party_id", "channel", "invoice_date", "total", "paid", "outstanding", "age_days", "bucket"]),
    "العملاء (RFM)": rows(rfm, ["channel", "party_id", "recency_days", "frequency", "monetary", "avg_invoice", "segment"]),
    "الأصناف (الكتالوج)": rows(products, ["sku", "name", "costPrice", "salePrice", "needsSetup", "active"]),
    "رصيد المخزون الدفتري": rows(stock, ["name", "qty", "costPrice", "stock_value"]),
    "ربط الأسماء بالأصناف": rows(csv(OUT / "product_mapping.csv").sort_values("value_total", ascending=False),
                                 ["sample_name", "product_name", "family", "method", "confidence", "times_sold", "value_total"]),
    "المشتريات": rows(csv(CLEAN / "purchases.csv"), ["id", "supplierId", "invoiceDate", "total", "status", "n_items", "payments_total"]),
    "بنود المشتريات": rows(csv(CLEAN / "purchase_items.csv"), ["purchaseId", "name", "qty", "unitCost", "lineTotal"]),
    "المصاريف": rows(exp, ["expense_month", "expense_category", "amount", "paymentMethod"]),
    "الموردين": rows(suppliers),
    "أرصدة الأطراف (ledger)": rows(bal),
}

# ---------- work queues (the dashboard solves from these; decisions go through app/server.py) ----------
# Collection: one row per open invoice. Stage by invoice age = a proposal until the owner sets payment terms (scenario).
def stage_of(age):
    return "call" if age > 30 else "second" if age > 14 else "first" if age > 7 else "new"

cq = aging[aging["outstanding"] > 0.005].copy()
cq["stage"] = cq["age_days"].map(stage_of)
cq = cq.sort_values(["age_days", "outstanding"], ascending=[False, False])
work_collection = rows(cq, ["invoice_id", "number", "party_id", "channel", "invoice_date", "total", "paid", "outstanding", "age_days", "stage"])

# Names: the full review queue, highest value first. A decision is written to data/manual/mapping_overrides.csv.
rq = review.sort_values("value_total", ascending=False)
work_names = rows(rq, ["name_key", "sample_name", "family", "method", "times_sold", "value_total",
                       "suggested_product_id", "suggested_product_name", "suggested_family"])

# Prices: every catalog product has salePrice = 0 (P2). Suggest one per product.
# Real sold price (median of name-matched sale lines) when it is consistent with cost (0.9x..2x) -> computed.
# Otherwise cost x the typical markup of the consistent products -> scenario; ratio < 0.9 usually means the cost is
# per purchase unit (roll / box) and the sale is per metre / piece, so the owner must confirm the sale unit.
sale_lines = (csv(CLEAN / "invoice_items.csv").merge(lines_res[["invoiceId", "lineNo", "product_id"]], on=["invoiceId", "lineNo"])
              .merge(inv[["id"]], left_on="invoiceId", right_on="id"))
sale_lines = sale_lines[sale_lines["product_id"].notna()]
sold = sale_lines.groupby("product_id").agg(sold_lines=("unitPrice", "size"), sold_median=("unitPrice", "median"),
                                            sold_min=("unitPrice", "min"), sold_max=("unitPrice", "max"))
pq = products[["id", "sku", "name", "costPrice"]].merge(sold, left_on="id", right_index=True, how="left")
pq["ratio"] = pq["sold_median"] / pq["costPrice"]
consistent = pq[(pq["ratio"] >= 0.9) & (pq["ratio"] <= 2)]
markup = float(consistent["ratio"].median())
def suggest(r):
    if pd.notna(r.ratio) and 0.9 <= r.ratio <= 2:
        return r.sold_median, "sold", "computed"
    basis = "unit" if pd.notna(r.ratio) else "markup"
    return round(r.costPrice * markup / 5) * 5, basis, "scenario"
sug = pq.apply(suggest, axis=1, result_type="expand")
pq["suggested"], pq["basis"], pq["tag"] = sug[0], sug[1], sug[2]
pq["basis_rank"] = pq["basis"].map({"sold": 0, "unit": 1, "markup": 2})
pq = pq.sort_values(["basis_rank", "sold_lines", "costPrice"], ascending=[True, False, False])
work_prices = rows(pq.rename(columns={"id": "product_id"}),
                   ["product_id", "sku", "name", "costPrice", "sold_lines", "sold_median", "sold_min", "sold_max", "ratio", "suggested", "basis", "tag"])

# Customers: next best action per party (segment computed, action = suggestion to test with the owner -> hypothesis).
ACTION = {
    ("wholesale_credit", "Top"): "متابعة شخصية من المالك + حد آجل مكتوب",
    ("wholesale_credit", "Core"): "عرض عائلات مكمّلة في الزيارة الجاية",
    ("wholesale_credit", "Low/At risk"): "مكالمة رجوع: آخر مرة اشترى من بدري",
    ("retail", "Top"): "التأكد إنه حساب حقيقي (P17) قبل أي عرض",
    ("retail", "Core"): "رسالة بالجديد في العائلة اللي بيشتريها",
    ("retail", "Low/At risk"): "رسالة رجوع بعرض بسيط",
}
cust = rfm.copy()
cust["action"] = [ACTION.get((c, s), "") for c, s in zip(cust["channel"], cust["segment"])]
owed = by_party.set_index("party_id")["outstanding_total"]
cust["owed"] = cust["party_id"].map(owed).fillna(0)
cust = cust.sort_values("monetary", ascending=False)
work_customers = rows(cust, ["party_id", "channel", "segment", "recency_days", "frequency", "monetary", "owed", "action"])

# Stock: estimated, value-based by family + per product (P3: no sale movements, so the book balance never goes down).
stock_fam = csv(OUT / "stock_coverage_family.csv").sort_values("sold_to_purchased_ratio", ascending=False)
work_stock_family = rows(stock_fam, ["family", "family_name", "purchased_cost", "sold_revenue", "sold_to_purchased_ratio", "lines_sold"])
stock_prod = csv(OUT / "stock_estimate_product.csv").sort_values("sold_qty_matched", ascending=False)
work_stock_product = rows(stock_prod, ["product_id", "product_name", "purchased_qty", "sold_qty_matched", "estimated_balance"])

work = {"collection": work_collection, "names": work_names, "prices": work_prices, "markup": r2(markup),
        "markup_n": int(len(consistent)), "customers": work_customers,
        "stock_family": work_stock_family, "stock_product": work_stock_product}

# ---------- business-specific tools (beyond queues) ----------
import itertools
from collections import Counter

sale_inv = csv(CLEAN / "invoices.csv")
sale_inv = sale_inv[sale_inv["is_sale"] == 1]
days = (pd.to_datetime(sale_inv["invoiceDate"]).max() - pd.to_datetime(sale_inv["invoiceDate"]).min()).days + 1

# 1. Credit limits for wholesale-on-credit customers (P5/P6). Owed vs their own monthly buying.
#    Suggested limit = one month of the customer's average buying, rounded up to 1,000 (scenario until the owner sets it).
w = sale_inv[sale_inv["channel"] == "wholesale_credit"]
cr = w.groupby("accountPartyId").agg(bought=("total", "sum"), invoices=("id", "size"),
                                     owed=("outstanding", lambda x: x.clip(lower=0).sum()),
                                     last=("invoiceDate", "max")).reset_index()
cr["monthly"] = cr["bought"] / days * 30
cr["owed_months"] = (cr["owed"] / cr["monthly"]).where(cr["monthly"] > 0)
cr["suggested_limit"] = (-(-cr["monthly"] // 1000) * 1000).clip(lower=1000)
cr = cr.sort_values("owed", ascending=False).rename(columns={"accountPartyId": "party_id"})
work_credit = rows(cr.round(2), ["party_id", "bought", "invoices", "owed", "monthly", "owed_months", "suggested_limit", "last"])

# 2. "Who buys X also buys Y": family co-occurrence on sale invoices (F99 excluded). Lift > 1 = together more than chance.
fam_lines = csv(CLEAN / "invoice_items.csv").merge(lines_res[["invoiceId", "lineNo", "family"]], on=["invoiceId", "lineNo"])
fam_lines = fam_lines.merge(sale_inv[["id", "accountPartyId", "channel"]], left_on="invoiceId", right_on="id")
fam_lines = fam_lines[fam_lines["family"] != "F99"]
baskets = fam_lines.groupby("invoiceId")["family"].apply(lambda x: sorted(set(x)))
N = len(baskets)
fc = Counter(f for b in baskets for f in b)
pc = Counter(p for b in baskets if len(b) > 1 for p in itertools.combinations(b, 2))
pairs = []
for (a, b), n in pc.items():
    if n < 8:
        continue
    lift = (n / N) / ((fc[a] / N) * (fc[b] / N))
    if lift < 1.1:
        continue
    pairs.append({"a": a, "b": b, "a_label": fam_label.get(a, a), "b_label": fam_label.get(b, b), "together": n,
                  "p_b_given_a": round(n / fc[a], 3), "p_a_given_b": round(n / fc[b], 3), "lift": round(lift, 2)})
pairs.sort(key=lambda r: (-r["lift"], -r["together"]))
# per customer: families they already buy -> the best partner family they have never bought from us (hypothesis).
cust_fams = fam_lines.groupby(["accountPartyId", "channel"])["family"].apply(set).reset_index()
cust_val = sale_inv.groupby("accountPartyId")["total"].sum()
cross = []
for r in cust_fams.itertuples():
    best = None
    for p in pairs:
        for have, miss, conf in ((p["a"], p["b"], p["p_b_given_a"]), (p["b"], p["a"], p["p_a_given_b"])):
            if have in r.family and miss not in r.family and (best is None or conf * p["lift"] > best[3]):
                best = (have, miss, conf, conf * p["lift"], p["lift"])
    if best:
        cross.append({"party_id": r.accountPartyId, "channel": r.channel, "value": r2(cust_val.get(r.accountPartyId, 0)),
                      "families_bought": len(r.family), "because": best[0], "because_label": fam_label.get(best[0]),
                      "offer": best[1], "offer_label": fam_label.get(best[1]), "confidence": round(best[2], 3), "lift": best[4]})
cross.sort(key=lambda r: -r["value"])

# 3. Sales reps (P10): every sale invoice carries salesCode; all 6 reps have target = 0.
inv_m = sale_inv.assign(month=sale_inv["invoiceDate"].str[:7])
reps = inv_m.groupby("salesCode").agg(invoices=("id", "size"), value=("total", "sum"),
                                      customers=("accountPartyId", "nunique")).reset_index()
rep_m = inv_m.groupby(["salesCode", "month"])["total"].sum().reset_index()
reps["monthly"] = [rows(rep_m[rep_m.salesCode == c][["month", "total"]]) for c in reps.salesCode]
reps["share"] = reps["value"] / reps["value"].sum()
work_reps = rows(reps.sort_values("value", ascending=False).round(4), ["salesCode", "invoices", "value", "customers", "share", "monthly"])

work["credit"] = work_credit
work["pairs"] = pairs[:15]
work["cross"] = cross
work["reps"] = work_reps
work["window_days"] = int(days)

data = {
    "meta": {"name": "أبو ستة", "as_of": rsum["as_of"], "window_start": window[0], "window_end": window[1],
             "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
             "sources": "outputs/warehouse.db + outputs/*.csv + data/clean/*.csv (من غير بيانات شخصية)"},
    "kpi": kpi,
    "monthly": monthly_out,
    "weekly": weekly_out,
    "families": rows(fam, ["family", "label", "lines", "qty", "value", "share", "purchased_cost", "sold_to_purchased_ratio"]),
    "payments": [{"method": p.method, "count": int(p.count), "amount": r2(p.sum)} for p in pay_mix.itertuples()],
    "match": rows(match),
    "aging": aging_out,
    "debtors": rows(by_party.head(15), ["party_id", "channel", "invoices_open", "outstanding_total", "oldest_age_days",
                                         "overdue_outstanding_scenario", "share_of_total_outstanding"]),
    "concentration": rows(conc),
    "rfm_segments": rows(rfm_seg),
    "top_parties": rows(party_sum.head(12), ["accountPartyId", "channel", "invoices", "value", "active_days"]),
    "suppliers": rows(suppliers.head(12)),
    "supplier_balance": r2(bal.loc[bal.partyType == "supplier", "net"].sum()),
    "stock_top": rows(stock.head(12), ["name", "qty", "costPrice", "stock_value"]),
    "move_types": rows(moves.groupby("type").size().reset_index(name="n")),
    "review_top": rows(review.head(15), ["sample_name", "family", "method", "times_sold", "value_total", "suggested_product_name"]),
    "review_count": int(len(review)),
    "expenses": [{"category": e.expense_category, "count": int(e.count), "amount": r2(e.sum)} for e in exp_cat.itertuples()],
    "dq_clean": rows(dq_clean), "dq_wh": rows(dq_wh), "cleaning_log": rows(clog),
    "problems": problems,
    "alerts": alerts,
    "solutions": solutions,
    "fam_label": fam_label,
    "tables": tables,
    "work": work,
}
# Contacts: customer name + phone from the raw backup (read-only), so the team can act on each row.
# phone_ok = looks like an Egyptian mobile (01[0125] + 8 digits). Bad numbers stay visible, flagged.
# data.json is gitignored because it holds party-level data.
# PUBLIC=1 builds the shareable demo (demo/): no names or phones, parties shown by id only.
PUBLIC = os.getenv("PUBLIC") == "1"
RAW = None if PUBLIC else next((ROOT / "data" / "raw").glob("*.json"))
stores = json.loads(RAW.read_text(encoding="utf-8"))["stores"] if RAW else {"suppliers": [], "customers": [], "invoices": []}
MOBILE = re.compile(r"^(?:0020|20|0)?(1[0125]\d{8})$")


def phone_info(raw):
    digits = re.sub(r"\D", "", str(raw or ""))
    m = MOBILE.match(digits)
    return ("0" + m.group(1), True) if m else (digits, False)


party = {p["id"]: p for p in stores["suppliers"] + stores["customers"]}
raw_inv = {i["id"]: i for i in stores["invoices"]}
for r in work["collection"]:
    i = raw_inv.get(r["invoice_id"], {})
    p = party.get(r["party_id"], {})
    r["name"] = i.get("customerName") or p.get("name") or ("" if not PUBLIC else r["party_id"])
    r["phone"], r["phone_ok"] = phone_info(i.get("customerPhone") or p.get("phone"))
for key in ("credit", "cross", "customers"):
    for r in work[key]:
        p = party.get(r["party_id"], {})
        r["name"] = p.get("name") or ("" if not PUBLIC else r["party_id"])
        r["phone"], r["phone_ok"] = phone_info(p.get("phone"))

DEST.parent.mkdir(parents=True, exist_ok=True)
DEST.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"wrote {DEST.relative_to(ROOT)} ({DEST.stat().st_size // 1024} KB): {len(problems)} problems, "
      f"{len(solutions)} solutions, {len(tables)} tables, sales {kpi['sales_total']:,}")
