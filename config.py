"""
config.py — Centralised configuration and API key management.

All credentials are loaded from environment variables so that NO secrets
are ever hard-coded.  A .env file (loaded via python-dotenv) is supported
for local development.

How to set keys
---------------
Option A – export in your shell before running:
    export OCEAN_API_KEY="your_key_here"
    export PROSPEO_API_KEY="your_key_here"
    export EAZYREACH_API_KEY="your_key_here"
    export BREVO_API_KEY="your_key_here"

Option B – create a .env file in the project root (never commit this):
    OCEAN_API_KEY=your_key_here
    PROSPEO_API_KEY=your_key_here
    EAZYREACH_API_KEY=your_key_here
    BREVO_API_KEY=your_key_here
"""

import os
from dataclasses import dataclass, field

# python-dotenv loads .env → os.environ (no-op if file absent)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv optional; keys must be set in environment directly


# ─── API endpoints ────────────────────────────────────────────────────────────

OCEAN_BASE_URL       = "https://api.ocean.io/v1"
PROSPEO_BASE_URL     = "https://api.prospeo.io/v1"
EAZYREACH_BASE_URL   = "https://api.eazyreach.io/v1"
BREVO_BASE_URL       = "https://api.brevo.com/v3"


# ─── Credentials (read from environment) ─────────────────────────────────────

OCEAN_API_KEY      = os.getenv("OCEAN_API_KEY", "PLACEHOLDER_OCEAN_KEY")
PROSPEO_API_KEY    = os.getenv("PROSPEO_API_KEY", "PLACEHOLDER_PROSPEO_KEY")
EAZYREACH_API_KEY  = os.getenv("EAZYREACH_API_KEY", "PLACEHOLDER_EAZYREACH_KEY")
BREVO_API_KEY      = os.getenv("BREVO_API_KEY", "PLACEHOLDER_BREVO_KEY")


# ─── Pipeline behaviour ───────────────────────────────────────────────────────

# Maximum similar companies to request from Ocean.io
OCEAN_MAX_SIMILAR: int = 20

# Roles to target when fetching decision-makers from Prospeo
TARGET_ROLES: list[str] = [
    "CEO", "CTO", "COO", "CFO", "CMO", "CRO",
    "VP", "Vice President",
    "Head of", "Director",
    "Founder", "Co-Founder",
]

# HTTP request timeout (seconds) for all external API calls
REQUEST_TIMEOUT: int = 30

# Retry configuration (used by utils.retry_request)
MAX_RETRIES: int     = 3
RETRY_BACKOFF: float = 2.0   # seconds; doubles with each attempt (exponential)

# Sender identity used in Brevo outreach emails
SENDER_NAME  = os.getenv("SENDER_NAME",  "Your Name")
SENDER_EMAIL = os.getenv("SENDER_EMAIL", "you@yourdomain.com")


# ─── Dataclasses (shared data models across stages) ──────────────────────────

@dataclass
class Company:
    """Represents a company discovered by Ocean.io."""
    domain:  str
    name:    str = ""
    country: str = ""

    def __post_init__(self):
        # Normalise domain: strip protocol / trailing slash
        self.domain = (
            self.domain
            .replace("https://", "")
            .replace("http://", "")
            .rstrip("/")
            .lower()
        )

    def __hash__(self):
        return hash(self.domain)

    def __eq__(self, other):
        return isinstance(other, Company) and self.domain == other.domain


@dataclass
class Contact:
    """Represents a decision-maker discovered by Prospeo."""
    first_name:    str
    last_name:     str
    title:         str
    company_name:  str
    company_domain: str
    linkedin_url:  str = ""
    email:         str = ""

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def __hash__(self):
        return hash(self.linkedin_url or f"{self.full_name}@{self.company_domain}")

    def __eq__(self, other):
        return isinstance(other, Contact) and hash(self) == hash(other)


@dataclass
class EmailPayload:
    """Ready-to-send email constructed for one contact."""
    to_email:   str
    to_name:    str
    subject:    str
    html_body:  str
    text_body:  str
    contact:    Contact = field(repr=False)
