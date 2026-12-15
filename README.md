# Abo Setta: Month 1 Final Task (HVIA Data & AI)

Abo Setta is a craft and decoration supplies shop that sells wholesale and retail. This project takes one data export from the shop's system (70 days, up to 2026-12-10) and turns it into work tools the shop uses every day. It does three things:
- finds the problems that cost the shop money and confirms each one from the data;
- gives each problem a queue of decisions in a dashboard;
- makes every decision end in a real result, such as a WhatsApp message to the customer, a file for the accountant or a price list for the shop.

## Run it (one command, no install)
Needs Python 3.10+ only.
```
python app/server.py
```
Then open http://127.0.0.1:8770, choose who is deciding at the bottom of the sidebar (owner, accountant or sales), and use the queues.

What a fresh clone runs:
- **The demo** in `demo/`. Customer names and phone numbers are removed, so parties show by ID.
- **WhatsApp buttons:** press "صحّح الرقم" next to a customer, enter your own number, then try them.
- **Everything else** works the same as on the shop's machine.
- **Exception:** re-applying product-name decisions needs the full private data.

## Deliverables
| What | Where |
|---|---|
| Presentation (client-facing) | `delivery/AboSetta_Presentation.pptx` |
| Dashboard guide: every page and button, what it solves | `docs/05_SOLUTIONS.md` |
| Verified problem register (20 problems, each with evidence and a tag) | `docs/03_PROBLEMS.md` |
| n8n workflows (alerts, daily digest, WhatsApp action log) | `automation/README.md` |
| Work log | `PROGRESS.md` |

## How the work went (one file per phase in `docs/`)
| Phase | File |
|---|---|
| 0. Brief and scope | `00_INTAKE.md` |
| 1. Business | `01_BUSINESS.md` |
| 2. Data understanding and trust | `02_DATA.md` |
| 3–4. Problems found, then confirmed by recomputing each one with different code | `03_PROBLEMS.md` |
| 5–6. Solutions and the dashboard | `05_SOLUTIONS.md` |

Every number is tagged:
- **computed:** calculated from the data.
- **scenario:** our assumption.
- **hypothesis:** waiting for the owner to confirm.

## Pipeline (needs the private export in `data/raw/`, which is not in this repo)
1. `scripts/01_extract_work.py`: raw JSON → PII-free tables.
2. `scripts/03_clean.py`: cleaning rules. 47 checks.
3. `scripts/04_match_products.py`: hand-typed item names → products and families, with a review queue.
4. `scripts/02_build_warehouse.py`: SQLite warehouse and KPI views. 17 checks.
5. `scripts/05_analytics.py`: aging, RFM, concentration, stock coverage.
6. `scripts/06_push_alerts.py`: alerts → n8n.
7. `scripts/07_build_dashboard_data.py`: builds the dashboard data. With `PUBLIC=1` it builds the demo with no names or phones.
8. `scripts/08_verify_dashboard.py`: recomputes the headline numbers with independent code (25/25).

To rebuild the dashboard UI: `cd dashboard && npm install && npm run build`. The output is `delivery/dashboard.html`.

The code was written by OpenCode models from the briefs in `opencode_prompts/`. Each script was then reviewed and its numbers verified independently.

## Privacy and limits
- The raw export has names, phones and password hashes. It stays out of Git, and so do the dashboard data files that hold customer names and phones.
- The server has no login and listens on 127.0.0.1 only.
- WhatsApp opens with the message ready, and a person presses Send. Sending with no click needs WhatsApp Cloud API.
- The export's source is not verified, and the file says its names are fictional. Results are a demo until the system owner confirms them.
