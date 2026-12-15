"""Abo Setta: the one dashboard (delivery/dashboard.html) + its work queues, served locally.

    python app/server.py            ->  http://127.0.0.1:8770

Rule: every button ends in something the user can see or use. A decision is a new row in outputs/ops.db
(append-only: who + when; the latest row per item counts; "reopen" clears it) and always has one of these results:
  - WhatsApp  : remind (collection), hold / release (credit), offered (cross) -> the server writes the customer
                message, logs it in n8n "Abo Setta - Action Requests", and returns a wa.me link that opens WhatsApp
                on the customer's number with the message ready. The phone never goes to n8n.
  - Files     : prices -> outputs/approved_prices.csv (downloadable price list); collected -> outputs/collections_log.csv
                (for the accountant to enter into the shop system); names -> data/manual/mapping_overrides.csv, and
                "apply" re-runs matching + analytics + dashboard build so the coverage numbers change on screen.
  - On screen : promise date (row comes back when due), dispute reason (owner list), credit limit, rep target.
Wrong phone numbers are fixed from the dashboard into data/manual/phone_overrides.csv.

Standard library only. Binds to 127.0.0.1 only: there is no login, so it must not be exposed to a network.
Item facts (amount, party, age, phone) are read from dashboard/src/data.json on the server, never from the browser.
"""
import csv
import json
import os
import re
import sqlite3
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "delivery" / "dashboard.html"
DATA = ROOT / "dashboard" / "src" / "data.json"
# A fresh clone has no private data: serve the shareable demo (no names or phones) from demo/.
DEMO = not (PAGE.exists() and DATA.exists())
if DEMO:
    PAGE, DATA = ROOT / "demo" / "dashboard.html", ROOT / "demo" / "data.json"
OPS = ROOT / "outputs" / "ops.db"
OVERRIDES = ROOT / "data" / "manual" / "mapping_overrides.csv"
PHONES = ROOT / "data" / "manual" / "phone_overrides.csv"
PRICES = ROOT / "outputs" / "approved_prices.csv"
COLLECTIONS = ROOT / "outputs" / "collections_log.csv"
DOWNLOADS = {"approved_prices": PRICES, "collections_log": COLLECTIONS}
PORT = int(os.getenv("PORT", "8770"))
N8N_BASE = os.getenv("N8N_BASE", "https://no1.app.n8n.cloud/webhook/")
HOOKS = {"actions": "abosetta-actions", "digest": "abosetta-digest-now"}

ACTORS = {"owner": "المالك", "accountant": "المحاسب", "sales": "المبيعات"}
DECISIONS = {
    "collection": {"collected", "promised", "remind", "dispute", "reopen"},
    "names": {"accept", "family", "not_product", "reopen"},
    "prices": {"approve", "edit", "units", "reopen"},
    "credit": {"set_limit", "hold", "release", "reopen"},
    "cross": {"offered", "bought", "not_interested", "reopen"},
    "reps": {"set_target", "reopen"},
}
KEY = {"collection": "invoice_id", "names": "name_key", "prices": "product_id",
       "credit": "party_id", "cross": "party_id", "reps": "salesCode"}
OWNER_ONLY = {("prices", "approve"), ("prices", "edit"), ("prices", "units"), ("credit", "set_limit"),
              ("credit", "hold"), ("credit", "release"), ("reps", "set_target")}
WHATSAPP = {("collection", "remind"): "collection_reminder", ("credit", "hold"): "credit_hold",
            ("credit", "release"): "credit_release", ("cross", "offered"): "cross_offer"}
SALE_UNITS = {"متر", "قطعة", "جرام", "كيلو", "علبة", "دستة", "لفة", "كيس"}
MOBILE = re.compile(r"^(?:0020|20|0)?(1[0125]\d{8})$")


def load_items():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    return {kind: {r[KEY[kind]]: r for r in data["work"][kind]} for kind in KEY}, set(data["fam_label"])


ITEMS, FAMILIES = load_items()


def norm_phone(raw):
    m = MOBILE.match(re.sub(r"\D", "", str(raw or "")))
    return "0" + m.group(1) if m else None


