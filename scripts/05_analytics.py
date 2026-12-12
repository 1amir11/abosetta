"""Deterministic decision tables over the cleaned AboSetta data.

Three analyses: receivables aging, customer RFM + concentration, and an
estimated stock coverage. Every figure is tagged (computed / scenario /
estimated / hypothesis) so a reader knows what is measured and what is assumed.
Only stdlib + pandas + numpy are used; no network, no raw data.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
from pandas import DataFrame

# --- norm_key copied verbatim from scripts/02_build_warehouse.py ---
WORD_CHARS = re.compile(r"[^\w]", re.UNICODE)
SPACES = re.compile(r"\s+")
DIACRITICS = dict.fromkeys(
    list(range(0x064B, 0x0660)) + [0x0640]
)


def norm_key(text):
    if text is None:
        return None
    s = str(text).translate(DIACRITICS)
    s = s.replace("إ", "ا").replace("أ", "ا").replace("آ", "ا")
    s = s.replace("ى", "ي").replace("ة", "ه")
    s = s.lower()
    s = WORD_CHARS.sub(" ", s)
    s = SPACES.sub(" ", s)
    return s.strip()


# ---------------------------------------------------------------------------
# I/O helpers
# ---------------------------------------------------------------------------
def read_csv(path: str, numeric: Tuple[str, ...] = (),
             integer: Tuple[str, ...] = ()) -> DataFrame:
    """Read utf-8-sig CSV as strings, then cast the requested columns."""
    df = pd.read_csv(path, encoding="utf-8-sig", dtype=str,
                     keep_default_na=False)
    for col in numeric:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    for col in integer:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
    return df


def write_csv(df: DataFrame, path: str) -> None:
    """Round float columns to 2 decimals and write a deterministic utf-8-sig CSV."""
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_float_dtype(out[col]):
            out[col] = out[col].round(2)
    out.to_csv(path, index=False, encoding="utf-8-sig")


def add_kv(rows: List[dict], key: str, value: object) -> None:
    """Append one key/value pair to a summary row list."""
    rows.append({"key": key, "value": value})


def load_families(path: str) -> Dict[str, str]:
    """Map family id -> name from families.csv, tolerating a renamed header."""
    header = list(pd.read_csv(path, encoding="utf-8-sig", nrows=0).columns)
    if header and header[0] == "family_id":
        id_col, name_col = "family_id", "family_name"
    else:
        id_col, name_col = header[0], header[1]
    fam = pd.read_csv(path, encoding="utf-8-sig", dtype=str,
                      keep_default_na=False)
    return dict(zip(fam[id_col], fam[name_col]))


def load_inputs(clean_dir: str, outputs_dir: str) -> Dict[str, object]:
    """Load every input the three analyses need, casting numerics and dates."""
    inv = read_csv(os.path.join(clean_dir, "invoices.csv"),
                   numeric=("total", "payments_total", "outstanding"),
                   integer=("is_cancelled", "is_sale", "is_overpaid"))
    inv["_date"] = pd.to_datetime(inv["invoiceDate"], errors="coerce")

    items = read_csv(os.path.join(clean_dir, "invoice_items.csv"),
                     numeric=("qty", "lineTotal"))
    pur = read_csv(os.path.join(clean_dir, "purchases.csv"),
                   numeric=("total",))
    pur_items = read_csv(os.path.join(clean_dir, "purchase_items.csv"),
                         numeric=("qty", "unitCost", "lineTotal"))
    ledger = read_csv(os.path.join(clean_dir, "ledger.csv"),
                      numeric=("amount",))

    resolution = read_csv(os.path.join(outputs_dir, "line_resolution.csv"))
    resolution = resolution.drop_duplicates(subset=["invoiceId", "lineNo"])
    prod_fam = read_csv(os.path.join(outputs_dir, "product_families.csv"))
    fam_names = load_families(os.path.join(outputs_dir, "families.csv"))

    products_path = os.path.join(clean_dir, "products.csv")
    products = read_csv(products_path) if os.path.exists(products_path) else None

    return {"inv": inv, "items": items, "pur": pur, "pur_items": pur_items,
            "ledger": ledger, "resolution": resolution, "prod_fam": prod_fam,
            "fam_names": fam_names, "products": products}


def resolve_as_of(inv: DataFrame, arg: str | None) -> pd.Timestamp:
    """Use the CLI date if valid, otherwise the latest invoice date."""
    if arg:
        parsed = pd.to_datetime(arg, errors="coerce")
        if not pd.isna(parsed):
            return parsed
    latest = inv["_date"].max()
    return latest if not pd.isna(latest) else pd.Timestamp("1970-01-01")


def aging_bucket(days: int) -> str:
    """Place an age in days into a receivables aging bucket."""
    if days <= 7:
        return "0-7"
    if days <= 14:
        return "8-14"
    if days <= 30:
        return "15-30"
    if days <= 60:
        return "31-60"
    return "60+"


# ---------------------------------------------------------------------------
# A) Receivables
# ---------------------------------------------------------------------------
def build_receivables(inv: DataFrame, ledger: DataFrame,
                      as_of: pd.Timestamp, terms_days: int
                      ) -> Tuple[DataFrame, DataFrame, DataFrame]:
    """Build the aging, by-party and summary decision tables."""
    mask = ((inv["is_sale"] == 1) & (inv["outstanding"] > 0.005) &
            (inv["is_overpaid"] == 0))
    a = inv.loc[mask, ["id", "number", "accountPartyId", "channel",
                       "invoiceDate", "total", "payments_total",
                       "outstanding", "_date"]].copy()
    a = a.rename(columns={"id": "invoice_id", "accountPartyId": "party_id",
                          "payments_total": "paid"})
    a["age_days"] = (as_of - a["_date"]).dt.days.fillna(0).astype(int)
    a["bucket"] = a["age_days"].map(aging_bucket)
    a["overdue_days_scenario"] = np.maximum(0, a["age_days"] - terms_days).astype(int)
    a["_overdue_out"] = np.where(a["overdue_days_scenario"] > 0,
                                 a["outstanding"], 0.0)
    a["tag"] = "computed"
    a["overdue_tag"] = "scenario"

    aging_cols = ["invoice_id", "number", "party_id", "channel", "invoice_date",
                  "total", "paid", "outstanding", "age_days", "bucket",
                  "overdue_days_scenario", "tag", "overdue_tag"]
    aging = a.rename(columns={"invoiceDate": "invoice_date"})[aging_cols]
    aging = aging.sort_values(["invoice_id", "number"]).reset_index(drop=True)

    keys = ["party_id", "channel"]
    by_party = a.groupby(keys, observed=True).agg(
        invoices_open=("invoice_id", "count"),
        outstanding_total=("outstanding", "sum"),
        oldest_age_days=("age_days", "max"),
        overdue_outstanding_scenario=("_overdue_out", "sum"),
    ).reset_index()
    total_out = float(a["outstanding"].sum())
    by_party["share_of_total_outstanding"] = (
        by_party["outstanding_total"] / total_out if total_out else 0.0)
    ledger_sum = ledger.groupby("partyId")["amount"].sum()
    by_party["ledger_balance"] = by_party["party_id"].map(ledger_sum).fillna(0.0)
    by_party["note"] = "ledger_not_reconciled_to_invoices"
    by_party["rank"] = by_party["outstanding_total"].rank(
        ascending=False, method="first").astype(int)
    by_party = by_party.sort_values(
        ["outstanding_total", "party_id", "channel"],
        ascending=[False, True, True]).reset_index(drop=True)

    rows: List[dict] = []
    add_kv(rows, "as_of", as_of.strftime("%Y-%m-%d"))
    add_kv(rows, "terms_days_scenario", int(terms_days))
    add_kv(rows, "total_outstanding_retail",
           float(a.loc[a["channel"] == "retail", "outstanding"].sum()))
    add_kv(rows, "total_outstanding_wholesale",
           float(a.loc[a["channel"].str.startswith("wholesale"), "outstanding"].sum()))
    add_kv(rows, "open_invoices", int(len(a)))
    top3 = float(by_party.nlargest(3, "outstanding_total")["outstanding_total"].sum())
    add_kv(rows, "top3_party_share_of_outstanding",
           top3 / total_out if total_out else 0.0)
    add_kv(rows, "share_overdue_scenario",
           float(a["_overdue_out"].sum()) / total_out if total_out else 0.0)
    add_kv(rows, "overpaid_invoices",
           int(((inv["is_sale"] == 1) & (inv["is_overpaid"] == 1)).sum()))
    supplier_open = inv.loc[(inv["is_cancelled"] == 0) &
                            (inv["channel"] == "supplier_party"), "outstanding"].sum()
    add_kv(rows, "supplier_party_open_outstanding", float(supplier_open))
    summary = DataFrame(rows)
    summary["value"] = [round(v, 2) if isinstance(v, (float, np.floating)) else v
                        for v in summary["value"]]
    return aging, by_party, summary


# ---------------------------------------------------------------------------
# B) RFM + concentration
# ---------------------------------------------------------------------------
def tercile(best_rank: pd.Series, n: int) -> pd.Series:
    """Map best-is-1 ranks to scores 3 (top third), 2, 1 by tercile."""
    low, high = n / 3.0, 2.0 * n / 3.0
    score = pd.Series(1, index=best_rank.index, dtype=int)
    score[best_rank <= low] = 3
    score[(best_rank > low) & (best_rank <= high)] = 2
    return score


def build_rfm(inv: DataFrame, as_of: pd.Timestamp) -> DataFrame:
    """Compute per (channel, party) RFM with channel-local tercile scores."""
    sales = inv[inv["is_sale"] == 1].copy()
    keys = ["channel", "party_id"]
    base = sales.rename(columns={"accountPartyId": "party_id"})
    rfm = base.groupby(keys, observed=True).agg(
        frequency=("id", "count"),
        monetary=("total", "sum"),
        first_date=("invoiceDate", "min"),
        last_date=("invoiceDate", "max"),
    ).reset_index()
    last_dt = pd.to_datetime(rfm["last_date"], errors="coerce")
    rfm["recency_days"] = (as_of - last_dt).dt.days.fillna(0).astype(int)
    rfm["avg_invoice"] = rfm["monetary"] / rfm["frequency"]
    rfm["R"] = 2
    rfm["F"] = 2
    rfm["M"] = 2
    for _, sub in rfm.groupby("channel", observed=True):
        n = len(sub)
        if n < 6:  # too few parties for meaningful terciles
            continue
        idx = sub.index
        rfm.loc[idx, "R"] = tercile(
            rfm.loc[idx, "recency_days"].rank(method="first", ascending=True), n)
        rfm.loc[idx, "F"] = tercile(
            rfm.loc[idx, "frequency"].rank(method="first", ascending=False), n)
        rfm.loc[idx, "M"] = tercile(
            rfm.loc[idx, "monetary"].rank(method="first", ascending=False), n)
    rfm["rfm_sum"] = rfm[["R", "F", "M"]].sum(axis=1).astype(int)
    rfm["segment"] = np.where(rfm["rfm_sum"] >= 8, "Top",
                              np.where(rfm["rfm_sum"] >= 5, "Core", "Low/At risk"))
    rfm["tag"] = "computed"
    rfm["segment_tag"] = "hypothesis"
    cols = ["channel", "party_id", "recency_days", "frequency", "monetary",
            "avg_invoice", "first_date", "last_date", "R", "F", "M",
            "rfm_sum", "segment", "tag", "segment_tag"]
    return rfm[cols].sort_values(
        ["channel", "rfm_sum", "party_id"],
        ascending=[True, False, True]).reset_index(drop=True)


def build_concentration(rfm: DataFrame) -> DataFrame:
    """Summarise revenue concentration and flag high-risk channels."""
    rows: List[dict] = []
    for channel, sub in rfm.groupby("channel", observed=True):
        revenue = float(sub["monetary"].sum())
        shares = (sub["monetary"] / revenue).sort_values(ascending=False) if revenue else sub["monetary"] * 0
        top1 = float(shares.iloc[0]) if len(shares) else 0.0
        top3 = float(shares.iloc[:3].sum())
        top5 = float(shares.iloc[:5].sum())
        hhi = float((shares ** 2).sum())
        rows.append({"channel": channel, "parties": int(len(sub)),
                     "revenue": revenue, "top1_share": top1,
                     "top3_share": top3, "top5_share": top5, "hhi": hhi,
                     "alert": "HIGH" if (top1 > 0.25 or top3 > 0.60) else "OK",
                     "tag": "computed"})
    return DataFrame(rows).sort_values("channel").reset_index(drop=True)


# ---------------------------------------------------------------------------
# C) Estimated stock coverage
# ---------------------------------------------------------------------------
def name_family_lookup(prod_fam: DataFrame) -> Dict[str, str]:
    """Build name_key -> family lookup, first occurrence wins."""
    lookup: Dict[str, str] = {}
    for key, family in zip(prod_fam["name_key"], prod_fam["family"]):
        nk = norm_key(key)
        if nk is not None and nk not in lookup:
            lookup[nk] = family
    return lookup


def build_stock_tables(data: Dict[str, object], inv: DataFrame
                       ) -> Tuple[DataFrame, DataFrame, DataFrame]:
    """Build family-level coverage and product-level quantity estimates."""
    lookup = name_family_lookup(data["prod_fam"])
    fam_names: Dict[str, str] = data["fam_names"]

    pur = data["pur"]
    pur_items = data["pur_items"]
    valid_ids = set(pur.loc[pur["status"].str.lower() != "cancelled", "id"])
    pi = pur_items[pur_items["purchaseId"].isin(valid_ids)].copy()
    pi = pi[pi["productId"] != ""]
    pi["family"] = pi["name"].map(lambda x: lookup.get(norm_key(x), "F99"))
    purchased_cost = pi.groupby("family")["lineTotal"].sum()
    purchased_qty = pi.groupby("productId")["qty"].sum()

    sale_ids = set(inv.loc[inv["is_sale"] == 1, "id"])
    sold = data["items"][data["items"]["invoiceId"].isin(sale_ids)].copy()
    res = data["resolution"][["invoiceId", "lineNo", "product_id", "family", "method"]]
    sold = sold.merge(res, on=["invoiceId", "lineNo"], how="left")
    sold["family"] = sold["family"].fillna("F99")
    sold["_unresolved_value"] = np.where(sold["method"] == "unresolved",
                                         sold["lineTotal"], 0.0)
    sold_revenue = sold.groupby("family")["lineTotal"].sum()
    unresolved_value = sold.groupby("family")["_unresolved_value"].sum()
    lines_sold = sold.groupby("family").size()

    universe = (set(fam_names) | set(purchased_cost.index) | set(sold_revenue.index) |
                set(data["resolution"]["family"].dropna()) | {"F99"})
    rows: List[dict] = []
    for family in sorted(universe):
        pc = float(purchased_cost.get(family, 0.0))
        sr = float(sold_revenue.get(family, 0.0))
        ratio = sr / pc if pc != 0 else np.nan
        unres_share = float(unresolved_value.get(family, 0.0)) / sr if sr else 0.0
        rows.append({"family": family, "family_name": fam_names.get(family, ""),
                     "purchased_cost": pc, "sold_revenue": sr,
                     "sold_to_purchased_ratio": ratio,
                     "lines_sold": int(lines_sold.get(family, 0)),
                     "share_of_sold_revenue_unresolved_family": unres_share,
                     "note": "value-based, sold at sale price vs bought at cost: not a quantity stock",
                     "tag": "estimated"})
    family_cov = DataFrame(rows).sort_values("family").reset_index(drop=True)

    matched = sold[sold["product_id"].notna() & (sold["product_id"] != "")]
    sold_qty = matched.groupby("product_id")["qty"].sum()
    pids = set(matched["product_id"]) | set(purchased_qty.index)
    pnames = (dict(zip(data["products"]["id"], data["products"]["name"]))
              if data["products"] is not None else {})
    prows: List[dict] = []
    for pid in sorted(pids):
        pq = float(purchased_qty.get(pid, 0.0))
        sq = float(sold_qty.get(pid, 0.0))
        prows.append({"product_id": pid, "product_name": pnames.get(pid, ""),
                      "purchased_qty": pq, "sold_qty_matched": sq,
                      "estimated_balance": pq - sq,
                      "coverage_note": "sold_qty counts only name-matched lines; real stock unknown",
                      "tag": "estimated"})
    product_cov = DataFrame(prows).sort_values("product_id").reset_index(drop=True)
    return family_cov, product_cov, sold


# ---------------------------------------------------------------------------
# Self-checks + entry point
# ---------------------------------------------------------------------------
def self_check(name: str, actual: float, expected: float, tol: float = 0.01) -> bool:
    """Print and return whether two aggregate totals agree within tolerance."""
    ok = abs(float(actual) - float(expected)) <= tol
    print("%s %s (actual=%.2f expected=%.2f)" %
          ("PASS" if ok else "FAIL", name, float(actual), float(expected)))
    return ok


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(description="AboSetta decision tables")
    parser.add_argument("clean_dir")
    parser.add_argument("outputs_dir")
    parser.add_argument("--as-of", dest="as_of")
    parser.add_argument("--terms-days", dest="terms_days", type=int, default=30)
    args = parser.parse_args(argv[1:])

    os.makedirs(args.outputs_dir, exist_ok=True)
    data = load_inputs(args.clean_dir, args.outputs_dir)
    inv = data["inv"]
    as_of = resolve_as_of(inv, args.as_of)

    aging, by_party, summary = build_receivables(
        inv, data["ledger"], as_of, args.terms_days)
    rfm = build_rfm(inv, as_of)
    concentration = build_concentration(rfm)
    family_cov, product_cov, sold = build_stock_tables(data, inv)

    write_csv(aging, os.path.join(args.outputs_dir, "receivables_aging.csv"))
    write_csv(by_party, os.path.join(args.outputs_dir, "receivables_by_party.csv"))
    write_csv(summary, os.path.join(args.outputs_dir, "receivables_summary.csv"))
    write_csv(rfm, os.path.join(args.outputs_dir, "customer_rfm.csv"))
    write_csv(concentration, os.path.join(args.outputs_dir, "concentration.csv"))
    write_csv(family_cov, os.path.join(args.outputs_dir, "stock_coverage_family.csv"))
    write_csv(product_cov, os.path.join(args.outputs_dir, "stock_estimate_product.csv"))

    ar_filter = ((inv["is_sale"] == 1) & (inv["outstanding"] > 0.005) &
                 (inv["is_overpaid"] == 0))
    ar_total = float(inv.loc[ar_filter, "outstanding"].sum())
    checks = [
        self_check("receivables_aging_ties", aging["outstanding"].sum(), ar_total),
        self_check("receivables_by_party_ties", by_party["outstanding_total"].sum(), ar_total),
        self_check("rfm_monetary_ties", rfm["monetary"].sum(),
                   float(inv.loc[inv["is_sale"] == 1, "total"].sum())),
        self_check("stock_family_sold_ties", family_cov["sold_revenue"].sum(),
                   float(sold["lineTotal"].sum())),
    ]
    print("as_of=%s terms_days_scenario=%d open_invoices=%d rfm_parties=%d families=%d products=%d" %
          (as_of.strftime("%Y-%m-%d"), args.terms_days, len(aging), len(rfm),
           len(family_cov), len(product_cov)))
    return 0 if all(checks) else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
