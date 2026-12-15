# Automation (n8n)

Instance: https://no1.app.n8n.cloud  (project: personal)

| Workflow | ID | Trigger | What it does |
|---|---|---|---|
| Abo Setta - Alerts Intake | `2YsXTZGTMXpA8jIz` | POST `/webhook/abosetta-alerts` | validates the alerts payload (400 on bad input) and upserts into data table `abosetta_alerts` keyed `as_of|type|subject`, so reruns do not duplicate |
| Abo Setta - Daily Digest | `tizrAJ1SMApW9URi` | schedule 08:00, or POST `/webhook/abosetta-digest-now` (dashboard button) | builds an Arabic digest of the latest alerts into `abosetta_digests` and returns it; the dashboard shows it and offers "send on WhatsApp" |
| Abo Setta - Action Requests | `br5V5gMXiopWL4Q0` | POST `/webhook/abosetta-actions` | logs every customer message the dashboard opens on WhatsApp (collection reminder, credit hold / release, cross-sell offer) into `abosetta_actions`: type, message text, who, when. Phone numbers are never sent to n8n |

Producer for alerts: `python scripts/06_push_alerts.py outputs data/clean --url <N8N_BASE>abosetta-alerts` (add `--dry-run` to only write `outputs/alerts_payload.json`). The dashboard's "send alerts" button runs the same command.

Known limits:
- The webhooks have no authentication; anyone with the URL can post.
- WhatsApp opens with the message ready (wa.me link), and a person presses Send. Sending with no click needs a WhatsApp Cloud API (Meta business) account.
- Test rows exist in `abosetta_alerts` (as_of 2000-01-01, ignored by the digest) and in `abosetta_actions` (note "اختبار Claude").
