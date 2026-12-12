# Abo Setta — Month 1 Final Tasks (HVIA)

Operational data system built on the client's exported JSON: clean -> match products -> warehouse -> KPIs -> alerts.
Status and daily log: `PROGRESS.md`. Business: `docs/01_BUSINESS.md`. Data: `docs/02_DATA.md`. Verified problems: `docs/03_PROBLEMS.md`.

Pipeline (raw data is NOT in this repo; it contains contact fields):
1. `scripts/01_extract_work.py` raw JSON -> PII-free CSVs
2. `scripts/03_clean.py` cleaning rules + data-quality report
3. `scripts/04_match_products.py` free-text item names -> product / family, with human-review queue
4. `scripts/02_build_warehouse.py` SQLite warehouse + KPI views

Every number is tagged computed / scenario / hypothesis. Code was written by OpenCode models from the briefs in `opencode_prompts/` and reviewed/verified independently.
