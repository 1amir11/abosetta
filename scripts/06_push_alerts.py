"""Post AboSetta business alerts to an n8n webhook as JSON.

Reads existing pipeline outputs (never raw data), builds a deterministic
payload idempotent per as_of date, and POSTs it via urllib. stdlib + pandas.
"""
from __future__ import annotations

import argparse, json, math, os, re, sys, time
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import pandas as pd

SEVERITIES = ("high", "medium", "low")
SEVERITY_ORDER = {name: i for i, name in enumerate(SEVERITIES)}
TAGS = {"computed", "scenario", "hypothesis", "estimated"}
ALERT_FIELDS = {"type", "severity", "subject", "title_ar", "detail_ar", "value", "tag"}
AS_OF_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

def _read_csv(path, **kwargs):
    """Read a utf-8-sig CSV, raising FileNotFoundError if it is missing."""
    path = Path(path)
    if not path.is_file(): raise FileNotFoundError(f"missing input file: {path}")
    return pd.read_csv(path, encoding="utf-8-sig", **kwargs)

def _text(value):
    """Return value as a stripped string, or '' for None/NaN."""
    try:
        return "" if value is None or pd.isna(value) else str(value).strip()
    except (TypeError, ValueError):
        return str(value).strip()

def _id_text(value):
    """Normalize an id so 123, 123.0 and '123' match across files."""
    text = _text(value)
    if text.endswith(".0") and text[:-2].lstrip("-").isdigit(): text = text[:-2]
    return text

def _num_series(frame, column):
    """Return column as a numeric Series (0.0 when absent or unparseable)."""
    if column not in frame.columns: return pd.Series(0.0, index=frame.index)
    series = frame[column]
    if not pd.api.types.is_numeric_dtype(series):
        lowered = series.astype(str).str.strip().str.lower()
        series = lowered.map({"true": "1", "false": "0"}).fillna(series)
    return pd.to_numeric(series, errors="coerce").fillna(0.0)

def _clean_number(value, digits=2):
    """Return a finite JSON number; raise ValueError on NaN/inf/non-number."""
    try:
        number = float(str(value).replace(",", "").strip()) if isinstance(value, str) else float(value)
    except (TypeError, ValueError):
        raise ValueError("alert value must be a number") from None
    if isinstance(value, bool) or not math.isfinite(number):
        raise ValueError("alert value must be a finite number")
    return int(round(number)) if abs(number - round(number)) < 1e-9 else round(number, digits)

def _fmt(value):
    """Format a number with thousands separator and no decimals (Arabic text)."""
    try: number = float(value)
    except (TypeError, ValueError): number = 0.0
    return f"{number:,.0f}" if math.isfinite(number) else "0"

def _alert(kind, severity, subject, title, detail, value, tag, digits=2):
    """Build one alert dict in the exact schema field order."""
    return {"type": kind, "severity": severity, "subject": str(subject),
            "title_ar": title, "detail_ar": detail,
            "value": _clean_number(value, digits), "tag": tag}

def _summary_number(summary, key):
    """Parse a float from the receivables_summary key/value map (0.0 if bad)."""
    try: return float(str(summary.get(key, "")).replace(",", "").strip() or 0)
    except (TypeError, ValueError): return 0.0

