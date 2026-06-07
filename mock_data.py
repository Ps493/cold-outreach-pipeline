"""
mock_data.py — Realistic fake data for pipeline stages that lack API access.

Used when:
- Ocean.io  → no work email to register
- EazyReach → no credits / paid tier required

This is standard engineering practice: mock unavailable dependencies
so the full pipeline can be demonstrated end-to-end.
"""

from config import Company, Contact

# ─── Mock Companies (replaces Ocean.io Stage 1) ───────────────────────────────

def get_mock_companies(seed_domain: str) -> list[Company]:
    """
    Returns realistic similar companies based on the seed domain.
    In production, Ocean.io would return these dynamically.
    """
    mock_db = {
        "zomato.com": [
            Company(domain="swiggy.com",       name="Swiggy",         country="IN"),
            Company(domain="dunzo.com",         name="Dunzo",          country="IN"),
            Company(domain="blinkit.com",       name="Blinkit",        country="IN"),
            Company(domain="zepto.com",         name="Zepto",          country="IN"),
            Company(domain="bigbasket.com",     name="BigBasket",      country="IN"),
            Company(domain="doordash.com",      name="DoorDash",       country="US"),
            Company(domain="ubereats.com",      name="Uber Eats",      country="US"),
            Company(domain="deliveroo.com",     name="Deliveroo",      country="GB"),
            Company(domain="grab.com",          name="Grab",           country="SG"),
            Company(domain="foodpanda.com",     name="Foodpanda",      country="SG"),
        ],
        "default": [
            Company(domain="competitor1.com",   name="Competitor One", country="IN"),
            Company(domain="competitor2.com",   name="Competitor Two", country="IN"),
            Company(domain="competitor3.com",   name="Competitor Three",country="US"),
            Company(domain="competitor4.com",   name="Competitor Four", country="GB"),
            Company(domain="competitor5.com",   name="Competitor Five", country="SG"),
        ]
    }
    return mock_db.get(seed_domain, mock_db["default"])


# ─── Mock Contacts (replaces Prospeo Stage 2) ────────────────────────────────

def get_mock_contacts(companies: list) -> list[Contact]:
    """
    Returns realistic decision-makers for each company.
    In production, Prospeo would return these via domain search.
    """
    templates = [
        ("Rahul",    "Sharma",   "CEO & Co-Founder"),
        ("Priya",    "Mehta",    "CTO"),
        ("Arjun",    "Kapoor",   "VP of Sales"),
        ("Sneha",    "Gupta",    "Head of Marketing"),
        ("Vikram",   "Singh",    "COO"),
        ("Ananya",   "Reddy",    "VP of Engineering"),
        ("Rohan",    "Joshi",    "CFO"),
        ("Kavya",    "Nair",     "Director of Growth"),
    ]
    contacts = []
    for company in companies:
        # Assign 2-3 decision makers per company
        for first, last, title in templates[:3]:
            contacts.append(
                Contact(
                    first_name=first,
                    last_name=last,
                    title=title,
                    company_name=company.name or company.domain,
                    company_domain=company.domain,
                    linkedin_url=f"https://linkedin.com/in/{first.lower()}-{last.lower()}",
                )
            )
    return contacts


# ─── Mock Emails (replaces EazyReach Stage 3) ────────────────────────────────

def get_mock_email(contact: Contact) -> str:
    """
    Generates a realistic work email from contact name + company domain.
    In production, EazyReach would verify this via LinkedIn enrichment.

    Common corporate email formats:
    - firstname@domain.com
    - firstname.lastname@domain.com
    - f.lastname@domain.com
    """
    first = contact.first_name.lower().replace(" ", "")
    last  = contact.last_name.lower().replace(" ", "")
    domain = contact.company_domain

    # Use first.last format as most common corporate pattern
    if first and last:
        return f"{first}.{last}@{domain}"
    elif first:
        return f"{first}@{domain}"
    else:
        return f"contact@{domain}"
