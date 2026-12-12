# Automation (n8n)

Instance: https://no1.app.n8n.cloud  (project: personal)

| Workflow | ID | Trigger | What it does |
|---|---|---|---|
| Abo Setta - Alerts Intake | `2YsXTZGTMXpA8jIz` | POST `/webhook/abosetta-alerts` | validates payload (400 on bad input), upserts into data table `abosetta_alerts` keyed `as_of|type|subject` (reruns do not duplicate), 500 on storage error |
| Abo Setta - Daily Digest | `tizrAJ1SMApW9URi` | schedule 08:00 | builds an Arabic digest of the latest `as_of` (ignores test rows before 2020) into `abosetta_digests`; no sending, no LLM |

Producer: `python scripts/06_push_alerts.py outputs data/clean` with env `N8N_ALERTS_URL` (add `--dry-run` to only write `outputs/alerts_payload.json`).
Daily run on Windows: Task Scheduler -> run 03_clean, 04_match, 05_analytics, 06_push in order.

Known limits (honest): the webhook is unauthenticated (anyone with the URL can post alerts); no delivery channel (email/Telegram/WhatsApp) is configured because the client has not chosen one; test rows with as_of 2000-01-01 exist in `abosetta_alerts` (data tables have no delete via our tools) and are ignored by the digest.
