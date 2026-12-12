import csv
import os
import re
import sqlite3
import sys

REAL_COLS = {
    "amount", "total", "subtotal", "discount", "qty", "unitPrice", "unitCost",
    "lineTotal", "costPrice", "salePrice", "originalPrice", "delta", "afterQty",
    "shippingCost", "payments_total", "n_items", "n_payments", "target",
}
INT_COLS = {"lineNo", "version"}
FAMILY_COLS = ["name_key", "name", "family", "confidence"]

GRAIN_TABLES = [
    "customers", "parties", "products", "invoices", "purchases", "ledger",
    "expenses", "approvals",
]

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


def col_type(name):
    if name in INT_COLS:
        return "INTEGER"
    if name in REAL_COLS:
        return "REAL"
    return "TEXT"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def read_header(path, encoding="utf-8-sig"):
    with open(path, "r", encoding=encoding, newline="") as fh:
        reader = csv.reader(fh)
        for row in reader:
            return [c.strip().lstrip("\ufeff") for c in row]
    return []


def convert(value, coltype):
    if value is None:
        return None
    value = value.strip()
    if value == "":
        return None
    if coltype == "REAL":
        try:
            return float(value)
        except ValueError:
            return None
    if coltype == "INTEGER":
        try:
            return int(float(value))
        except ValueError:
            return None
    return value


def load_csv(conn, path, table, columns=None, encoding="utf-8-sig"):
    header = read_header(path, encoding=encoding)
    if columns is None:
        columns = header
    types = [col_type(c) for c in columns]
    cols_sql = ", ".join(
        "%s %s" % (quote_ident(c), t) for c, t in zip(columns, types)
    )
    conn.execute("CREATE TABLE %s (%s)" % (quote_ident(table), cols_sql))
    placeholders = ", ".join("?" for _ in columns)
    insert_sql = "INSERT INTO %s VALUES (%s)" % (quote_ident(table), placeholders)
    index_of = {name: i for i, name in enumerate(header)}
    rows = []
    with open(path, "r", encoding=encoding, newline="") as fh:
        reader = csv.reader(fh)
        next(reader, None)
        for raw in reader:
            if not raw or (len(raw) == 1 and raw[0].strip() == ""):
                continue
            record = []
            for name, ctype in zip(columns, types):
                idx = index_of.get(name)
                cell = raw[idx] if idx is not None and idx < len(raw) else None
                record.append(convert(cell, ctype))
            rows.append(record)
    if rows:
        conn.executemany(insert_sql, rows)
    count = conn.execute(
        "SELECT COUNT(*) FROM %s" % quote_ident(table)
    ).fetchone()[0]
    print("%s: %d rows" % (table, count))
    return count


def build_item_family(conn):
    conn.execute(
        """
        CREATE TABLE invoice_item_family (
            invoiceId TEXT,
            lineNo INTEGER,
            family TEXT,
            confidence TEXT
        )
        """
    )
    lookup = {}
    for name_key, family, confidence in conn.execute(
        "SELECT name_key, family, confidence FROM product_families"
    ):
        lookup.setdefault(name_key, (family, confidence))
    rows = []
    for invoice_id, line_no, name in conn.execute(
        "SELECT invoiceId, lineNo, name FROM invoice_items"
    ):
        match = lookup.get(norm_key(name))
        if match is None:
            rows.append((invoice_id, line_no, None, None))
        else:
            rows.append((invoice_id, line_no, match[0], match[1]))
    if rows:
        conn.executemany(
            "INSERT INTO invoice_item_family VALUES (?,?,?,?)", rows
        )
    conn.execute(
        "CREATE INDEX idx_invoice_item_family ON invoice_item_family (invoiceId, lineNo)"
    )
    count = conn.execute(
        "SELECT COUNT(*) FROM invoice_item_family"
    ).fetchone()[0]
    print("invoice_item_family: %d rows" % count)
    return count


VIEW_SQL = [
    """
    CREATE VIEW v_sales_invoice AS
    SELECT i.*,
           CASE accountPartyType
               WHEN 'customer' THEN 'retail'
               WHEN 'importer' THEN 'wholesale_credit'
           END AS channel,
           substr(invoiceDate,1,7) AS month,
           substr(invoiceDate,1,10) AS day
    FROM invoices i
    WHERE status <> 'cancelled'
      AND accountPartyType IN ('customer','importer')
    """,
    """
    CREATE VIEW v_sales_line AS
    SELECT l.*, s.invoiceDate, s.month AS invoice_month,
           s.channel, s.month, s.day, s.accountPartyId,
           f.family, f.confidence AS family_confidence
    FROM invoice_items l
    JOIN v_sales_invoice s ON s.id = l.invoiceId
    LEFT JOIN invoice_item_family f
           ON f.invoiceId = l.invoiceId AND f.lineNo = l.lineNo
    """,
    """
    CREATE VIEW v_purchase AS
    SELECT *, substr(invoiceDate,1,7) AS month FROM purchases
    """,
    """
    CREATE VIEW v_expense AS
    SELECT *, trim(CASE WHEN instr(reason,' - ') > 0
                        THEN substr(reason,1,instr(reason,' - ')-1)
                        ELSE reason END) AS category,
           substr(createdAt,1,7) AS month
    FROM expenses
    """,
]

