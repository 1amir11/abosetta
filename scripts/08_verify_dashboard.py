"""08_verify_dashboard.py: second, independent check of the dashboard numbers.

07 builds dashboard/src/data.json mostly from the SQLite warehouse (SQL views).
This script recomputes the headline numbers straight from data/clean CSVs with pandas
(no warehouse, no SQL) and compares them with data.json. Exit code 1 if anything differs.

Run: python scripts/08_verify_dashboard.py
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
D = json.loads((ROOT / "dashboard" / "src" / "data.json").read_text(encoding="utf-8"))
K = D["kpi"]


def rd(name):
    return pd.read_csv(CLEAN / f"{name}.csv", encoding="utf-8-sig", low_memory=False)


def truthy(s):
    return s.astype(str).str.strip().str.lower().isin(["true", "1", "1.0"])


inv = rd("invoices")
sale = inv[truthy(inv["is_sale"])]
items = rd("invoice_items")
pur = rd("purchases")
exp = rd("expenses")
prod = rd("products")
mov = rd("inventory_movements")

checks = []


def chk(name, ours, theirs, tol=0.01):
    ok = abs(float(ours) - float(theirs)) <= tol
    checks.append((name, ours, theirs, ok))


# Sales
chk("sales_total", sale["total"].sum(), K["sales_total"])
for ch, key in [("retail", "sales_retail"), ("wholesale_credit", "sales_wholesale")]:
    chk(key, sale.loc[sale["channel"] == ch, "total"].sum(), K[key])
chk("invoices_sale", len(sale), K["invoices_sale"], 0)

# Receivables (positive outstanding only; overpaid invoices are excluded from receivables)
out = sale[sale["outstanding"] > 0.005]
for ch, key in [("retail", "outstanding_retail"), ("wholesale_credit", "outstanding_wholesale")]:
    chk(key, out.loc[out["channel"] == ch, "outstanding"].sum(), K[key])
chk("open_invoices", len(out), K["open_invoices"], 0)
by_party = out.groupby("accountPartyId")["outstanding"].sum().sort_values(ascending=False)
chk("top3_share_outstanding", by_party.head(3).sum() / by_party.sum(), K["top3_share_outstanding"], 0.005)

# Concentration by channel
for ch, key in [("retail", "retail_top1_share"), ("wholesale_credit", "wholesale_top1_share")]:
    s = sale[sale["channel"] == ch].groupby("accountPartyId")["total"].sum().sort_values(ascending=False)
    chk(key, s.iloc[0] / s.sum(), K[key], 0.005)
s = sale[sale["channel"] == "wholesale_credit"].groupby("accountPartyId")["total"].sum().sort_values(ascending=False)
chk("wholesale_top3_share", s.head(3).sum() / s.sum(), K["wholesale_top3_share"], 0.005)

# Lines and names: ALL line items in the system (same definition as docs/03_PROBLEMS P1, 2,010),
# incl. 43 lines on cancelled / non-sale invoices. Sale-only lines are printed for reference.
chk("lines (all invoices)", len(items), K["lines"], 0)
chk("distinct_names (all invoices)", items["sold_name_key"].nunique(), K["distinct_names"], 0)
print(f"info: sale-invoice lines = {items['invoiceId'].isin(sale['id']).sum()}")

# Purchases, expenses, catalog, stock
chk("purchases_total", pur["total"].sum(), K["purchases_total"])
chk("purchases_n", len(pur), K["purchases_n"], 0)
chk("suppliers_active", pur["supplierId"].nunique(), K["suppliers_active"], 0)
chk("expenses_total", exp["amount"].sum(), K["expenses_total"])
chk("expenses_n", len(exp), K["expenses_n"], 0)
chk("products", len(prod), K["products"], 0)
chk("products_without_sale_price", (~truthy(prod["has_sale_price"])).sum(), K["products_without_sale_price"], 0)
chk("stock_moves", len(mov), K["stock_moves"], 0)
chk("stock_sale_moves", truthy(mov["is_sale_movement"]).sum(), K["stock_sale_moves"], 0)

# Monthly sales sum back to the total (internal consistency of the chart data)
chk("monthly_sum == sales_total", sum(m["retail"] + m["wholesale"] for m in D["monthly"]), K["sales_total"])
chk("expense_chart_sum == expenses_total", sum(e["amount"] for e in D["expenses"]), K["expenses_total"])
chk("tables_rows_invoices", len(D["tables"]["الفواتير"]), len(sale), 0)

w = max(len(c[0]) for c in checks)
for name, a, b, ok in checks:
    print(f"{'PASS' if ok else 'FAIL'}  {name:<{w}}  pandas={a:,.4f}  data.json={b:,.4f}")
fails = [c for c in checks if not c[3]]
print(f"\n{len(checks) - len(fails)}/{len(checks)} checks passed")
sys.exit(1 if fails else 0)
