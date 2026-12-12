"""Product-resolution engine for free-text sold names.

Resolves every distinct sold_name_key to a catalog product and/or family with a
confidence, keeps a human review queue, and respects a persistent override table.

Usage:
    python scripts/04_match_products.py <clean_dir> <families_csv> <manual_dir> <outputs_dir>
"""

import csv
import difflib
import os
import re
import sys
from collections import Counter, defaultdict

# --- copied verbatim from scripts/02_build_warehouse.py ---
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
# ----------------------------------------------------------

FUZZY_MIN_SCORE = 0.90
MARGIN = 0.05
CONF_TO_VALUE = {"h": 0.6, "m": 0.4, "l": 0.25}
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
DIGITS_RE = re.compile(r"\d+")

MAPPING_COLS = [
    "name_key", "sample_name", "product_id", "product_name", "family",
    "method", "confidence", "note", "times_sold", "qty_total", "value_total",
]
REVIEW_COLS = MAPPING_COLS + [
    "priority_rank", "suggested_product_id", "suggested_product_name",
    "suggested_family",
]
LINE_COLS = [
    "invoiceId", "lineNo", "sold_name_key", "product_id", "family", "method",
    "confidence",
]
SUMMARY_COLS = [
    "method", "distinct_names", "lines", "line_share", "value", "value_share",
]
OVERRIDE_COLS = [
    "name_key", "product_id", "family", "decided_by", "decided_at", "note",
]


def to_float(value):
    """Parse a string into a float; blanks and bad values become 0.0."""
    if value is None:
        return 0.0
    try:
        return float(str(value).strip())
    except ValueError:
        return 0.0


def num_str(value):
    """Return a stable, compact numeric representation for CSV output."""
    return repr(round(float(value), 6))


def read_rows(path, encoding="utf-8-sig"):
    """Read a CSV into a list of stripped dicts, skipping fully blank rows."""
    with open(path, "r", encoding=encoding, newline="") as fh:
        reader = csv.DictReader(fh)
        rows = []
        for raw in reader:
            if not raw or all((v or "").strip() == "" for v in raw.values()):
                continue
            rows.append({
                (k.strip() if k else k): (v or "").strip()
                for k, v in raw.items()
            })
    return rows


def write_csv(path, header, rows, numeric_fields=()):
    """Write rows deterministically, formatting only the numeric fields."""
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in rows:
            writer.writerow([
                num_str(row.get(col)) if col in numeric_fields
                else row.get(col, "")
                for col in header
            ])


def ensure_overrides(path):
    """Create the override CSV with its header only when it is missing."""
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            csv.writer(fh).writerow(OVERRIDE_COLS)


def token_set(key):
    """Whitespace token set of an already normalized key."""
    return frozenset(key.split())


def numbers(key):
    """Multiset of digit sequences in a key (Arabic-Indic digits folded)."""
    return tuple(sorted(DIGITS_RE.findall(str(key).translate(ARABIC_DIGITS))))


def seq_ratio(a, b):
    """difflib similarity of two normalized keys."""
    return difflib.SequenceMatcher(None, a, b).ratio()


