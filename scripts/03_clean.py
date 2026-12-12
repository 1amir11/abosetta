"""Deterministic cleaning layer between the PII-free extract and the warehouse.

Reads the 17 CSVs in ``work_dir`` (text first, then explicit casts), applies
rules C01-C07, runs key/orphan/numeric checks C08-C10 and writes one cleaned
CSV per table plus ``cleaning_log.csv`` and ``dq_report.csv`` in ``outputs_dir``.

Usage:
    python -X utf8 scripts/03_clean.py <work_dir> <clean_dir> <outputs_dir>

``work_dir`` is only ever read. Outputs are overwritten, never appended, so a
second run on the same input is byte-identical. Exit 0 on success, 2 when a
hard check fails; on failure the log and dq report are still written but the
cleaned tables are not, so a stale clean_dir cannot be mistaken for fresh.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Callable, Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd

BOOLEAN_COLUMNS = frozenset(
    {"isDraft", "stockApplied", "needsSetup", "trackStock", "lowStock", "active", "manual", "archived"}
)

TABLES: Tuple[str, ...] = (
    "approvals", "branches", "customers", "expenses", "inventory_balances",
    "inventory_movements", "invoice_items", "invoice_payments", "invoices",
    "ledger", "parties", "products", "purchase_items", "purchase_payments",
    "purchases", "returns", "sales_reps",
)

# Measures that must reach the warehouse as numbers, not text.
FLOAT_COLUMNS: Dict[str, Tuple[str, ...]] = {
    "invoices": ("subtotal", "discount", "total", "shippingCost", "payments_total"),
    "invoice_items": ("qty", "unitPrice", "originalPrice", "lineTotal", "costPrice"),
    "products": ("costPrice", "salePrice"),
    "purchases": ("total", "payments_total"),
    "purchase_items": ("qty", "unitCost", "unitPrice", "lineTotal"),
    "expenses": ("amount",),
    "ledger": ("amount",),
    "inventory_balances": ("qty",),
    "inventory_movements": ("delta", "afterQty"),
    "invoice_payments": ("amount",),
    "purchase_payments": ("amount",),
    "returns": ("returnedValue", "replacementValue", "returnedCost", "replacementCost",
                "difference", "cashAmount", "amount", "profitEffect"),
    "sales_reps": ("target",),
}

# Counts and line numbers: int64 when complete, nullable Int64 otherwise.
INT_COLUMNS: Dict[str, Tuple[str, ...]] = {
    "invoices": ("n_items", "n_payments", "version"),
    "invoice_items": ("lineNo",),
    "purchase_items": ("lineNo",),
    "purchases": ("n_items",),
}

# Minimum columns each rule needs; a missing one is schema drift -> FAIL.
REQUIRED_COLUMNS: Dict[str, Tuple[str, ...]] = {
    "invoices": ("id", "accountPartyType", "accountPartyId", "status", "total",
                 "payments_total", "branchId", "invoiceDate"),
    "invoice_items": ("invoiceId", "lineNo", "productId", "name"),
    "products": ("id", "salePrice"),
    "purchases": ("id",),
    "purchase_items": ("purchaseId",),
    "expenses": ("reason", "createdAt"),
    "ledger": ("partyType", "dueDate"),
    "parties": ("id",),
    "customers": ("id",),
    "inventory_movements": ("type",),
}

UNIQUE_KEYS: Dict[str, Tuple[str, ...]] = {
    "invoices": ("id",), "products": ("id",), "parties": ("id",), "ledger": ("id",),
    "expenses": ("id",), "purchases": ("id",), "invoice_items": ("invoiceId", "lineNo"),
}

LOG_COLUMNS = ("rule_id", "table", "rows_affected", "description")
DQ_COLUMNS = ("check_id", "table", "status", "detail")

UNCATEGORIZED = "غير مصنف"
EXPENSE_LOCAL = "مصروف محل (غير مصنف)"
EXPENSE_CATEGORY_RE = re.compile(r"^مصاريف\s+(.+?)\s*-\s*بتاريخ")
EXPENSE_DATE_RE = re.compile(r"(\d{1,2}/\d{1,2}(?:/\d{2,4})?)")

# --- norm_key: copied verbatim from scripts/02_build_warehouse.py ----------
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


# --- loading ---------------------------------------------------------------

def load_tables(
    work_dir: str, checks: List[Tuple[str, str, str, str]]
) -> Dict[str, pd.DataFrame]:
    """Read every known table as text, recording missing files or columns."""
    tables: Dict[str, pd.DataFrame] = {}
    for name in TABLES:
        path = os.path.join(work_dir, name + ".csv")
        if not os.path.isfile(path):
            checks.append(("C00_input_table", name, "FAIL", "missing_file"))
            continue
        frame = pd.read_csv(path, dtype=str, encoding="utf-8-sig", na_filter=False)
        missing = [c for c in REQUIRED_COLUMNS.get(name, ()) if c not in frame.columns]
        if missing:
            checks.append(("C00_input_columns", name, "FAIL", "missing_columns=" + "|".join(missing)))
            continue
        tables[name] = frame
    return tables

def cast_numbers(frame: pd.DataFrame, table: str) -> None:
    """Cast measure columns to float64 and count columns to int, in place."""
    for column in FLOAT_COLUMNS.get(table, ()):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce").astype("float64")
    for column in INT_COLUMNS.get(table, ()):
        if column in frame.columns:
            values = pd.to_numeric(frame[column], errors="coerce")
            frame[column] = values.astype("Int64") if values.isna().any() else values.astype("int64")


# --- rules C01-C07 ---------------------------------------------------------

def normalize_booleans(frame: pd.DataFrame) -> Tuple[int, int]:
    """C01: map boolean text to int64 0/1; return (cells converted, unknown)."""
    converted = 0
    unknown = 0
    for column in frame.columns:
        if column not in BOOLEAN_COLUMNS:
            continue
        raw = frame[column].astype(str).str.strip().str.lower()
        # Empty cells are a blank boolean in the source export (e.g. purchases.
        # archived) and become 0; any other unrecognised text is a hard failure.
        mapped = np.where(raw.isin(("true", "1")), 1, np.where(raw.isin(("false", "0", "")), 0, -1))
        unknown += int((mapped < 0).sum())
        frame[column] = pd.Series(np.where(mapped < 0, 0, mapped), index=frame.index, dtype="int64")
        converted += len(frame)
    return converted, unknown

def rule_invoices(frame: pd.DataFrame) -> Tuple[int, str]:
    """C02: cancellation, channel, sale, balance and branch-coverage flags."""
    party = frame["accountPartyType"].str.strip().str.lower()
    frame["is_cancelled"] = (frame["status"].str.strip().str.lower() == "cancelled").astype("int64")
    frame["channel"] = np.select(
        [party.eq("customer"), party.eq("importer"), party.eq("supplier")],
        ["retail", "wholesale_credit", "supplier_party"], default="other",
    )
    frame["is_sale"] = (
        frame["channel"].isin(("retail", "wholesale_credit")) & (frame["is_cancelled"] == 0)
    ).astype("int64")
    frame["outstanding"] = (frame["total"] - frame["payments_total"]).round(2)
    frame["is_overpaid"] = (frame["payments_total"] > frame["total"] + 0.005).astype("int64")
    frame["branch_missing"] = (frame["branchId"].str.strip() == "").astype("int64")
    frame["invoice_month"] = frame["invoiceDate"].str[:7]
    flags = frame[["is_cancelled", "is_sale", "is_overpaid", "branch_missing"]]
    affected = int((flags.sum(axis=1) > 0).sum())
    return affected, (
        "flags: is_cancelled=%d is_sale=%d is_overpaid=%d branch_missing=%d; "
        "added channel/outstanding/invoice_month"
        % (int(frame["is_cancelled"].sum()), int(frame["is_sale"].sum()),
           int(frame["is_overpaid"].sum()), int(frame["branch_missing"].sum()))
    )

def rule_items(frame: pd.DataFrame) -> Tuple[int, str]:
    """C03: product link status plus the shared sold-name normalization key."""
    frame["match_status"] = np.where(frame["productId"].str.strip() == "", "unlinked", "linked")
    frame["sold_name_key"] = frame["name"].map(norm_key)
    linked = int((frame["match_status"] == "linked").sum())
    return linked, "match_status linked=%d unlinked=%d; added sold_name_key" % (linked, len(frame) - linked)

def classify_expense(reason: str) -> Tuple[str, str]:
    """C04: split an expense reason into (category, dd/mm[/yyyy] text)."""
    text = (reason or "").strip()
    match = EXPENSE_CATEGORY_RE.match(text)
    if match:
        category = match.group(1).strip()
    elif text.startswith("مصروف"):
        category = EXPENSE_LOCAL
    else:
        category = UNCATEGORIZED
    date_match = EXPENSE_DATE_RE.search(text)
    return category, (date_match.group(1) if date_match else "")

def rule_expenses(frame: pd.DataFrame) -> Tuple[int, str]:
    """C04: add expense_category, expense_date_text and expense_month."""
    parsed = [classify_expense(value) for value in frame["reason"]]
    frame["expense_category"] = [item[0] for item in parsed]
    frame["expense_date_text"] = [item[1] for item in parsed]
    frame["expense_month"] = frame["createdAt"].str[:7]
    affected = int((frame["expense_category"] != UNCATEGORIZED).sum())
    return affected, (
        "category_from_reason=%d date_text=%d uncategorized=%d"
        % (affected, int((frame["expense_date_text"] != "").sum()), len(frame) - affected)
    )

def rule_ledger(frame: pd.DataFrame) -> Tuple[int, str]:
    """C05: add has_due_date and the informational sign_class."""
    party = frame["partyType"].str.strip().str.lower()
    frame["has_due_date"] = (frame["dueDate"].str.strip() != "").astype("int64")
    frame["sign_class"] = np.select(
        [party.eq("importer"), party.eq("supplier")],
        ["receivable_like", "payable_like"], default="other",
    )
    affected = int(frame["has_due_date"].sum())
    return affected, (
        "has_due_date=%d receivable_like=%d payable_like=%d; sign_class is "
        "informational only (hypothesis)"
        % (affected, int((frame["sign_class"] == "receivable_like").sum()),
           int((frame["sign_class"] == "payable_like").sum()))
    )

def rule_products(frame: pd.DataFrame) -> Tuple[int, str]:
    """C06: flag products carrying a usable sale price."""
    frame["has_sale_price"] = (frame["salePrice"] > 0).astype("int64")
    affected = int(frame["has_sale_price"].sum())
    return affected, "has_sale_price=%d of %d products" % (affected, len(frame))

def rule_movements(frame: pd.DataFrame) -> Tuple[int, str]:
    """C07: flag inventory movements whose type mentions a sale."""
    frame["is_sale_movement"] = (
        frame["type"].str.lower().str.contains("sale", regex=False)
    ).astype("int64")
    affected = int(frame["is_sale_movement"].sum())
    return affected, "is_sale_movement=%d of %d movements" % (affected, len(frame))


# --- checks C08-C10 -------------------------------------------------------

def check_unique_keys(
    tables: Dict[str, pd.DataFrame], checks: List[Tuple[str, str, str, str]]
) -> None:
    """C08: hard-fail when a declared key is not unique."""
    for name, keys in UNIQUE_KEYS.items():
        frame = tables.get(name)
        if frame is None:
            checks.append(("C08_unique_key", name, "FAIL", "table not loaded"))
            continue
        duplicated = int(frame.duplicated(subset=list(keys)).sum())
        checks.append((
            "C08_unique_key", name, "PASS" if duplicated == 0 else "FAIL",
            "duplicate_keys=%d rows=%d key=%s" % (duplicated, len(frame), "+".join(keys)),
        ))

def check_orphans(
    tables: Dict[str, pd.DataFrame], checks: List[Tuple[str, str, str, str]]
) -> None:
    """C09: item orphans hard-fail; an unresolvable invoice party only warns."""
    invoices = tables.get("invoices")
    for label, child, parent, key in (
        ("C09_orphan_invoice_items", "invoice_items", "invoices", "invoiceId"),
        ("C09_orphan_purchase_items", "purchase_items", "purchases", "purchaseId"),
    ):
        child_frame, parent_frame = tables.get(child), tables.get(parent)
        if child_frame is None or parent_frame is None:
            checks.append((label, child, "FAIL", "table not loaded"))
            continue
        orphans = int((~child_frame[key].isin(parent_frame["id"])).sum())
        checks.append((label, child, "PASS" if orphans == 0 else "FAIL",
                       "orphan_rows=%d" % orphans))

    if invoices is not None and "customers" in tables and "parties" in tables:
        known = set(tables["customers"]["id"]) | set(tables["parties"]["id"])
        unknown = int((~invoices["accountPartyId"].isin(known)).sum())
        checks.append(("C09_orphan_invoice_party", "invoices",
                       "WARN" if unknown else "PASS",
                       "invoices_with_unknown_party=%d" % unknown))

def check_numeric_sanity(
    tables: Dict[str, pd.DataFrame], checks: List[Tuple[str, str, str, str]]
) -> None:
    """C10: negative totals and non-positive quantities are warnings only."""
    invoices, items = tables.get("invoices"), tables.get("invoice_items")
    if invoices is not None:
        bad = int((invoices["total"] < 0).sum())
        checks.append(("C10_negative_total", "invoices",
                       "WARN" if bad else "PASS", "violations=%d" % bad))
    if items is not None:
        bad = int((items["qty"] <= 0).sum())
        checks.append(("C10_nonpositive_qty", "invoice_items",
                       "WARN" if bad else "PASS", "violations=%d" % bad))


# --- driver ---------------------------------------------------------------

def add_log(log: List[Dict[str, object]], rule_id: str, table: str,
            affected: int, description: str) -> None:
    """Append one cleaning_log row."""
    log.append({"rule_id": rule_id, "table": table,
                "rows_affected": affected, "description": description})

def run_rule(tables: Dict[str, pd.DataFrame], log: List[Dict[str, object]],
             rule_id: str, table: str,
             rule: Callable[[pd.DataFrame], Tuple[int, str]]) -> None:
    """Apply one rule to its table, logging 0 rows when the table is absent."""
    frame = tables.get(table)
    if frame is None:
        add_log(log, rule_id, table, 0, "table not loaded")
        return
    affected, description = rule(frame)
    add_log(log, rule_id, table, affected, description)

def write_csv(frame: pd.DataFrame, path: str) -> None:
    """Write a frame as UTF-8-sig with LF endings for byte-stable output."""
    frame.to_csv(path, index=False, encoding="utf-8-sig", lineterminator="\n")

def summarize(tables: Dict[str, pd.DataFrame],
              checks: List[Tuple[str, str, str, str]], clean_dir: str) -> None:
    """Print a compact, row-free English summary."""
    counts = {status: sum(1 for c in checks if c[2] == status) for status in ("PASS", "WARN", "FAIL")}
    print("03_clean: tables=%d rows=%d clean_dir=%s"
          % (len(tables), sum(len(f) for f in tables.values()), clean_dir))
    invoices = tables.get("invoices")
    if invoices is not None:
        print("invoices: is_sale=%d sales_total=%.2f overpaid=%d branch_missing=%d"
              % (int(invoices["is_sale"].sum()),
                 float((invoices["is_sale"] * invoices["total"]).sum()),
                 int(invoices["is_overpaid"].sum()),
                 int(invoices["branch_missing"].sum())))
    print("checks: PASS=%d WARN=%d FAIL=%d"
          % (counts["PASS"], counts["WARN"], counts["FAIL"]))
    print("status: %s" % ("OK" if counts["FAIL"] == 0 else "HARD_CHECK_FAILED"))

def main(argv: Sequence[str]) -> int:
    """Run the cleaning layer; return 0 on success and 2 on hard failure."""
    if len(argv) != 4:
        print("usage: python scripts/03_clean.py <work_dir> <clean_dir> <outputs_dir>")
        return 2
    work_dir, clean_dir, outputs_dir = argv[1], argv[2], argv[3]
    checks: List[Tuple[str, str, str, str]] = []
    log: List[Dict[str, object]] = []
    tables = load_tables(work_dir, checks)

    for name in TABLES:
        frame = tables.get(name)
        if frame is not None:
            checks.append(("row_count", name, "PASS", "rows=%d" % len(frame)))

    for name in TABLES:
        frame = tables.get(name)
        if frame is None:
            add_log(log, "C01", name, 0, "table not loaded; no boolean column normalized")
            continue
        converted, unknown = normalize_booleans(frame)
        checks.append(("C01_boolean_values", name, "FAIL" if unknown else "PASS",
                       "unknown_cells=%d" % unknown))
        add_log(log, "C01", name, converted,
                "boolean text -> int64 0/1; empty cells treated as 0")

    for name, frame in tables.items():
        cast_numbers(frame, name)

    run_rule(tables, log, "C02", "invoices", rule_invoices)
    run_rule(tables, log, "C03", "invoice_items", rule_items)
    run_rule(tables, log, "C04", "expenses", rule_expenses)
    run_rule(tables, log, "C05", "ledger", rule_ledger)
    run_rule(tables, log, "C06", "products", rule_products)
    run_rule(tables, log, "C07", "inventory_movements", rule_movements)

    invoices = tables.get("invoices")
    if invoices is not None:
        checks.append(("C02_sale_total", "invoices", "PASS", "is_sale_total=%.2f"
                       % float((invoices["is_sale"] * invoices["total"]).sum())))

    check_unique_keys(tables, checks)
    check_orphans(tables, checks)
    check_numeric_sanity(tables, checks)

    os.makedirs(outputs_dir, exist_ok=True)
    write_csv(pd.DataFrame(log, columns=list(LOG_COLUMNS)),
              os.path.join(outputs_dir, "cleaning_log.csv"))
    write_csv(pd.DataFrame(checks, columns=list(DQ_COLUMNS)),
              os.path.join(outputs_dir, "dq_report.csv"))

    failures = sum(1 for c in checks if c[2] == "FAIL")
    if failures == 0:
        os.makedirs(clean_dir, exist_ok=True)
        for name in TABLES:
            frame = tables.get(name)
            if frame is not None:
                write_csv(frame, os.path.join(clean_dir, name + ".csv"))

    summarize(tables, checks, clean_dir)
    return 0 if failures == 0 else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
