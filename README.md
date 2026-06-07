# Cold Outreach Pipeline

A fully automated, production-grade cold outreach CLI tool that takes a single company domain and executes a 4-stage pipeline: discover → prospect → enrich → send.

---

## Architecture

```
main.py          ← single entry point; orchestrates all stages
config.py        ← API keys, endpoints, shared dataclasses
logger.py        ← colored console + file logging
utils.py         ← retry decorator, dedup, HTTP session factory
ocean.py         ← Stage 1: find similar companies (Ocean.io)
prospeo.py       ← Stage 2: find decision-makers (Prospeo)
eazyreach.py     ← Stage 3: LinkedIn URL → verified email (Eazyreach)
brevo.py         ← Stage 4: send personalised emails (Brevo)
```

---

## Setup

### 1. Clone / download the project

```bash
cd cold_outreach_pipeline
```

### 2. Create a virtual environment (recommended)

```bash
python -m venv .venv
source .venv/bin/activate      # macOS/Linux
.venv\Scripts\activate         # Windows
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure API keys

Copy the example env file and fill in your real keys:

```bash
cp .env.example .env
```

Then edit `.env`:

```
OCEAN_API_KEY=sk-ocean-xxxxxxxxxxxx
PROSPEO_API_KEY=pk-prospeo-xxxxxxxxxxxx
EAZYREACH_API_KEY=er-xxxxxxxxxxxx
BREVO_API_KEY=xkeysib-xxxxxxxxxxxx

SENDER_NAME=Your Name
SENDER_EMAIL=you@yourdomain.com
```

> **Where to get each key:**
> - **Ocean.io** → https://ocean.io → Sign up → API section in dashboard
> - **Prospeo**  → https://prospeo.io → Account → API Keys
> - **Eazyreach**→ https://eazyreach.io → Settings → Developer → API Key
> - **Brevo**    → https://app.brevo.com → Settings → API Keys → Generate

---

## Running the Pipeline

### Standard run (with confirmation before sending)

```bash
python main.py zomato.com
```

### Using the --domain flag

```bash
python main.py --domain zomato.com
```

### Dry run (all stages, no emails sent)

```bash
python main.py zomato.com --dry-run
```

Use `--dry-run` to verify the pipeline is working and see how many contacts would be emailed — without spending email credits.

---

## Pipeline Flow

```
[Input] zomato.com
    │
    ▼
[Stage 1 — Ocean.io]
    Find up to 20 companies similar to zomato.com
    Output: list of Company objects (domain, name, country)
    │
    ▼
[Stage 2 — Prospeo]
    For each company: search for C-level / VP / Director decision-makers
    Output: list of Contact objects (name, title, LinkedIn URL)
    Runs in parallel (3 threads) to speed up batch lookups
    │
    ▼
[Stage 3 — Eazyreach]
    For each contact with a LinkedIn URL: resolve verified work email
    Contacts that Prospeo already returned an email for are skipped (saves credits)
    Output: contacts with verified email field populated
    │
    ▼
[Safety Checkpoint]
    Shows: companies found / contacts found / emails ready
    Asks:  "Do you want to proceed? (yes/no)"
    │
    ▼ (only if confirmed)
[Stage 4 — Brevo]
    Sends personalised email to each contact
    Throttled to respect Brevo rate limits
    Output: sent / failed counts
    │
    ▼
[Summary Table + outreach.log]
```

---

## Sample Output

```
──────────────────────────────────────────────────────────
  [OCEAN]  Discovering companies similar to 'zomato.com'
──────────────────────────────────────────────────────────
10:14:02  INFO      [Ocean] Found 18 unique similar companies.

──────────────────────────────────────────────────────────
  [PROSPEO]  Searching 18 companies for decision-makers
──────────────────────────────────────────────────────────
10:14:09  INFO      [Prospeo] Found 44 unique decision-makers.

──────────────────────────────────────────────────────────
  [EAZYREACH]  Resolving emails for 44 contacts
──────────────────────────────────────────────────────────
10:14:31  INFO      [Eazyreach] Resolved 31 emails. Skipped 13.

══════════════════════════════════════════
  ⚡  READY TO SEND — PLEASE CONFIRM
══════════════════════════════════════════
  Companies discovered   : 18
  Decision-makers found  : 44
  Emails ready to send   : 31
══════════════════════════════════════════

  Do you want to proceed? (yes/no): yes

──────────────────────────────────────────────────────────
  [BREVO]  Sending emails to 31 contacts
──────────────────────────────────────────────────────────
10:14:35  INFO      [Brevo] ✓ Email sent → ceo@swiggy.in (Sriharsha Majety)
...

════════════════════════════════════════
  PIPELINE SUMMARY
════════════════════════════════════════
  Seed domain                  zomato.com
  Companies found              18
  Decision-makers found        44
  Verified emails              31
  Emails sent ✓                30
  Emails failed ✗              1
  Total time (seconds)         87
════════════════════════════════════════
```

---

## Error Handling

| Scenario | Behaviour |
|---|---|
| API key missing / invalid | Warning logged; stage returns empty list |
| HTTP 429 Rate Limit | Reads `Retry-After` header; sleeps then retries |
| HTTP 5xx Server Error | Exponential back-off retry (up to 3 attempts) |
| Network timeout | Retry with back-off; pipeline continues |
| Contact has no LinkedIn URL | Skipped in Eazyreach; removed from send list |
| Email not verified | Contact excluded from Brevo stage |
| One company fails in Prospeo | Other companies still processed (parallel isolation) |
| User types "no" at checkpoint | Pipeline exits safely; no emails sent |

---

## Customisation

### Change target seniority

Edit `config.py`:
```python
TARGET_ROLES = ["CEO", "CTO", "VP", "Head of", "Director"]
```

### Change email template

Edit `brevo.py` → `_build_html_body()` and `_build_text_body()`.

### Change number of similar companies

Edit `config.py`:
```python
OCEAN_MAX_SIMILAR = 20   # increase/decrease
```

### Adjust retry behaviour

```python
MAX_RETRIES    = 3
RETRY_BACKOFF  = 2.0   # seconds; doubles each attempt
```

---

## Suggestions for Production Improvements

1. **Persist results to a database (SQLite/Postgres)** — so you can resume a failed run without re-fetching from scratch.
2. **Add a CSV export** — dump enriched contacts before sending, for manual review.
3. **Unsubscribe / suppression list** — check a local list of opt-outs before each send.
4. **Webhook from Brevo** — track opens, clicks, and replies back into your DB.
5. **Scheduling** — wrap in a cron job or Celery task to run daily.
6. **Async I/O** — replace ThreadPoolExecutor with asyncio + httpx for even faster parallel fetches.
7. **A/B subject line testing** — randomly assign one of two subject templates; track which performs better.
8. **CRM integration** — push enriched contacts into HubSpot / Salesforce after send.

---

## Files Reference

| File | Purpose |
|---|---|
| `main.py` | CLI entry point + pipeline orchestrator |
| `config.py` | API keys, endpoints, dataclasses, constants |
| `logger.py` | Coloured console + file logging |
| `utils.py` | Retry decorator, HTTP session, dedup, helpers |
| `ocean.py` | Stage 1 — Ocean.io similar company search |
| `prospeo.py` | Stage 2 — Prospeo domain + people search |
| `eazyreach.py` | Stage 3 — Eazyreach LinkedIn email enrichment |
| `brevo.py` | Stage 4 — Brevo transactional email sender |
| `requirements.txt` | Python dependencies |
| `.env.example` | API key template (copy to `.env`) |
| `outreach.log` | Auto-generated run log (full DEBUG level) |