def jaccard(a, b):
    """Token-set Jaccard of two token sets."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def known_family(key, fam_lookup):
    """Family for a key only when it is present and not F99."""
    fam = fam_lookup.get(key)
    if fam and fam != "F99":
        return fam
    return None


def family_for_product(product_key, sold_key, fam_lookup):
    """Prefer the product's family, then the sold key's family, else F99."""
    fam = known_family(product_key, fam_lookup)
    if fam:
        return fam
    return known_family(sold_key, fam_lookup) or "F99"


def build_candidates(products, purchases):
    """Build deduplicated candidates, an exact index and id->name lookup."""
    by_id = {}
    exact = defaultdict(list)
    cand = {}
    for p in products:
        pid = p.get("id", "")
        name = p.get("name", "")
        by_id.setdefault(pid, name)
        key = norm_key(name)
        if not key or not pid:
            continue
        exact[key].append(p)
        ck = (key, pid)
        if ck not in cand:
            cand[ck] = {
                "key": key, "product_id": pid, "product_name": name,
                "product_key": key, "source": "product",
            }
    for it in purchases:
        pid = it.get("productId", "")
        if not pid:
            continue
        name = it.get("name", "")
        key = norm_key(name)
        if not key:
            continue
        ck = (key, pid)
        if ck in cand:
            continue
        pname = by_id.get(pid, name)
        cand[ck] = {
            "key": key, "product_id": pid, "product_name": pname,
            "product_key": norm_key(pname), "source": "purchase",
        }
    result = sorted(
        cand.values(),
        key=lambda c: (c["key"], c["product_id"], c["source"]),
    )
    for c in result:
        c["tokens"] = token_set(c["key"])
        c["nums"] = numbers(c["key"])
    for key in exact:
        exact[key].sort(key=lambda p: p.get("id", ""))
    return result, exact, by_id


def eligibility_reason(sold_key, sold_tokens, sold_nums, cand, seq, fam_lookup):
    """Return a rejection reason for a fuzzy candidate, or None if eligible."""
    ck = cand["key"]
    # Amendment 2: a single-token candidate must match the sold key exactly.
    if len(cand["tokens"]) == 1 and ck != sold_key:
        return "generic_token"
    # Amendment 3: both families known, different -> conflict.
    fs = known_family(sold_key, fam_lookup)
    fc = known_family(cand["product_key"] or ck, fam_lookup)
    if fs and fc and fs != fc:
        return "family_conflict"
    # Amendment (numeric guard): digit multisets must be identical.
    if sold_nums != cand["nums"]:
        return "number_conflict"
    # Amendment 2: short sold keys need a shared token or a very high ratio.
    if len(sold_tokens) <= 2:
        if not (sold_tokens & cand["tokens"]) and seq < 0.93:
            return "token_gate"
    return None


def fuzzy_resolve(sold_key, sold_tokens, sold_nums, candidates, fam_lookup):
    """Score every candidate, apply gates, and decide acceptance/ambiguity."""
    raw = []
    eligible = []
    rejected = []
    for c in candidates:
        ck = c["key"]
        if not ck:
            continue
        seq = seq_ratio(sold_key, ck)
        jac = jaccard(sold_tokens, c["tokens"])
        score = max(seq, jac)  # containment component removed
        raw.append((score, c))
        reason = eligibility_reason(
            sold_key, sold_tokens, sold_nums, c, seq, fam_lookup
        )
        if reason:
            rejected.append((score, reason, c))
        else:
            eligible.append((score, c))

    by_score = lambda t: (-t[0], t[1]["key"], t[1]["product_id"])
    rejected_key = lambda t: (-t[0], t[2]["key"], t[2]["product_id"])
    raw.sort(key=by_score)
    eligible.sort(key=by_score)
    rejected.sort(key=rejected_key)

    suggestion = raw[0] if raw else None
    best_score, best_cand = eligible[0] if eligible else (0.0, None)
    second_score = eligible[1][0] if len(eligible) > 1 else -1.0

    notes = []
    accepted = False
    if best_cand is not None and best_score >= FUZZY_MIN_SCORE:
        if best_score - second_score >= MARGIN:
            accepted = True
        else:
            notes.append("ambiguous")
    # Rejected-but-close candidates are only noted when they would have won.
    if rejected and rejected[0][0] >= best_score - 1e-12:
        notes.append(rejected[0][1])

    return {
        "accepted": accepted,
        "candidate": best_cand,
        "score": best_score,
        "note": ";".join(notes),
        "suggestion": suggestion,
    }


def resolve_key(key, sample, stats, ctx):
    """Resolve one distinct sold key into a full mapping row."""
    fam_lookup = ctx["fam_lookup"]
    row = {
        "name_key": key,
        "sample_name": sample or key,
        "product_id": "",
        "product_name": "",
        "family": "F99",
        "method": "unresolved",
        "confidence": 0.0,
        "note": "",
        "times_sold": stats["times_sold"],
        "qty_total": stats["qty_total"],
        "value_total": stats["value_total"],
        "suggested_product_id": "",
        "suggested_product_name": "",
        "suggested_family": "",
    }

    # 1. Human overrides always win and are never rewritten here.
    override = ctx["overrides"].get(key)
    if override is not None:
        pid = override.get("product_id", "")
        pname = ctx["by_id"].get(pid, "")
        row.update(
            product_id=pid,
            product_name=pname,
            family=override.get("family") or family_for_product(
                norm_key(pname), key, fam_lookup
            ),
            method="override",
            confidence=1.0,
            note=override.get("note", ""),
        )
        return row

    # Amendment 2: keys shorter than 3 chars skip product matching entirely.
    if len(key) >= 3:
        # 2. Exact catalog name match.
        exact = ctx["exact_index"].get(key)
        if exact:
            chosen = exact[0]  # lowest id lexicographically
            row.update(
                product_id=chosen.get("id", ""),
                product_name=chosen.get("name", ""),
                family=family_for_product(key, key, fam_lookup),
                method="exact",
                confidence=1.0,
                note="ambiguous_exact" if len(exact) > 1 else "",
            )
            return row

        # 3. Fuzzy matching with all gates applied.
        fz = fuzzy_resolve(
            key, token_set(key), numbers(key), ctx["candidates"], fam_lookup
        )
        sug = fz["suggestion"]
        if sug is not None:
            _, sc = sug
            row["suggested_product_id"] = sc["product_id"]
            row["suggested_product_name"] = sc["product_name"]
            row["suggested_family"] = family_for_product(
                sc["product_key"], key, fam_lookup
            )
        else:
            row["suggested_family"] = fam_lookup.get(key, "")
        row["note"] = fz["note"]

        if fz["accepted"]:
            c = fz["candidate"]
            row.update(
                product_id=c["product_id"],
                product_name=c["product_name"],
                family=family_for_product(c["product_key"], key, fam_lookup),
                method="fuzzy",
                confidence=round(fz["score"], 3),
            )
            return row
        if "ambiguous" in fz["note"] and fz["score"] >= FUZZY_MIN_SCORE:
            row.update(
                method="fuzzy",
                confidence=round(fz["score"], 3),
                family=fam_lookup.get(key, "F99"),
            )
            return row

    # 4. Family-only fallback (no accepted product).
    fam = fam_lookup.get(key, "F99")
    conf = ctx["conf_lookup"].get(key, "")
    if fam and fam != "F99":
        row.update(
            method="family_only",
            family=fam,
            confidence=CONF_TO_VALUE.get(conf, 0.25),
        )
        if not row["suggested_family"]:
            row["suggested_family"] = fam
    else:
        # 5. Unresolved.
        row.update(method="unresolved", family="F99", confidence=0.0)
    return row


def load_sales(invoice_items):
    """Aggregate lines per sold key and keep one record per invoice line."""
    lines = []
    stats = defaultdict(lambda: {
        "times_sold": 0, "qty_total": 0.0, "value_total": 0.0, "sample": "",
    })
    for it in invoice_items:
        key = (it.get("sold_name_key") or "").strip()
        value = to_float(it.get("lineTotal"))
        lines.append({
            "invoiceId": it.get("invoiceId", ""),
            "lineNo": it.get("lineNo", ""),
            "sold_name_key": key,
            "lineTotal": value,
        })
        # Include the empty key too, so mapped value ties to every line.
        s = stats[key]
        s["times_sold"] += 1
        s["qty_total"] += to_float(it.get("qty"))
        s["value_total"] += value
        if not s["sample"] and it.get("name"):
            s["sample"] = it["name"]
    return lines, stats


def needs_review(row):
    """Decide whether a mapping row belongs in the human review queue."""
    if "ambiguous" in row["note"]:
        return True
    if row["method"] == "unresolved":
        return True
    if row["method"] == "fuzzy" and row["confidence"] < 0.9:
        return True
    if row["method"] == "family_only" and row["confidence"] < 0.5:
        return True
    return False


def build_line_resolution(lines, mapping_rows):
    """Join each invoice line to its resolved mapping row."""
    by_key = {r["name_key"]: r for r in mapping_rows}
    out = []
    for ln in lines:
        r = by_key.get(ln["sold_name_key"])
        out.append({
            "invoiceId": ln["invoiceId"],
            "lineNo": ln["lineNo"],
            "sold_name_key": ln["sold_name_key"],
            "product_id": r["product_id"] if r else "",
            "family": r["family"] if r else "F99",
            "method": r["method"] if r else "unresolved",
            "confidence": r["confidence"] if r else 0.0,
            # Carried internally for build_summary; write_csv drops it because
            # it is not in LINE_COLS, so line_resolution.csv columns are unchanged.
            "lineTotal": ln["lineTotal"],
        })
    return out


def build_summary(line_rows, mapping_rows):
    """Aggregate line counts and value by resolution method."""
    agg = defaultdict(lambda: {"keys": set(), "lines": 0, "value": 0.0})
    total_lines = len(line_rows)
    total_value = sum(ln["lineTotal"] for ln in line_rows)
    for ln in line_rows:
        a = agg[ln["method"]]
        a["lines"] += 1
        a["value"] += ln["lineTotal"]
        if ln["sold_name_key"]:
            a["keys"].add(ln["sold_name_key"])
    out = []
    for method, a in agg.items():
        out.append({
            "method": method,
            "distinct_names": len(a["keys"]),
            "lines": a["lines"],
            "line_share": a["lines"] / total_lines if total_lines else 0.0,
            "value": a["value"],
            "value_share": a["value"] / total_value if total_value else 0.0,
        })
    out.sort(key=lambda r: (-r["value"], r["method"]))
    return out


def print_summary(summary):
    """Print the aggregate method summary (no row-level data)."""
    print("%-12s %8s %8s %12s %16s %12s" % (
        "method", "names", "lines", "line_share", "value", "value_share"
    ))
    for r in summary:
        print("%-12s %8d %8d %12.6f %16.2f %12.6f" % (
            r["method"], r["distinct_names"], r["lines"],
            r["line_share"], r["value"], r["value_share"],
        ))


def self_check(lines, line_rows, mapping_rows):
    """Return a list of integrity problems; empty means everything passed."""
    problems = []
    if len(line_rows) != len(lines):
        problems.append("line_resolution row count != invoice_items row count")
    original = Counter((ln["invoiceId"], ln["lineNo"]) for ln in lines)
    resolved = Counter((ln["invoiceId"], ln["lineNo"]) for ln in line_rows)
    if original != resolved:
        problems.append("invoice line keys do not match one-to-one")
    source_value = sum(ln["lineTotal"] for ln in lines)
    mapped_value = sum(r["value_total"] for r in mapping_rows)
    if abs(source_value - mapped_value) > 0.01:
        problems.append("mapped value_total does not tie to invoice lineTotal")
    keys = [r["name_key"] for r in mapping_rows]
    if len(keys) != len(set(keys)):
        problems.append("duplicate name_key in product_mapping")
    return problems


def main(argv):
    if len(argv) != 5:
        print("usage: python scripts/04_match_products.py <clean_dir> "
              "<families_csv> <manual_dir> <outputs_dir>")
        return 0

    clean_dir, families_csv, manual_dir, outputs_dir = argv[1:]
    os.makedirs(outputs_dir, exist_ok=True)

    invoice_items = read_rows(os.path.join(clean_dir, "invoice_items.csv"))
    products = read_rows(os.path.join(clean_dir, "products.csv"))
    purchases = read_rows(os.path.join(clean_dir, "purchase_items.csv"))
    families = read_rows(families_csv)

    fam_lookup = {}
    conf_lookup = {}
    for r in families:
        key = r.get("name_key", "")
        if key and key not in fam_lookup:
            fam_lookup[key] = r.get("family", "") or "F99"
            conf_lookup[key] = r.get("confidence", "")

    overrides_path = os.path.join(manual_dir, "mapping_overrides.csv")
    ensure_overrides(overrides_path)
    overrides = {
        r["name_key"]: r
        for r in read_rows(overrides_path)
        if r.get("name_key")
    }

    lines, stats = load_sales(invoice_items)
    candidates, exact_index, by_id = build_candidates(products, purchases)
    ctx = {
        "fam_lookup": fam_lookup,
        "conf_lookup": conf_lookup,
        "overrides": overrides,
        "candidates": candidates,
        "exact_index": exact_index,
        "by_id": by_id,
    }

    mapping_rows = [
        resolve_key(key, s["sample"], s, ctx) for key, s in stats.items()
    ]
    mapping_rows.sort(key=lambda r: (-r["value_total"], r["name_key"]))

    review_rows = []
    for rank, row in enumerate(mapping_rows, 1):
        if needs_review(row):
            review = dict(row)
            review["priority_rank"] = rank
            review_rows.append(review)

    line_rows = build_line_resolution(lines, mapping_rows)
    summary = build_summary(line_rows, mapping_rows)

    write_csv(
        os.path.join(outputs_dir, "product_mapping.csv"),
        MAPPING_COLS, mapping_rows,
        numeric_fields={"confidence", "qty_total", "value_total"},
    )
    write_csv(
        os.path.join(outputs_dir, "review_queue.csv"),
        REVIEW_COLS, review_rows,
        numeric_fields={"confidence", "qty_total", "value_total"},
    )
    write_csv(
        os.path.join(outputs_dir, "line_resolution.csv"),
        LINE_COLS, line_rows, numeric_fields={"confidence"},
    )
    summary_rows = [{
        "method": r["method"],
        "distinct_names": r["distinct_names"],
        "lines": r["lines"],
        "line_share": repr(r["line_share"]),
        "value": r["value"],
        "value_share": repr(r["value_share"]),
    } for r in summary]
    write_csv(
        os.path.join(outputs_dir, "match_summary.csv"),
        SUMMARY_COLS, summary_rows, numeric_fields={"value"},
    )

    problems = self_check(lines, line_rows, mapping_rows)
    if problems:
        for p in problems:
            print("SELF-CHECK FAIL: %s" % p)
        return 2

    print_summary(summary)
    print("self-check: OK (%d lines, %d distinct names)" % (
        len(line_rows), len(mapping_rows)
    ))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
