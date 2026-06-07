"""
brevo.py — Stage 4: Send personalised cold outreach emails via Brevo (formerly Sendinblue).

Brevo endpoint used:
    POST https://api.brevo.com/v3/smtp/email

Request payload:
    {
        "sender":   { "name": "Your Name", "email": "you@domain.com" },
        "to":       [{ "email": "target@company.com", "name": "Sriharsha Majety" }],
        "subject":  "Quick question about Swiggy",
        "htmlContent": "<p>Hi Sriharsha …</p>",
        "textContent": "Hi Sriharsha …"
    }

Personalisation tokens used:
    {{first_name}}      — contact's first name
    {{company_name}}    — company name from Prospeo
    {{role}}            — contact's job title

Plug in your real key:
    export BREVO_API_KEY="xkeysib-xxxxxxxxxxxx"
"""

import time
import requests

import config
import utils
from config import Contact, EmailPayload
from logger import get_logger

log = get_logger(__name__)

# Brevo free plan: 300 emails/day; paid plans differ.
# Adjust this sleep to stay within your plan's per-minute rate limit.
INTER_EMAIL_SLEEP = 0.5   # seconds between individual sends

# Brevo uses api-key header (not Bearer)
BREVO_AUTH_HEADER = "api-key"


# ─── Email template ──────────────────────────────────────────────────────────

def _build_subject(contact: Contact) -> str:
    """Generates a personalised, concise subject line."""
    return f"Quick question for you, {contact.first_name}"


def _build_html_body(contact: Contact) -> str:
    """
    Generates HTML email body.

    Personalised elements:
    - First name
    - Company name
    - Role (if available)

    Keep it short — 4–6 sentences is the cold-email sweet spot.
    """
    role_line = f" in your role as {contact.title}" if contact.title else ""

    return f"""
<html>
<body style="font-family: Arial, sans-serif; font-size: 15px; color: #222; line-height: 1.6;">

<p>Hi {contact.first_name},</p>

<p>
  I came across {contact.company_name} and was genuinely impressed by what
  you're building{role_line}.
</p>

<p>
  I'm reaching out because we help companies like yours accelerate growth through
  [your value proposition — e.g., AI-powered sales automation / data analytics / etc.].
  We've seen teams at similar companies reduce [pain point] by up to 40%.
</p>

<p>
  Would it make sense to connect for a quick 15-minute call this week?
  I'd love to understand your current priorities and see if there's a fit.
</p>

<p>
  Either way, keep up the great work at {contact.company_name}!
</p>

<p>
  Best,<br>
  <strong>{config.SENDER_NAME}</strong><br>
  {config.SENDER_EMAIL}
</p>

</body>
</html>
""".strip()


def _build_text_body(contact: Contact) -> str:
    """Plain-text fallback (many spam filters prefer emails with both parts)."""
    role_line = f" in your role as {contact.title}" if contact.title else ""
    return (
        f"Hi {contact.first_name},\n\n"
        f"I came across {contact.company_name} and was impressed by what you're building{role_line}.\n\n"
        f"We help companies like yours accelerate growth through [your value proposition]. "
        f"Teams at similar companies have reduced [pain point] by up to 40%.\n\n"
        f"Would it make sense to connect for a 15-minute call this week?\n\n"
        f"Best,\n{config.SENDER_NAME}\n{config.SENDER_EMAIL}"
    )


def build_email_payload(contact: Contact) -> EmailPayload:
    """Constructs a ready-to-send EmailPayload for one contact."""
    return EmailPayload(
        to_email=contact.email,
        to_name=contact.full_name,
        subject=_build_subject(contact),
        html_body=_build_html_body(contact),
        text_body=_build_text_body(contact),
        contact=contact,
    )


# ─── Brevo API client ─────────────────────────────────────────────────────────

class BrevoClient:
    """Wraps the Brevo transactional email (SMTP API) endpoint."""

    BASE_URL = config.BREVO_BASE_URL

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            BREVO_AUTH_HEADER: config.BREVO_API_KEY,
            "Content-Type": "application/json",
            "Accept": "application/json",
        })

    @utils.retry(max_attempts=config.MAX_RETRIES, backoff=config.RETRY_BACKOFF)
    def _post(self, endpoint: str, payload: dict) -> requests.Response:
        url = f"{self.BASE_URL}/{endpoint.lstrip('/')}"
        log.debug(f"[Brevo] POST {url}")
        response = self.session.post(url, json=payload, timeout=config.REQUEST_TIMEOUT)
        utils.handle_rate_limit(response)
        return response

    def send_email(self, payload: EmailPayload) -> bool:
        """
        Sends a single transactional email via Brevo.

        Returns True on success, False on any failure.
        Never raises — partial failures are isolated per contact.
        """
        brevo_payload = {
            "sender": {
                "name":  config.SENDER_NAME,
                "email": config.SENDER_EMAIL,
            },
            "to": [
                {"email": payload.to_email, "name": payload.to_name}
            ],
            "subject":      payload.subject,
            "htmlContent":  payload.html_body,
            "textContent":  payload.text_body,
            # Optional tracking params (Brevo supports these):
            # "tags": ["cold-outreach"],
            # "params": {"company": payload.contact.company_name},
        }

        try:
            response = self._post("smtp/email", brevo_payload)
        except Exception as exc:
            log.error(f"[Brevo] Send failed for {payload.to_email}: {exc}")
            return False

        # ── HTTP error handling ─────────────────────────────────────────────
        if response.status_code == 401:
            log.error("[Brevo] 401 Unauthorized — check BREVO_API_KEY.")
            return False

        if response.status_code == 400:
            log.warning(f"[Brevo] 400 Bad Request for {payload.to_email}: {response.text[:200]}")
            return False

        if not response.ok:
            log.warning(f"[Brevo] HTTP {response.status_code} for {payload.to_email}.")
            return False

        log.info(f"[Brevo] ✓ Email sent → {payload.to_email} ({payload.contact.full_name})")
        return True


# ─── Public stage function ────────────────────────────────────────────────────

def run_brevo_stage(contacts: list[Contact]) -> dict[str, int]:
    """
    Entry point called by main.py.

    Sends personalised emails to all contacts. Returns a results dict:
        { "sent": N, "failed": M }

    Args:
        contacts: Output from Stage 3 (Eazyreach) — contacts with verified emails.
    """
    utils.print_stage_banner("Brevo", f"Sending emails to {len(contacts)} contacts")

    if not contacts:
        log.warning("[Brevo] No contacts to email.")
        return {"sent": 0, "failed": 0}

    client = BrevoClient()
    sent   = 0
    failed = 0

    for idx, contact in enumerate(contacts, start=1):
        payload = build_email_payload(contact)
        log.info(
            f"[Brevo] ({idx}/{len(contacts)}) Sending to {contact.full_name} "
            f"<{contact.email}> @ {contact.company_name}"
        )

        success = client.send_email(payload)
        if success:
            sent += 1
        else:
            failed += 1

        # Brief throttle between sends (be polite to the API)
        if idx < len(contacts):
            time.sleep(INTER_EMAIL_SLEEP)

    log.info(f"[Brevo] Done. Sent: {sent} | Failed: {failed}")
    return {"sent": sent, "failed": failed}
