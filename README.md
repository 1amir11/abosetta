# Abo Setta — Month 1 Final Tasks (HVIA)

Operational data system built on the client's exported JSON: clean -> match products -> warehouse -> KPIs -> alerts.
Status and daily log: `PROGRESS.md`. Business: `docs/01_BUSINESS.md`. Data: `docs/02_DATA.md`. Verified problems: `docs/03_PROBLEMS.md`.

Pipeline (raw data is NOT in this repo; it contains contact fields):
1. `scripts/01_extract_work.py` raw JSON -> PII-free CSVs
2. `scripts/03_clean.py` cleaning rules + data-quality report
3. `scripts/04_match_products.py` free-text item names -> product / family, with human-review queue
4. `scripts/02_build_warehouse.py` SQLite warehouse + KPI views

Every number is tagged computed / scenario / hypothesis. Code was written by OpenCode models from the briefs in `opencode_prompts/` and reviewed/verified independently.
5. `scripts/05_analytics.py` aging, RFM, concentration, stock coverage
6. `scripts/06_push_alerts.py outputs data/clean` alerts -> n8n (Alerts Intake + Daily Digest)
7. `scripts/07_build_dashboard_data.py` -> `dashboard/src/data.json` (gitignored: customer names + phones)
8. `scripts/08_verify_dashboard.py` re-computes the headline numbers independently (25/25)

## Dashboard (the single reference)
```
python scripts/07_build_dashboard_data.py
cd dashboard && npm run build          # -> delivery/dashboard.html (gitignored)
python app/server.py                   # -> http://127.0.0.1:8770
```
Pages: overview, collection, credit limits, pricing (unit calculator), cross-sell, catalog names, reps, stock, automation, data.
Every button ends in a visible result: a WhatsApp message to the customer (wa.me, logged in n8n "Abo Setta - Action
Requests"), a file for the accountant / shop system (`collections_log.csv`, `approved_prices.csv`), or a re-run that
changes the numbers on screen ("apply name decisions"). Decisions are append-only in `outputs/ops.db` (who + when).
Guide to every page and button: `docs/05_SOLUTIONS.md`. The server has no login and binds to 127.0.0.1 only.