def load_phone_overrides():
    if not PHONES.exists():
        return {}
    with PHONES.open(encoding="utf-8-sig", newline="") as fh:
        return {r["party_id"]: r["phone"] for r in csv.DictReader(fh)}


PHONE_OV = load_phone_overrides()


def party_ids():
    return {r["party_id"] for kind in ("collection", "credit", "cross") for r in ITEMS[kind].values()}


def phone_of(item):
    return PHONE_OV.get(item.get("party_id")) or (item.get("phone") if item.get("phone_ok") else None)


def db():
    con = sqlite3.connect(OPS)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS decisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, item_id TEXT NOT NULL, decision TEXT NOT NULL,
        value TEXT, note TEXT, actor TEXT NOT NULL, at TEXT NOT NULL, sent TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, workflow TEXT NOT NULL, ok INTEGER NOT NULL, summary TEXT, at TEXT NOT NULL)""")
    return con


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def egp(v):
    return f"{round(float(v)):,}"


def post_n8n(hook, payload, timeout=20):
    req = urllib.request.Request(N8N_BASE + HOOKS[hook], data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
            try:
                return True, json.loads(body)
            except ValueError:
                return True, {"summary": body[:300]}
    except urllib.error.HTTPError as e:
        return False, {"summary": f"n8n رد بـ {e.code}"}
    except (urllib.error.URLError, TimeoutError) as e:
        return False, {"summary": f"مقدرناش نوصل لـ n8n ({e.__class__.__name__})"}


def latest(con):
    out = {k: {} for k in DECISIONS}
    for r in con.execute("SELECT * FROM decisions ORDER BY id"):
        if r["kind"] in out:  # older kinds (e.g. retired "customers") are kept in the log but not applied
            out[r["kind"]][r["item_id"]] = dict(r)
    for kind in out:  # "reopen" clears the item
        out[kind] = {i: r for i, r in out[kind].items() if r["decision"] != "reopen"}
    return out


def last_value(con, kind, item_id, decision):
    row = con.execute("SELECT value FROM decisions WHERE kind=? AND item_id=? AND decision=? ORDER BY id DESC LIMIT 1",
                      (kind, item_id, decision)).fetchone()
    return row["value"] if row else None


def state():
    with db() as con:
        log = [dict(r) for r in con.execute("SELECT * FROM decisions ORDER BY id DESC LIMIT 200")]
        runs = [dict(r) for r in con.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 20")]
        return {"live": True, "decisions": latest(con), "log": log, "runs": runs, "actors": ACTORS,
                "phones": PHONE_OV, "pending_names": pending_names(), "today": date.today().isoformat(),
                "files": {k: p.exists() for k, p in DOWNLOADS.items()}, "n8n": N8N_BASE, "since": now()}


# ---------- customer messages (Egyptian Arabic, signed by the shop) ----------
def short_family(label):
    return re.sub(r"\s*\([^)]*\)", "", label or "").strip()


def customer_message(kind, decision, item, limit=None):
    name = item.get("name") or "حضرتك"
    hello = f"أهلًا {name}، معاك محل أبو ستة."
    if kind == "collection":
        tail = (f"الفاتورة متأخرة {item['age_days']} يوم، فياريت نتفق على ميعاد سداد قريب."
                if item["age_days"] > 30 else "ياريت تبلغنا بميعاد السداد المناسب لحضرتك.")
        return (f"{hello}\nبنفكّر حضرتك بفاتورة رقم {item['number']} بتاريخ {item['invoice_date']}، "
                f"والمتبقي منها {egp(item['outstanding'])} جنيه.\n{tail}\nشكرًا لتعاملك معانا.")
    if (kind, decision) == ("credit", "hold"):
        if item["owed"] > limit:
            why = (f"رصيد حساب حضرتك الآجل وصل {egp(item['owed'])} جنيه، وده أعلى من حد الآجل المحدد لحسابك "
                   f"({egp(limit)} جنيه).\nلحد ما الرصيد ينزل تحت الحد، الطلبات الجديدة هتكون كاش.")
        else:
            why = (f"رصيد حساب حضرتك الآجل حاليًا {egp(item['owed'])} جنيه.\n"
                   f"الطلبات الجديدة هتكون كاش مؤقتًا لحد ما نسوّي الحساب سوا.")
        return f"{hello}\n{why}\nلأي استفسار كلّمنا، وشكرًا لتفهّمك."
    if (kind, decision) == ("credit", "release"):
        return f"{hello}\nحساب حضرتك الآجل اتفعّل تاني بحد {egp(limit)} جنيه.\nشكرًا لالتزامك وتعاملك معانا."
    if kind == "cross":
        return (f"{hello}\nلاحظنا إن حضرتك بتشتري {short_family(item['because_label'])} من عندنا، "
                f"وعملاء كتير بياخدوا معاها {short_family(item['offer_label'])}.\n"
                f"تحب نبعتلك الأصناف المتاحة منها والأسعار؟")
    raise ValueError("مفيش رسالة للقرار ده")


def wa_link(phone, text):
    return "https://wa.me/20" + phone[1:] + "?text=" + quote(text)


# ---------- files ----------
def write_prices(con):
    approved = {i: r for i, r in latest(con)["prices"].items() if r["decision"] in ("approve", "edit", "units")}
    with PRICES.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["product_id", "sku", "name", "sale_price", "sale_unit", "units_per_purchase_unit", "cost_price",
                    "unit_cost", "margin_pct", "approved_by", "approved_at", "note"])
        for pid, r in approved.items():
            it = ITEMS["prices"][pid]
            if r["decision"] == "units":
                u = json.loads(r["value"])
                price, unit, per = u["price"], u["unit"], u["per_pack"]
            else:
                price, unit, per = float(r["value"]), "", 1
            unit_cost = float(it["costPrice"]) / float(per or 1)
            margin = round((price - unit_cost) / price * 100, 1) if price else ""
            w.writerow([pid, it["sku"], it["name"], price, unit, per, it["costPrice"], round(unit_cost, 2), margin,
                        ACTORS[r["actor"]], r["at"], r["note"] or ""])


def write_collections(con):
    rows = [r for r in latest(con)["collection"].values() if r["decision"] == "collected"]
    with COLLECTIONS.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["invoice_id", "invoice_number", "party_id", "customer", "amount_collected", "outstanding_before",
                    "remaining", "recorded_by", "recorded_at", "note"])
        for r in sorted(rows, key=lambda x: x["at"]):
            it = ITEMS["collection"][r["item_id"]]
            amt = float(r["value"]) if r["value"] else it["outstanding"]  # older decisions had no amount = paid in full
            w.writerow([r["item_id"], it["number"], it["party_id"], it.get("name", ""), amt, it["outstanding"],
                        round(it["outstanding"] - amt, 2), ACTORS[r["actor"]], r["at"], r["note"] or ""])


def write_override(item, decision, value, actor, at, note):
    OVERRIDES.parent.mkdir(parents=True, exist_ok=True)
    new = not OVERRIDES.exists()
    if decision == "accept":
        pid, fam = item.get("suggested_product_id") or "", item.get("suggested_family") or item.get("family")
    elif decision == "family":
        pid, fam = "", value
    else:  # not_product
        pid, fam = "", "F99"
    with OVERRIDES.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["name_key", "product_id", "family", "decided_by", "decided_at", "note"])
        w.writerow([item["name_key"], pid, fam, ACTORS[actor], at, note or f"dashboard:{decision}"])


def pending_names():
    """Name decisions written to the overrides file but not yet applied (their name is still in the queue)."""
    if not OVERRIDES.exists():
        return 0
    with OVERRIDES.open(encoding="utf-8-sig", newline="") as fh:
        keys = {r["name_key"] for r in csv.DictReader(fh)}
    return len(keys & set(ITEMS["names"]))


# ---------- decisions ----------
def decide(body):
    kind, item_id, decision = body.get("kind"), str(body.get("item_id", "")), body.get("decision")
    actor, note, value = body.get("actor"), (body.get("note") or "").strip()[:300], body.get("value")
    if kind not in DECISIONS or decision not in DECISIONS[kind]:
        raise ValueError("قرار مش معروف")
    if actor not in ACTORS:
        raise ValueError("اختار مين بياخد القرار")
    item = ITEMS[kind].get(item_id)
    if item is None:
        raise ValueError("البند مش موجود في الداتا")
    if (kind, decision) in OWNER_ONLY and actor != "owner":
        raise ValueError("القرار ده بياخده المالك بس")

    if kind == "prices" and decision in ("approve", "edit"):
        value = float(item["suggested"] if decision == "approve" else value)
        if not 0 < value < 1e6:
            raise ValueError("سعر مش منطقي")
    if kind == "prices" and decision == "units":
        u = value if isinstance(value, dict) else {}
        per, price, unit = float(u.get("per_pack") or 0), float(u.get("price") or 0), u.get("unit")
        if not (0 < per <= 100000 and 0 < price < 1e6 and unit in SALE_UNITS):
            raise ValueError("كمّل الوحدة وعددها في وحدة الشراء والسعر")
        value = json.dumps({"per_pack": per, "unit": unit, "price": price}, ensure_ascii=False)
    if (kind, decision) in (("credit", "set_limit"), ("reps", "set_target")):
        value = float(value or 0)
        if not 0 < value < 1e8:
            raise ValueError("رقم مش منطقي")
    if kind == "names" and decision == "family" and value not in FAMILIES:
        raise ValueError("عائلة مش معروفة")
    if (kind, decision) == ("collection", "promised"):
        try:
            d = date.fromisoformat(str(value))
        except ValueError:
            raise ValueError("اختار تاريخ الوعد")
        if not date.today() <= d <= date.today() + timedelta(days=120):
            raise ValueError("تاريخ الوعد لازم يكون من النهارده لحد 4 شهور")
        value = d.isoformat()
    if (kind, decision) == ("collection", "collected"):
        # Partial payments add up: the stored value is the total collected on the invoice so far.
        with db() as con:
            cur_dec = latest(con)["collection"].get(item_id)
        before = ((float(cur_dec["value"]) if cur_dec["value"] else item["outstanding"])
                  if cur_dec and cur_dec["decision"] == "collected" else 0.0)
        remaining = item["outstanding"] - before
        amount = float(remaining if value in (None, "") else value)
        if not 0 < amount <= remaining + 0.5:
            raise ValueError(f"المبلغ لازم يكون بين 1 و{egp(remaining)} ج")
        value = round(before + amount, 2)
    if (kind, decision) == ("collection", "dispute") and len(note) < 3:
        raise ValueError("اكتب سبب النزاع عشان المالك يشوفه")

    with db() as con:
        cur_dec = latest(con)[kind].get(item_id)
        if (kind, decision) == ("credit", "release") and not (cur_dec and cur_dec["decision"] == "hold"):
            raise ValueError("الآجل مش موقوف أصلًا")
        wa = WHATSAPP.get((kind, decision))
        phone = msg = limit = None
        if wa:
            phone = phone_of(item)
            if not phone:
                raise ValueError("رقم العميل مش صحيح، صحّحه الأول من «صحّح الرقم» جنب الاسم")
            if kind == "credit":
                lv = last_value(con, "credit", item_id, "set_limit")
                limit = float(lv) if lv else item["suggested_limit"]
            msg = customer_message(kind, decision, item, limit)

        at = now()
        cur = con.execute("INSERT INTO decisions(kind,item_id,decision,value,note,actor,at) VALUES (?,?,?,?,?,?,?)",
                          (kind, item_id, decision, None if value is None else str(value), note, actor, at))
        result = {"ok": True}

        if wa:
            ok, resp = post_n8n("actions", {
                "type": wa, "party_id": item["party_id"], "name": item.get("name", ""),
                "invoice_id": item.get("invoice_id", ""), "number": item.get("number", ""),
                "channel": item.get("channel", "wholesale_credit"),
                "amount": item.get("outstanding") or item.get("owed") or item.get("value") or 0,
                "limit": limit or 0, "requested_by": ACTORS[actor], "requested_at": at, "note": note,
                "message_ar": msg})
            con.execute("UPDATE decisions SET sent=? WHERE id=?",
                        (at if ok else "failed: " + resp.get("summary", ""), cur.lastrowid))
            result.update(wa_url=wa_link(phone, msg), message_ar=msg, sent=ok,
                          summary="WhatsApp اتفتح على رقم العميل والرسالة جاهزة، دوس إرسال"
                                  + ("" if ok else " (السجل في n8n فشل، القرار اتسجل هنا)"))
        elif kind == "names" and decision != "reopen":
            write_override(item, decision, value, actor, at, note)
            result["summary"] = f"اتسجل. فيه {pending_names()} قرار أسماء مستني «طبّق القرارات» في صفحة الأصناف"
        elif kind == "prices":
            write_prices(con)
            result["summary"] = "السعر اتضاف لقايمة الأسعار المعتمدة (فوق في الصفحة، وتتنزل CSV)"
        elif kind == "collection" and decision in ("collected", "reopen"):
            write_collections(con)
            if decision == "collected":
                left = item["outstanding"] - value
                result["summary"] = (f"اتسجل في سجل التحصيل للمحاسب. إجمالي المحصّل {egp(value)} ج"
                                     + (f"، وباقي {egp(left)} ج فالفاتورة فضلت في الطابور" if left > 0.5 else ""))
        elif (kind, decision) == ("collection", "promised"):
            result["summary"] = f"الفاتورة هترجع الطابور يوم {value} لو الفلوس موصلتش"
        elif (kind, decision) == ("collection", "dispute"):
            result["summary"] = "النزاع ظهر عند المالك في «محتاج المالك» في نظرة عامة"
        elif kind == "cross" and decision in ("bought", "not_interested"):
            result["summary"] = "اتحسب في نسبة نجاح العروض فوق الصفحة"
        elif (kind, decision) == ("credit", "set_limit"):
            result["summary"] = f"الحد بقى {egp(value)} ج والشريط اتحسب عليه"
        elif (kind, decision) == ("reps", "set_target"):
            result["summary"] = f"الهدف {egp(value)} ج، ونسبة التحقيق ظهرت في الكارت"
    return result


def set_phone(body):
    if body.get("actor") not in ACTORS:
        raise ValueError("اختار مين بياخد القرار")
    pid = str(body.get("party_id", ""))
    if pid not in party_ids():
        raise ValueError("العميل مش موجود")
    phone = norm_phone(body.get("phone"))
    if not phone:
        raise ValueError("الرقم لازم يكون موبايل مصري: 01 وبعده 9 أرقام")
    PHONES.parent.mkdir(parents=True, exist_ok=True)
    new = not PHONES.exists()
    with PHONES.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["party_id", "phone", "decided_by", "decided_at"])
        w.writerow([pid, phone, ACTORS[body["actor"]], now()])
    PHONE_OV[pid] = phone
    return {"ok": True, "summary": f"الرقم اتصحّح لـ {phone} واتحفظ، وزراير WhatsApp اشتغلت للعميل ده"}


# ---------- run buttons ----------
def sh(cmd, cwd=ROOT, timeout=300):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout).strip()[-400:])
    return p.stdout


def coverage():
    m = json.loads(DATA.read_text(encoding="utf-8"))["match"]
    return {r["method"]: r["value_share"] for r in m}


def apply_names():
    """Re-run matching with the overrides, then analytics and the dashboard build, so the change shows on screen."""
    global ITEMS, FAMILIES
    before_q, before_c = len(ITEMS["names"]), coverage()
    py = sys.executable
    sh([py, "scripts/04_match_products.py", "data/clean", "outputs/product_families.csv", "data/manual", "outputs"])
    sh([py, "scripts/05_analytics.py", "data/clean", "outputs"])
    sh([py, "scripts/07_build_dashboard_data.py"])
    sh(["npm.cmd" if os.name == "nt" else "npm", "run", "build"], cwd=ROOT / "dashboard")
    ITEMS, FAMILIES = load_items()
    after_c = coverage()
    unres = lambda c: c.get("unresolved", 0) * 100
    summary = (f"اتطبق: طابور الأسماء {before_q} ← {len(ITEMS['names'])}، والقيمة اللي مش واضحة "
               f"{unres(before_c):.1f}% ← {unres(after_c):.1f}%. الصفحة هتتحدث.")
    return True, summary, {"reload": True}


def run(workflow):
    extra = {}
    if workflow == "alerts" and DEMO:
        alerts = json.loads(DATA.read_text(encoding="utf-8"))["alerts"]
        ok, summary = True, f"{len(alerts)} تنبيه (نسخة الديمو: من غير إرسال لـ n8n)"
        extra["items"] = [f"{a['title_ar']}: {a['detail_ar']}" for a in alerts]
        extra["share_text"] = "تنبيهات أبو ستة\n" + "\n".join("• " + a["detail_ar"] for a in alerts)
    elif workflow == "alerts":
        sh([sys.executable, "scripts/06_push_alerts.py", "outputs", "data/clean", "--url", N8N_BASE + "abosetta-alerts"],
           timeout=120)
        alerts = json.loads((ROOT / "outputs" / "alerts_payload.json").read_text(encoding="utf-8"))["alerts"]
        ok, summary = True, f"{len(alerts)} تنبيه اتبعتوا لـ n8n واتسجلوا"
        extra["items"] = [f"{a['title_ar']}: {a['detail_ar']}" for a in alerts]
        extra["share_text"] = "تنبيهات أبو ستة\n" + "\n".join("• " + a["detail_ar"] for a in alerts)
    elif workflow == "digest":
        ok, resp = post_n8n("digest", {"source": "dashboard"}, timeout=45)
        summary = resp.get("digest_ar") or resp.get("summary", "")
        extra["share_text"] = summary if ok else ""
    elif workflow == "names" and DEMO:
        ok = True
        summary = ("قرارات الأسماء متسجلة. إعادة بناء الأرقام محتاجة الداتا الكاملة، "
                   "فبتشتغل على جهاز المحل بس مش في نسخة الديمو.")
    elif workflow == "names":
        ok, summary, extra = apply_names()
    else:
        raise ValueError("workflow مش معروف")
    if extra.get("share_text"):
        extra["wa_url"] = "https://wa.me/?text=" + quote(extra["share_text"])
    with db() as con:
        con.execute("INSERT INTO runs(workflow,ok,summary,at) VALUES (?,?,?,?)", (workflow, int(ok), summary, now()))
    return {"ok": ok, "summary": summary, **extra}


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json; charset=utf-8", filename=None):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if path == "/api/state":
            return self.send(200, state())
        if path.startswith("/api/download/"):
            f = DOWNLOADS.get(path.rsplit("/", 1)[-1])
            if f and f.exists():
                return self.send(200, f.read_bytes(), "text/csv; charset=utf-8", f.name)
            return self.send(404, {"error": "الملف لسه متعملش"})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        # Only the dashboard itself may write: a page on another site could otherwise POST to localhost (CSRF).
        # JSON content type forces a CORS preflight that this server never answers, and a present Origin must be ours.
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
            return self.send(403, {"ok": False, "error": "origin not allowed"})
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self.send(415, {"ok": False, "error": "JSON only"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(n, 20000)) or b"{}")
            if self.path == "/api/decide":
                return self.send(200, decide(body))
            if self.path == "/api/phone":
                return self.send(200, set_phone(body))
            if self.path.startswith("/api/run/"):
                if body.get("actor") not in ACTORS:
                    raise ValueError("اختار مين بياخد القرار")
                return self.send(200, run(self.path.rsplit("/", 1)[-1]))
            self.send(404, {"error": "not found"})
        except (ValueError, TypeError) as e:
            self.send(400, {"ok": False, "error": str(e)})
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            self.send(500, {"ok": False, "error": f"التشغيل فشل: {e}"})

    def log_message(self, fmt, *args):
        if args and str(args[0]).startswith("POST"):
            sys.stderr.write(f"{now()} {args[0]} {args[1] if len(args) > 1 else ''}\n")


if __name__ == "__main__":
    db().close()
    print(f"Abo Setta dashboard{' (demo: no names or phones)' if DEMO else ''}: http://127.0.0.1:{PORT}   (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
