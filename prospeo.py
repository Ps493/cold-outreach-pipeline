"""
prospeo.py — Stage 2: Find decision-makers for each company via Prospeo API.

Prospeo endpoint used:
    POST https://api.prospeo.io/v1/domain-search

Request payload:
    {
        "domain": "swiggy.com",
        "limit": 10,
        "seniority": ["c_suite", "vp", "director"],
    }

Response shape (simplified):
    {
        "data": {
            "emails": [
                {
                    "first_name": "Sriharsha",
                    "last_name": "Majety",
                    "title": "CEO & Co-Founder",
                    "linkedin": "https://linkedin.com/in/sriharsha-majety",
                    "email": { "value": "sriharsha@swiggy.in", "status": "valid" }
                },
                ...
            ]
        }
    }

Note: Prospeo may return emails directly for some contacts. If an email is
present and verified, we skip Eazyreach for that contact (saves API credits).

Plug in your real key:
    export PROSPEO_API_KEY="pk-prospeo-xxxxxxxxxxxx"
"""

import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

import config
import utils
from config import Company, Contact
from logger import get_logger

log = get_logger(__name__)

# Prospeo seniority filter values (their API terminology)
PROSPEO_SENIORITY = ["c_suite", "vp", "director", "manager"]

# Max contacts to retrieve per company (to stay within API rate limits)
MAX_CONTACTS_PER_COMPANY = 10

# Max parallel threads for fetching contacts (throttle to avoid rate limits)
MAX_WORKERS = 3


class ProspeoClient:
    """Wraps the Prospeo domain-search endpoint."""

    BASE_URL = config.PROSPEO_BASE_URL

    def __init__(self):
        self.session = utils.build_session(config.PROSPEO_API_KEY)

    @utils.retry(max_attempts=config.MAX_RETRIES, backoff=config.RETRY_BACKOFF)
    def _post(self, endpoint: str, payload: dict) -> requests.Response:
        url = f"{self.BASE_URL}/{endpoint.lstrip('/')}"
        log.debug(f"[Prospeo] POST {url}  payload={payload}")
        response = self.session.post(url, json=payload, timeout=config.REQUEST_TIMEOUT)
        utils.handle_rate_limit(response)
        return response

    def search_domain(self, company: Company) -> list[Contact]:
        """
        Retrieves decision-makers for a single company domain.

        Returns a (possibly empty) list of Contact objects.
        Never raises — errors are logged and an empty list is returned so
        the pipeline continues with other companies.
        """
        log.debug(f"[Prospeo] Searching domain: {company.domain}")

        payload = {
            "domain": company.domain,
            "limit": MAX_CONTACTS_PER_COMPANY,
            "seniority": PROSPEO_SENIORITY,
        }

        try:
            response = self._post("domain-search", payload)
        except Exception as exc:
            log.error(f"[Prospeo] Failed for {company.domain}: {exc}")
            return []

        # ── HTTP error handling ────────────────────────────────────────────
        if response.status_code == 401:
            log.error("[Prospeo] 401 Unauthorized — check PROSPEO_API_KEY.")
            return []

        if response.status_code == 404:
            # Domain not indexed in Prospeo — not an error, just no data
            log.info(f"[Prospeo] No data for {company.domain} (404).")
            return []

        if not response.ok:
            log.warning(f"[Prospeo] HTTP {response.status_code} for {company.domain}: {response.text[:200]}")
            return []

        # ── Parse ─────────────────────────────────────────────────────────
        data = utils.safe_json(response)
        if not data:
            return []

        # Prospeo nests results under data.emails
        raw_contacts: list[dict] = (
            data.get("data", {}).get("emails", [])
            if isinstance(data, dict) else []
        )

        contacts: list[Contact] = []
        for item in raw_contacts:
            first = item.get("first_name", "").strip()
            last  = item.get("last_name", "").strip()
            title = item.get("title", "").strip()

            # Filter to target roles only (belt-and-suspenders beyond API filter)
            if not _is_target_role(title):
                log.debug(f"[Prospeo] Skipping role '{title}' — not a target seniority.")
                continue

            linkedin = item.get("linkedin", "").strip()

            # Prospeo sometimes includes a pre-verified email
            email_obj = item.get("email", {})
            pre_verified_email = ""
            if isinstance(email_obj, dict):
                if email_obj.get("status") in ("valid", "verified"):
                    pre_verified_email = email_obj.get("value", "").strip()

            contacts.append(
                Contact(
                    first_name=first,
                    last_name=last,
                    title=title,
                    company_name=company.name or company.domain,
                    company_domain=company.domain,
                    linkedin_url=linkedin,
                    email=pre_verified_email,   # may be pre-filled
                )
            )

        log.debug(f"[Prospeo] {company.domain} → {len(contacts)} contacts found.")
        return contacts


def _is_target_role(title: str) -> bool:
    """Returns True if the job title matches any configured target role keyword."""
    title_lower = title.lower()
    return any(role.lower() in title_lower for role in config.TARGET_ROLES)


# ─── Public stage function ────────────────────────────────────────────────────

def run_prospeo_stage(companies: list[Company], mock: bool = False) -> list[Contact]:
    """
    Entry point called by main.py.

    Searches Prospeo for decision-makers at each company in parallel
    (MAX_WORKERS threads) to speed up a batch of 10–20 domains.

    Args:
        companies: Output from Stage 1 (Ocean).

    Returns:
        Deduplicated list of Contact objects for Stage 3 (Eazyreach).
    """
    utils.print_stage_banner("Prospeo", f"Searching {len(companies)} companies for decision-makers")

    if not companies:
        log.warning("[Prospeo] No companies to search.")
        return []

    if mock:
        from mock_data import get_mock_contacts
        log.info("[Prospeo] Running in MOCK mode — using simulated decision-maker data.")
        contacts = get_mock_contacts(companies)
        contacts = utils.deduplicate(contacts, key=lambda c: c.linkedin_url)
        log.info(f"[Prospeo] Found {len(contacts)} mock decision-makers.")
        return contacts

    client = ProspeoClient()
    all_contacts: list[Contact] = []

    # ── Parallel fetch ─────────────────────────────────────────────────────
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_map = {
            executor.submit(client.search_domain, company): company
            for company in companies
        }
        for future in as_completed(future_map):
            company = future_map[future]
            try:
                contacts = future.result()
                all_contacts.extend(contacts)
            except Exception as exc:
                # Partial failure: log and continue
                log.error(f"[Prospeo] Unexpected error for {company.domain}: {exc}")

    # ── Deduplication by LinkedIn URL (or name+domain as fallback) ─────────
    unique_contacts = utils.deduplicate(
        all_contacts,
        key=lambda c: c.linkedin_url or f"{c.full_name}@{c.company_domain}",
    )

    log.info(f"[Prospeo] Found {len(unique_contacts)} unique decision-makers.")
    return unique_contacts