def _validate_payload(payload):
    """Self-check the payload; raise ValueError (caller exits 2) on violation."""
    if set(payload) != {"as_of", "generated_by", "alerts"}:
        raise ValueError("payload must have exactly as_of, generated_by, alerts")
    as_of = payload.get("as_of", "")
    if not isinstance(as_of, str) or not AS_OF_RE.match(as_of):
        raise ValueError("as_of must match YYYY-MM-DD")
    try: date.fromisoformat(as_of)
    except ValueError: raise ValueError("as_of must be a valid YYYY-MM-DD date") from None
    if payload.get("generated_by") != "abosetta-pipeline":
        raise ValueError("generated_by must be 'abosetta-pipeline'")
    seen = set()
    for alert in payload["alerts"]:
        if set(alert) != ALERT_FIELDS: raise ValueError("alert has missing or extra fields")
        value = alert["value"]
        if (value is None or isinstance(value, bool) or not isinstance(value, (int, float))
                or (isinstance(value, float) and not math.isfinite(value))):
            raise ValueError("alert value must be a finite number, not null/NaN/inf")
        if alert["severity"] not in SEVERITY_ORDER or alert["tag"] not in TAGS:
            raise ValueError("alert has invalid severity or tag")
        if any(not isinstance(alert[f], str) or not alert[f].strip()
               for f in ("type", "subject", "title_ar", "detail_ar")):
            raise ValueError("alert text fields must be non-empty strings")
        key = (alert["type"], alert["subject"])
        if key in seen: raise ValueError(f"duplicate (type, subject) alert: {key}")
        seen.add(key)

def _safe_origin(url):
    """Return only scheme://host[:port] for logs; never path/query/credentials."""
    parsed = urlparse(url or "")
    host = parsed.hostname or ""
    if not parsed.scheme or not host: return "invalid-url"
    origin = f"{parsed.scheme}://{host}"
    try: port = parsed.port
    except ValueError: port = None
    return f"{origin}:{port}" if port else origin