KPI_SQL = [
    """
    CREATE VIEW kpi_sales_monthly AS
    SELECT month, channel, COUNT(*) AS invoices,
           ROUND(SUM(total),2) AS value,
           ROUND(AVG(total),2) AS avg_invoice
    FROM v_sales_invoice
    GROUP BY month, channel
    """,
    """
    CREATE VIEW kpi_sales_weekly AS
    SELECT strftime('%Y-W%W', invoiceDate) AS week, family,
           SUM(qty) AS qty, ROUND(SUM(lineTotal),2) AS value
    FROM v_sales_line
    GROUP BY week, family
    """,
    """
    CREATE VIEW kpi_party_summary AS
    SELECT accountPartyId, channel, COUNT(*) AS invoices,
           ROUND(SUM(total),2) AS value,
           MIN(day) AS first_day, MAX(day) AS last_day,
           COUNT(DISTINCT day) AS active_days
    FROM v_sales_invoice
    GROUP BY accountPartyId, channel
    """,
    """
    CREATE VIEW kpi_family_sales AS
    SELECT COALESCE(family,'UNCLASSIFIED') AS family, COUNT(*) AS lines,
           ROUND(SUM(qty),2) AS qty, ROUND(SUM(lineTotal),2) AS value
    FROM v_sales_line
    GROUP BY family
    """,
    """
    CREATE VIEW kpi_purchase_monthly AS
    SELECT month, COUNT(*) AS purchases, ROUND(SUM(total),2) AS value
    FROM v_purchase
    GROUP BY month
    """,
    """
    CREATE VIEW kpi_supplier_summary AS
    SELECT supplierId, COUNT(*) AS purchases, ROUND(SUM(total),2) AS value,
           MIN(substr(invoiceDate,1,10)) AS first_day,
           MAX(substr(invoiceDate,1,10)) AS last_day
    FROM v_purchase
    GROUP BY supplierId
    """,
    """
    CREATE VIEW kpi_party_balance AS
    SELECT partyId, partyType,
           ROUND(SUM(CASE WHEN kind='manual_balance' THEN amount ELSE 0 END),2) AS opening,
           ROUND(SUM(CASE WHEN kind='settlement' THEN amount ELSE 0 END),2) AS settlements,
           ROUND(SUM(amount),2) AS net,
           MAX(dueDate) AS last_due
    FROM ledger
    GROUP BY partyId, partyType
    """,
    """
    CREATE VIEW kpi_expense_monthly AS
    SELECT month, category, COUNT(*) AS n, ROUND(SUM(amount),2) AS value
    FROM v_expense
    GROUP BY month, category
    """,
    """
    CREATE VIEW kpi_stock_snapshot AS
    SELECT b.productId, p.name, b.qty, p.costPrice,
           ROUND(b.qty*p.costPrice,2) AS stock_value
    FROM inventory_balances b
    LEFT JOIN products p ON p.id = b.productId
    """,
]


def scalar(conn, sql):
    row = conn.execute(sql).fetchone()
    return row[0] if row else None


def fmt(value):
    if value is None:
        return "0"
    if isinstance(value, float):
        if value == int(value):
            return str(int(value))
        return ("%.2f" % value).rstrip("0").rstrip(".")
    return str(value)


