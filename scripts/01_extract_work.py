import json
import os
import sys

import pandas as pd

PII_COLUMNS = {
    "name",
    "phone",
    "phones",
    "email",
    "passwordHash",
    "fullName",
    "customerName",
    "partyName",
    "supplierName",
    "address",
    "addresses",
    "notes",
    "createdBy",
    "creator",
    "admin",
    "user",
    "salesName",
}
NAME_ALLOWED_TABLES = {"products", "invoice_items", "purchase_items"}


def as_list(value):
    return value if isinstance(value, list) else []


def val(record, key):
    if not isinstance(record, dict):
        return ""
    value = record.get(key, "")
    return "" if value is None else value


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def payments_total(payments):
    total = 0
    for payment in as_list(payments):
        amount = val(payment, "amount")
        if is_number(amount):
            total += amount
    return total


def sales_code_map(invoices):
    names = set()
    for invoice in as_list(invoices):
        raw = val(invoice, "salesName")
        if isinstance(raw, str) and raw.strip():
            names.add(raw)
    return {name: "S%02d" % (index + 1) for index, name in enumerate(sorted(names))}


def sales_code(invoice, mapping):
    raw = val(invoice, "salesName")
    if isinstance(raw, str):
        return mapping.get(raw, "")
    return ""


def build_rows(stores):
    customers = as_list(stores.get("customers"))
    suppliers = as_list(stores.get("suppliers"))
    products = as_list(stores.get("products"))
    invoices = as_list(stores.get("invoices"))
    purchases = as_list(stores.get("supplierPurchases"))
    ledger = as_list(stores.get("ledger"))
    expenses = as_list(stores.get("expenses"))
    balances = as_list(stores.get("inventoryBalances"))
    movements = as_list(stores.get("inventoryMovements"))
    returns = as_list(stores.get("returns"))
    approvals = as_list(stores.get("approvals"))
    branches = as_list(stores.get("branches"))
    sales = as_list(stores.get("sales"))

    mapping = sales_code_map(invoices)

    invoice_rows = []
    item_rows = []
    invoice_payment_rows = []
    for invoice in invoices:
        items = as_list(val(invoice, "items"))
        payments = as_list(val(invoice, "payments"))
        invoice_id = val(invoice, "id")
        invoice_rows.append(
            {
                "id": val(invoice, "id"),
                "number": val(invoice, "number"),
                "accountPartyType": val(invoice, "accountPartyType"),
                "accountPartyId": val(invoice, "accountPartyId"),
                "status": val(invoice, "status"),
                "isDraft": val(invoice, "isDraft"),
                "stockApplied": val(invoice, "stockApplied"),
                "subtotal": val(invoice, "subtotal"),
                "discount": val(invoice, "discount"),
                "total": val(invoice, "total"),
                "shippingCost": val(invoice, "shippingCost"),
                "invoiceDate": val(invoice, "invoiceDate"),
                "createdAt": val(invoice, "createdAt"),
                "updatedAt": val(invoice, "updatedAt"),
                "version": val(invoice, "version"),
                "branchId": val(invoice, "branchId"),
                "salesCode": sales_code(invoice, mapping),
                "n_items": len(items),
                "payments_total": payments_total(payments),
                "n_payments": len(payments),
            }
        )
        for line_no, item in enumerate(items, start=1):
            item_rows.append(
                {
                    "invoiceId": invoice_id,
                    "lineNo": line_no,
                    "productId": val(item, "productId"),
                    "name": val(item, "name"),
                    "qty": val(item, "qty"),
                    "unitPrice": val(item, "unitPrice"),
                    "originalPrice": val(item, "originalPrice"),
                    "lineTotal": val(item, "lineTotal"),
                    "costPrice": val(item, "costPrice"),
                    "manual": val(item, "manual"),
                    "trackStock": val(item, "trackStock"),
                }
            )
        for payment in payments:
            invoice_payment_rows.append(
                {
                    "invoiceId": invoice_id,
                    "paymentId": val(payment, "id"),
                    "method": val(payment, "method"),
                    "amount": val(payment, "amount"),
                    "date": val(payment, "date"),
                }
            )

    purchase_rows = []
    purchase_item_rows = []
    purchase_payment_rows = []
    for purchase in purchases:
        items = as_list(val(purchase, "items"))
        payments = as_list(val(purchase, "payments"))
        purchase_id = val(purchase, "id")
        purchase_rows.append(
            {
                "id": val(purchase, "id"),
                "supplierId": val(purchase, "supplierId"),
                "invoiceDate": val(purchase, "invoiceDate"),
                "createdAt": val(purchase, "createdAt"),
                "total": val(purchase, "total"),
                "status": val(purchase, "status"),
                "archived": val(purchase, "archived"),
                "branchId": val(purchase, "branchId"),
                "n_items": len(items),
                "payments_total": payments_total(payments),
            }
        )
        for line_no, item in enumerate(items, start=1):
            purchase_item_rows.append(
                {
                    "purchaseId": purchase_id,
                    "lineNo": line_no,
                    "productId": val(item, "productId"),
                    "name": val(item, "name"),
                    "qty": val(item, "qty"),
                    "unitCost": val(item, "unitCost"),
                    "unitPrice": val(item, "unitPrice"),
                    "lineTotal": val(item, "lineTotal"),
                }
            )
        for payment in payments:
            purchase_payment_rows.append(
                {
                    "purchaseId": purchase_id,
                    "paymentId": val(payment, "id"),
                    "method": val(payment, "method"),
                    "amount": val(payment, "amount"),
                    "date": val(payment, "date"),
                }
            )

    return [
        ("customers.csv", ["id", "segment", "branchId", "createdAt"], customers),
        ("parties.csv", ["id", "type", "active", "createdAt"], suppliers),
        (
            "products.csv",
            [
                "id",
                "sku",
                "name",
                "costPrice",
                "salePrice",
                "needsSetup",
                "trackStock",
                "lowStock",
                "active",
                "createdAt",
            ],
            products,
        ),
        (
            "invoices.csv",
            [
                "id",
                "number",
                "accountPartyType",
                "accountPartyId",
                "status",
                "isDraft",
                "stockApplied",
                "subtotal",
                "discount",
                "total",
                "shippingCost",
                "invoiceDate",
                "createdAt",
                "updatedAt",
                "version",
                "branchId",
                "salesCode",
                "n_items",
                "payments_total",
                "n_payments",
            ],
            invoice_rows,
        ),
        (
            "invoice_items.csv",
            [
                "invoiceId",
                "lineNo",
                "productId",
                "name",
                "qty",
                "unitPrice",
                "originalPrice",
                "lineTotal",
                "costPrice",
                "manual",
                "trackStock",
            ],
            item_rows,
        ),
        (
            "invoice_payments.csv",
            ["invoiceId", "paymentId", "method", "amount", "date"],
            invoice_payment_rows,
        ),
        (
            "purchases.csv",
            [
                "id",
                "supplierId",
                "invoiceDate",
                "createdAt",
                "total",
                "status",
                "archived",
                "branchId",
                "n_items",
                "payments_total",
            ],
            purchase_rows,
        ),
        (
            "purchase_items.csv",
            [
                "purchaseId",
                "lineNo",
                "productId",
                "name",
                "qty",
                "unitCost",
                "unitPrice",
                "lineTotal",
            ],
            purchase_item_rows,
        ),
        (
            "purchase_payments.csv",
            ["purchaseId", "paymentId", "method", "amount", "date"],
            purchase_payment_rows,
        ),
        (
            "ledger.csv",
            [
                "id",
                "partyId",
                "partyType",
                "amount",
                "kind",
                "source",
                "date",
                "recordedAt",
                "dueDate",
                "createdAt",
                "branchId",
                "method",
                "treasuryEffect",
                "receiptNumber",
                "invoiceId",
            ],
            ledger,
        ),
        (
            "expenses.csv",
            ["id", "amount", "paymentMethod", "reason", "createdAt"],
            expenses,
        ),
        (
            "inventory_balances.csv",
            ["id", "productId", "locationId", "qty", "updatedAt"],
            balances,
        ),
        (
            "inventory_movements.csv",
            [
                "id",
                "productId",
                "locationId",
                "delta",
                "afterQty",
                "type",
                "reference",
                "createdAt",
            ],
            movements,
        ),
        (
            "returns.csv",
            [
                "id",
                "invoiceId",
                "partyType",
                "type",
                "returnedValue",
                "replacementValue",
                "returnedCost",
                "replacementCost",
                "difference",
                "cashAmount",
                "amount",
                "profitEffect",
                "reason",
                "createdAt",
                "date",
            ],
            returns,
        ),
        (
            "approvals.csv",
            ["id", "type", "kind", "status", "invoiceId", "createdAt"],
            approvals,
        ),
        ("branches.csv", ["id", "active", "createdAt"], branches),
        ("sales_reps.csv", ["id", "target", "branchId", "createdAt"], sales),
    ]


