"""
ocean.py — Stage 1: Discover similar companies via Ocean.io API.

Ocean.io endpoint used:
    POST https://api.ocean.io/v1/similar-companies

Request payload:
    {
        "domain": "zomato.com",
        "limit": 20
    }

Response shape (simplified):
    {
        "companies": [
            {
                "domain": "swiggy.com",
                "name":   "Swiggy",
                "country": "IN"
            },
            ...
        ]
    }

Plug in your real key:
    export OCEAN_API_KEY="sk-ocean-xxxxxxxxxxxx"
"""

import requests

import config
import utils
from config import Company
from logger import get_logger

log = get_logger(__name__)


class OceanClient:
    """
    Wraps the Ocean.io similar-companies endpoint.

    The API uses an X-API-Key header for authentication (not Bearer).
    """

    BASE_URL = config.OCEAN_BASE_URL

    def __init__(self):
        # Ocean.io uses X-API-Key instead of Authorization: Bearer
        self.session = requests.Session()
        self.session.headers.update({
            "X-API-Key": config.OCEAN_API_KEY,
            "Content-Type": "application/json",
            "Accept": "application/json",
        })

    @utils.retry(max_attempts=config.MAX_RETRIES, backoff=config.RETRY_BACKOFF)
    def _post(self, endpoint: str, payload: dict) -> requests.Response:
        """Low-level POST with retry decorator applied."""
        url = f"{self.BASE_URL}/{endpoint.lstrip('/')}"
        log.debug(f"[Ocean] POST {url}  payload={payload}")
        response = self.session.post(url, json=payload, timeout=config.REQUEST_TIMEOUT)
        utils.handle_rate_limit(response)
        return response

    def find_similar_companies(self, domain: str, limit: int = config.OCEAN_MAX_SIMILAR) -> list[Company]:
        """
        Calls Ocean.io to discover companies similar to `domain`.

        Returns a deduplicated list of Company objects.
        Partial failures (bad status, empty response) return [] so the
        pipeline can continue gracefully.
        """
        log.info(f"[Ocean] Searching for companies similar to: {domain}")

        payload = {
            "domain": domain,
            "limit": limit,
        }

        try:
            response = self._post("similar-companies", payload)
        except Exception as exc:
            log.error(f"[Ocean] Request failed after retries: {exc}")
            return []

        # ── Validate HTTP status ───────────────────────────────────────────
        if response.status_code == 401:
            log.error("[Ocean] 401 Unauthorized — check OCEAN_API_KEY.")
            return []

        if response.status_code == 422:
            log.warning(f"[Ocean] 422 Unprocessable — bad payload? {response.text[:300]}")
            return []

        if not response.ok:
            log.error(f"[Ocean] HTTP {response.status_code}: {response.text[:300]}")
            return []

        # ── Parse response ─────────────────────────────────────────────────
        data = utils.safe_json(response)
        if not data:
            log.warning("[Ocean] Empty or invalid JSON response.")
            return []

        raw_companies: list[dict] = data.get("companies", [])
        if not raw_companies:
            log.warning("[Ocean] API returned 0 similar companies.")
            return []

        # ── Build Company objects ──────────────────────────────────────────
        companies: list[Company] = []
        for item in raw_companies:
            d = item.get("domain", "").strip()
            if not d:
                continue  # skip entries with no domain
            companies.append(
                Company(
                    domain=d,
                    name=item.get("name", "").strip(),
                    country=item.get("country", "").strip(),
                )
            )

        # ── Deduplication ──────────────────────────────────────────────────
        companies = utils.deduplicate(companies, key=lambda c: c.domain)

        log.info(f"[Ocean] Found {len(companies)} unique similar companies.")
        return companies


# ─── Public stage function ────────────────────────────────────────────────────

def run_ocean_stage(seed_domain: str, mock: bool = False) -> list[Company]:
    """
    Entry point called by main.py.

    Args:
        seed_domain: The input domain provided by the user (e.g. "zomato.com")

    Returns:
        List of Company objects to pass into Stage 2 (Prospeo).
    """
    utils.print_stage_banner("Ocean", f"Discovering companies similar to '{seed_domain}'")

    if mock:
        from mock_data import get_mock_companies
        log.info("[Ocean] Running in MOCK mode — using simulated company data.")
        companies = get_mock_companies(seed_domain)
        log.info(f"[Ocean] Found {len(companies)} mock companies.")
        return companies

    client = OceanClient()
    companies = client.find_similar_companies(seed_domain)

    if not companies:
        log.warning("[Ocean] No companies discovered. Pipeline may produce no results.")
    else:
        for c in companies:
            log.debug(f"  → {c.domain}  ({c.name}, {c.country})")

    return companies
