"""
eazyreach.py — Stage 3: Resolve LinkedIn URLs → verified work emails via Eazyreach.

Eazyreach endpoint used:
    POST https://api.eazyreach.io/v1/enrich/linkedin

Request payload:
    {
        "linkedin_url": "https://linkedin.com/in/sriharsha-majety"
    }

Response shape (simplified):
    {
        "status": "success",
        "data": {
            "email": "sriharsha@swiggy.in",
            "email_status": "verified",
            "first_name": "Sriharsha",
            "last_name": "Majety"
        }
    }

Workflow:
- Contacts that already have an email from Prospeo → skip (saves credits)
- Contacts with no LinkedIn URL → skip (no way to enrich)
- Batch enrichment with per-contact error isolation

Plug in your real key:
    export EAZYREACH_API_KEY="er-xxxxxxxxxxxx"
"""

import time
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

import config
import utils
from config import Contact
from logger import get_logger

log = get_logger(__name__)

# Accepted email status values from Eazyreach
VALID_STATUSES = {"verified", "valid", "deliverable"}

# Throttle: max parallel enrichment requests
MAX_WORKERS = 3

# Short sleep between batches to respect rate limits (seconds)
INTER_BATCH_SLEEP = 1.0


class EazyreachClient:
    """Wraps the Eazyreach LinkedIn enrichment endpoint."""

    BASE_URL = config.EAZYREACH_BASE_URL

    def __init__(self):
        self.session = utils.build_session(config.EAZYREACH_API_KEY)

    @utils.retry(max_attempts=config.MAX_RETRIES, backoff=config.RETRY_BACKOFF)
    def _post(self, endpoint: str, payload: dict) -> requests.Response:
        url = f"{self.BASE_URL}/{endpoint.lstrip('/')}"
        log.debug(f"[Eazyreach] POST {url}  payload={payload}")
        response = self.session.post(url, json=payload, timeout=config.REQUEST_TIMEOUT)
        utils.handle_rate_limit(response)
        return response

    def enrich_contact(self, contact: Contact) -> Contact:
        """
        Attempts to resolve a verified work email for `contact` via LinkedIn URL.

        - If a valid email is returned, it is set on contact.email in-place.
        - If enrichment fails, contact.email remains "" (excluded from sending).
        - The original Contact object is always returned (never raises).
        """
        if not contact.linkedin_url:
            log.debug(f"[Eazyreach] Skipping {contact.full_name} — no LinkedIn URL.")
            return contact

        log.debug(f"[Eazyreach] Enriching: {contact.full_name} ({contact.linkedin_url})")

        payload = {"linkedin_url": contact.linkedin_url}

        try:
            response = self._post("enrich/linkedin", payload)
        except Exception as exc:
            log.warning(f"[Eazyreach] Request failed for {contact.full_name}: {exc}")
            return contact

        # ── HTTP errors ────────────────────────────────────────────────────
        if response.status_code == 401:
            log.error("[Eazyreach] 401 Unauthorized — check EAZYREACH_API_KEY.")
            return contact

        if response.status_code == 404:
            log.info(f"[Eazyreach] No data found for {contact.linkedin_url}.")
            return contact

        if not response.ok:
            log.warning(f"[Eazyreach] HTTP {response.status_code} for {contact.full_name}.")
            return contact

        # ── Parse ─────────────────────────────────────────────────────────
        data = utils.safe_json(response)
        if not data or not isinstance(data, dict):
            return contact

        status = data.get("status", "")
        if status != "success":
            log.info(f"[Eazyreach] Non-success status '{status}' for {contact.full_name}.")
            return contact

        inner = data.get("data", {})
        email        = inner.get("email", "").strip()
        email_status = inner.get("email_status", "").lower()

        if email and email_status in VALID_STATUSES:
            log.debug(f"[Eazyreach] ✓ {contact.full_name} → {email} ({email_status})")
            contact.email = email
        else:
            log.info(
                f"[Eazyreach] Email for {contact.full_name} invalid/unverified "
                f"(status={email_status!r}). Skipping."
            )

        return contact


# ─── Public stage function ────────────────────────────────────────────────────

def run_eazyreach_stage(contacts: list[Contact], mock: bool = False) -> list[Contact]:
    """
    Entry point called by main.py.

    Enriches contacts that are missing a verified email.
    Returns only contacts that have a valid email after enrichment.

    Args:
        contacts: Output from Stage 2 (Prospeo).

    Returns:
        Filtered list of Contact objects (email field populated) for Stage 4 (Brevo).
    """
    utils.print_stage_banner("Eazyreach", f"Resolving emails for {len(contacts)} contacts")

    if not contacts:
        log.warning("[Eazyreach] No contacts to enrich.")
        return []

    if mock:
        from mock_data import get_mock_email
        log.info("[Eazyreach] Running in MOCK mode — generating emails from name + domain.")
        for contact in contacts:
            if not contact.email:
                contact.email = get_mock_email(contact)
        log.info(f"[Eazyreach] Resolved {len(contacts)} emails (mock).")
        return contacts

    client = EazyreachClient()

    # Split: contacts that already have email vs those that need enrichment
    already_have_email = [c for c in contacts if c.email]
    need_enrichment    = [c for c in contacts if not c.email]

    log.info(
        f"[Eazyreach] Already have email: {len(already_have_email)} | "
        f"Need enrichment: {len(need_enrichment)}"
    )

    enriched: list[Contact] = list(already_have_email)

    if need_enrichment:
        # ── Process in batches with parallel threads ────────────────────────
        batch_size = MAX_WORKERS * 2   # process 6 at a time, wait, repeat
        for batch in utils.chunk(need_enrichment, batch_size):
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                future_map = {
                    executor.submit(client.enrich_contact, contact): contact
                    for contact in batch
                }
                for future in as_completed(future_map):
                    try:
                        result = future.result()
                        enriched.append(result)
                    except Exception as exc:
                        log.error(f"[Eazyreach] Unexpected error: {exc}")

            # Brief pause between batches to be a good API citizen
            time.sleep(INTER_BATCH_SLEEP)

    # ── Filter to contacts with a verified email ───────────────────────────
    resolved = [c for c in enriched if c.email]
    skipped  = len(enriched) - len(resolved)

    log.info(
        f"[Eazyreach] Resolved {len(resolved)} emails. "
        f"Skipped {skipped} (no valid email found)."
    )

    return resolved