def main():
    if len(sys.argv) != 3:
        print("usage: python scripts/01_extract_work.py <raw_json_path> <out_dir>")
        return 1

    raw_json_path = sys.argv[1]
    out_dir = sys.argv[2]

    with open(raw_json_path, "r", encoding="utf-8") as handle:
        root = json.load(handle)

    stores = root.get("stores") if isinstance(root, dict) else None
    if not isinstance(stores, dict):
        stores = {}

    tables = build_rows(stores)

    os.makedirs(out_dir, exist_ok=True)

    written = []
    manifest = []

    for name, columns, rows in tables:
        frame = pd.DataFrame(rows, columns=columns)
        path = os.path.join(out_dir, name)
        frame.to_csv(path, index=False, encoding="utf-8")
        written.append((os.path.splitext(name)[0], path))
        manifest.append({"table": name, "rows": len(rows)})

    manifest_path = os.path.join(out_dir, "_manifest.csv")
    pd.DataFrame(manifest, columns=["table", "rows"]).to_csv(
        manifest_path, index=False, encoding="utf-8"
    )
    written.append(("_manifest", manifest_path))

    offending = []
    for table, path in written:
        header = pd.read_csv(path, nrows=0, encoding="utf-8").columns
        for column in header:
            if column in PII_COLUMNS:
                if table in NAME_ALLOWED_TABLES and column == "name":
                    continue
                offending.append(table)

    if offending:
        for table, path in written:
            if os.path.exists(path):
                os.remove(path)
        print(
            "PII guard failed for tables: "
            + ", ".join(sorted(set(offending)))
            + " - all outputs removed"
        )
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