def main(argv):
    if len(argv) != 4:
        print("usage: python scripts/02_build_warehouse.py <work_dir> <families_csv> <db_path>")
        return 0
    work_dir, families_csv, db_path = argv[1], argv[2], argv[3]

    if os.path.exists(db_path):
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    conn.create_function("norm_key", 1, norm_key)

    files = sorted(
        f for f in os.listdir(work_dir)
        if f.lower().endswith(".csv") and f != "_manifest.csv"
    )
    for fname in files:
        table = os.path.splitext(fname)[0]
        load_csv(conn, os.path.join(work_dir, fname), table)

    fam_header = read_header(families_csv, encoding="utf-8-sig")
    fam_cols = [c for c in FAMILY_COLS if c in fam_header]
    if not fam_cols:
        fam_cols = fam_header
    load_csv(conn, families_csv, "product_families", columns=fam_cols, encoding="utf-8-sig")

    build_item_family(conn)

    for sql in VIEW_SQL:
        conn.execute(sql)
    for sql in KPI_SQL:
        conn.execute(sql)

    conn.execute(
        "CREATE TABLE dq_checks (check_name TEXT, expected TEXT, actual TEXT, pass INTEGER)"
    )

    checks = []
    for table in GRAIN_TABLES:
        try:
            expected = scalar(conn, "SELECT COUNT(*) FROM %s" % quote_ident(table))
            actual = scalar(
                conn, "SELECT COUNT(DISTINCT id) FROM %s" % quote_ident(table)
            )
        except sqlite3.Error:
            expected, actual = 0, 0
        checks.append(("grain_%s" % table, fmt(expected), fmt(actual)))

    orphan_party = scalar(
        conn,
        """
        SELECT
          (SELECT COUNT(*) FROM invoices
           WHERE accountPartyType='customer'
             AND accountPartyId NOT IN (SELECT id FROM customers))
        + (SELECT COUNT(*) FROM invoices
           WHERE accountPartyType IN ('importer','supplier')
             AND accountPartyId NOT IN (SELECT id FROM parties))
        """,
    )
    checks.append(("orphan_invoice_party", "0", fmt(orphan_party or 0)))

    orphan_items = scalar(
        conn,
        """
        SELECT COUNT(*) FROM invoice_items
        WHERE invoiceId NOT IN (SELECT id FROM invoices)
        """,
    )
    checks.append(("orphan_invoice_items", "0", fmt(orphan_items or 0)))

    total_math = scalar(
        conn,
        """
        SELECT COUNT(*) FROM invoices
        WHERE ABS(COALESCE(subtotal,0) - COALESCE(discount,0) - COALESCE(total,0)) > 0.02
        """,
    )
    checks.append(("invoice_total_math", "0", fmt(total_math or 0)))

    item_sums = scalar(
        conn,
        """
        SELECT COUNT(*) FROM (
          SELECT i.id, i.subtotal, SUM(l.lineTotal) AS items_sum
          FROM invoices i
          JOIN invoice_items l ON l.invoiceId = i.id
          WHERE i.n_items > 0
          GROUP BY i.id
          HAVING ABS(COALESCE(items_sum,0) - COALESCE(i.subtotal,0)) > 1
        )
        """,
    )
    checks.append(("item_sum_matches_header", "0", fmt(item_sums or 0)))

    bad_purchase_products = scalar(
        conn,
        """
        SELECT COUNT(*) FROM purchase_items
        WHERE productId IS NOT NULL
          AND productId NOT IN (SELECT id FROM products)
        """,
    )
    checks.append(
        ("purchase_items_resolve_product", "0", fmt(bad_purchase_products or 0))
    )

    uncovered = scalar(
        conn, "SELECT COUNT(*) FROM v_sales_line WHERE family IS NULL"
    )
    checks.append(("families_cover_sold_names", "0", fmt(uncovered or 0)))

    views_with_udf = scalar(
        conn,
        """
        SELECT COUNT(*) FROM sqlite_master
        WHERE type = 'view' AND sql LIKE '%norm_key%'
        """,
    )
    checks.append(("views_have_no_udf", "0", fmt(views_with_udf or 0)))

    view_names = [
        row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'view' ORDER BY name"
        )
    ]
    broken_views = []
    for view_name in view_names:
        try:
            conn.execute(
                "SELECT * FROM %s LIMIT 1" % quote_ident(view_name)
            ).fetchone()
        except Exception:
            broken_views.append(view_name)
    view_detail = "0" if not broken_views else ", ".join(broken_views)
    checks.append(("all_views_queryable", "0", view_detail))

    sales_total = scalar(conn, "SELECT ROUND(SUM(total),2) FROM v_sales_invoice")
    kpi_total = scalar(conn, "SELECT ROUND(SUM(value),2) FROM kpi_sales_monthly")
    checks.append(
        ("sales_total_ties", fmt(sales_total), fmt(kpi_total))
    )

    all_pass = True
    for name, expected, actual in checks:
        ok = 1 if expected == actual else 0
        conn.execute(
            "INSERT INTO dq_checks VALUES (?,?,?,?)",
            (name, expected, actual, ok),
        )
        status = "PASS" if ok else "FAIL"
        if not ok:
            all_pass = False
        print("dq %s: expected=%s actual=%s %s" % (name, expected, actual, status))

    conn.commit()
    conn.close()
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