def _write_payload(payload, out_path):
    """Write the payload as utf-8 JSON (ensure_ascii=False) to out_path."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def _print_summary(payload, out_path):
    """Print a compact English summary: counts by severity and by type."""
    severity = Counter(a["severity"] for a in payload["alerts"])
    kind = Counter(a["type"] for a in payload["alerts"])
    print(f"Wrote {out_path} as_of={payload['as_of']} alerts={len(payload['alerts'])}")
    print("Severity: " + ", ".join(f"{k}={severity.get(k, 0)}" for k in SEVERITIES))
    print("By type: " + (", ".join(f"{k}={kind[k]}" for k in sorted(kind)) or "-"))

def build_payload(outputs_dir, clean_dir):
    """Build and self-check the alerts payload from outputs/ and clean/ CSVs."""
    outputs, clean = Path(outputs_dir), Path(clean_dir)
    alerts = []
    summary_frame = _read_csv(outputs / "receivables_summary.csv", dtype=str, keep_default_na=False)
    summary = {_text(k): _text(v) for k, v in zip(summary_frame["key"], summary_frame["value"])} \
        if {"key", "value"} <= set(summary_frame.columns) else {}
    as_of = summary.get("as_of", "")
    retail_out = _summary_number(summary, "total_outstanding_retail")
    wholesale_out = _summary_number(summary, "total_outstanding_wholesale")
    alerts.append(_alert("receivables_total", "medium", "global", "إجمالي الديون المستحقة",
        f"إجمالي المستحق {_fmt(retail_out + wholesale_out)} جنيه "
        f"(تجزئة {_fmt(retail_out)} وجملة {_fmt(wholesale_out)} جنيه).",
        retail_out + wholesale_out, "computed"))
    party_frame = _read_csv(outputs / "receivables_by_party.csv")
    if len(party_frame):
        overdue = _num_series(party_frame, "overdue_outstanding_scenario").tolist()
        outstanding = _num_series(party_frame, "outstanding_total").tolist()
        ages = _num_series(party_frame, "oldest_age_days").tolist()
        parties = ([_id_text(v) for v in party_frame["party_id"]]
                   if "party_id" in party_frame.columns else [""] * len(party_frame))
        ranked = sorted((i for i, v in enumerate(overdue) if v > 0), key=lambda i: (-overdue[i], parties[i]))
        for i in ranked[:5]:
            amount = overdue[i]
            severity = "high" if amount >= 100000 else "medium" if amount >= 30000 else "low"
            alerts.append(_alert("receivables_overdue", severity, parties[i] or "global",
                f"متأخرات {parties[i]}" if parties[i] else "متأخرات طرف",
                f"المستحق على {parties[i]} إجماليه {_fmt(outstanding[i])} جنيه، "
                f"وأقدم دين عمره {_fmt(ages[i])} يوم، والمتأخر (سيناريو) {_fmt(amount)} جنيه.",
                amount, "scenario"))
    conc = _read_csv(outputs / "concentration.csv")
    if len(conc) and "alert" in conc.columns:
        channels = [_text(v) for v in conc["channel"]] if "channel" in conc.columns else [""] * len(conc)
        top1 = _num_series(conc, "top1_share").tolist()
        top3 = _num_series(conc, "top3_share").tolist()
        for channel, flag, t1, t3 in zip(channels, [_text(v).upper() for v in conc["alert"]], top1, top3):
            if flag != "HIGH": continue
            detail = (f"حصة أكبر عميل {_fmt(t1 * 100)}% وحصة أكبر 3 عملاء {_fmt(t3 * 100)}% "
                      f"من إيرادات قناة {channel}.")
            if channel.lower() == "retail": detail += " هوية العميل الأكبر غير مؤكدة: حساب افتراضي أو فواتير اتسجلت متأخر (hypothesis)"
            alerts.append(_alert("concentration_high", "high" if t1 > 0.5 else "medium",
                channel or "global", f"تركيز عالٍ في قناة {channel}", detail, t1 * 100, "computed", digits=4))
    review = _read_csv(outputs / "review_queue.csv")
    review_total = float(_num_series(review, "value_total").sum())
    alerts.append(_alert("pending_review_queue", "medium" if len(review) > 100 else "low", "global",
        "عناصر بانتظار المراجعة",
        f"يوجد {_fmt(len(review))} عنصر بانتظار المراجعة وقيمتها {_fmt(review_total)} جنيه.",
        len(review), "computed"))
    dq = _read_csv(outputs / "dq_report.csv")
    if len(dq) and "status" in dq.columns:
        checks = [_text(v) for v in dq["check_id"]] if "check_id" in dq.columns else ["unknown"] * len(dq)
        tables = [_text(v) for v in dq["table"]] if "table" in dq.columns else [""] * len(dq)
        details = ([_text(v).replace("\n", " ") for v in dq["detail"]]
                   if "detail" in dq.columns else [""] * len(dq))
        for check, table, status, raw in zip(checks, tables, [_text(v).upper() for v in dq["status"]], details):
            if status != "FAIL": continue
            subject = check or "unknown"
            alerts.append(_alert("data_quality", "high", subject, f"فشل فحص جودة البيانات {subject}",
                f"الفحص {subject} على جدول {table or '-'} فشل: {raw}", 1, "computed"))
    invoices = _read_csv(clean / "invoices.csv")
    items = _read_csv(clean / "invoice_items.csv")
    sale_mask = _num_series(invoices, "is_sale") == 1
    subtotals = _num_series(invoices, "subtotal")
    total_sales = float(subtotals[sale_mask].sum()) if len(invoices) else 0.0
    with_items = {_id_text(v) for v in items["invoiceId"]} if "invoiceId" in items.columns else set()
    invoice_ids = ([_id_text(v) for v in invoices["id"]]
                   if "id" in invoices.columns else [""] * len(invoices))
    without = [i for i in range(len(invoices)) if bool(sale_mask.iloc[i]) and invoice_ids[i] not in with_items]
    without_total = float(sum(float(subtotals.iloc[i]) for i in without))
    share = (without_total / total_sales * 100) if total_sales > 0 else 0.0
    alerts.append(_alert("data_quality", "medium" if share > 5 else "low", "invoices_without_items",
        "فواتير مبيعات بدون بنود",
        f"يوجد {_fmt(len(without))} فاتورة مبيعات بدون بنود قيمتها {_fmt(without_total)} جنيه "
        f"({_fmt(share)}% من إجمالي المبيعات).", without_total, "computed"))
    movements = _read_csv(clean / "inventory_movements.csv")
    stock_count = int((_num_series(invoices, "stockApplied") == 1).sum())
    sale_moves = int((_num_series(movements, "is_sale_movement") == 1).sum())
    if stock_count > 0 and sale_moves == 0:
        alerts.append(_alert("stock_unreliable", "high", "global", "المبيعات مش بتخصم من المخزون",
            f"يوجد {_fmt(stock_count)} فاتورة مطبق عليها المخزون (stockApplied) "
            "لكن لا توجد أي حركة مخزون مبيعات.", stock_count, "computed"))
    alerts.sort(key=lambda a: (SEVERITY_ORDER[a["severity"]], -float(a["value"]), a["subject"], a["type"]))
    payload = {"as_of": as_of, "generated_by": "abosetta-pipeline", "alerts": alerts}
    _validate_payload(payload)
    return payload

def _post_payload(url, payload):
    """POST payload (20s timeout, 3 tries, 2s/5s backoff on network/5xx); return 0/3."""
    origin = _safe_origin(url)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    delays = (2, 5)
    for attempt in range(3):
        request = Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(request, timeout=20) as response:
                status = int(getattr(response, "status", 200))
                text = response.read().decode("utf-8", errors="replace")
        except HTTPError as exc:
            status = int(exc.code)
            try: text = exc.read().decode("utf-8", errors="replace")
            except (OSError, ValueError): text = ""
            print(f"HTTP {status} from {origin}: {text[:200]}")
            if 500 <= status < 600 and attempt < 2: time.sleep(delays[attempt]); continue
            return 3
        except (URLError, TimeoutError, OSError, ValueError):
            print(f"POST to {origin} failed on attempt {attempt + 1}/3: network error")
            if attempt < 2: time.sleep(delays[attempt])
            else: return 3
            continue
        print(f"HTTP {status} from {origin}: {text[:200]}")
        if status != 200:
            if 500 <= status < 600 and attempt < 2: time.sleep(delays[attempt]); continue
            return 3
        try: parsed = json.loads(text) if text.strip() else {}
        except ValueError: return 3
        return 0 if isinstance(parsed, dict) and parsed.get("ok") is True else 3
    return 3

def _build_parser():
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(description="Build business alerts and POST them to an n8n webhook.")
    parser.add_argument("outputs_dir", help="Directory with pipeline output CSVs")
    parser.add_argument("clean_dir", help="Directory with cleaned CSVs (invoices, items, movements)")
    parser.add_argument("--url", default=None, help="n8n webhook URL (or env N8N_ALERTS_URL)")
    parser.add_argument("--dry-run", action="store_true", help="Write payload only; do not POST")
    parser.add_argument("--out", default=None, help="Payload JSON path (default: <outputs_dir>/alerts_payload.json)")
    return parser

def main(argv=None):
    """CLI entry point; return the process exit code (0/2/3)."""
    args = _build_parser().parse_args(argv)
    outputs_dir, clean_dir = Path(args.outputs_dir), Path(args.clean_dir)
    url = (args.url or os.environ.get("N8N_ALERTS_URL", "") or "").strip()
    if not args.dry_run:
        if not url:
            print("Error: webhook URL is required: pass --url or set N8N_ALERTS_URL.", file=sys.stderr); return 2
        parsed = urlparse(url)
        try: bad_port = parsed.port is not None and not (0 < parsed.port < 65536)
        except ValueError: bad_port = True
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or bad_port
                or any(ch.isspace() for ch in url)):
            print(f"Error: invalid webhook URL ({_safe_origin(url)}).", file=sys.stderr); return 2
    try: payload = build_payload(outputs_dir, clean_dir)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr); return 2
    out_path = Path(args.out) if args.out else outputs_dir / "alerts_payload.json"
    try: _write_payload(payload, out_path)
    except OSError as exc:
        print(f"Error: could not write payload: {exc}", file=sys.stderr); return 2
    _print_summary(payload, out_path)
    if args.dry_run: return 0
    return _post_payload(url, payload)

if __name__ == "__main__":
    raise SystemExit(main())
