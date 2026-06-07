"""
main.py — Entry point for the Cold Outreach Pipeline.

Usage:
    python main.py zomato.com
    python main.py --domain zomato.com
    python main.py --domain zomato.com --dry-run     # skips email sending

Pipeline stages:
    1. Ocean     → find similar company domains
    2. Prospeo   → find decision-makers + LinkedIn URLs
    3. Eazyreach → resolve LinkedIn URLs → verified work emails
    4. Brevo     → send personalised outreach emails (after user confirmation)
"""

import sys
import argparse
from datetime import datetime

from logger import get_logger
import config
import utils
from ocean      import run_ocean_stage
from prospeo    import run_prospeo_stage
from eazyreach  import run_eazyreach_stage
from brevo      import run_brevo_stage

log = get_logger(__name__)


# ─── CLI argument parsing ─────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="cold-outreach",
        description="Fully automated cold outreach pipeline powered by Ocean, Prospeo, Eazyreach, and Brevo.",
    )
    parser.add_argument(
        "domain",
        nargs="?",
        help="Seed company domain (e.g. zomato.com)",
    )
    parser.add_argument(
        "--domain",
        dest="domain_flag",
        metavar="DOMAIN",
        help="Alternative flag form: --domain zomato.com",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Run all stages but skip actual email sending.",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        default=False,
        help="Mock Ocean.io (Stage 1) and EazyReach (Stage 3) with realistic fake data.",
    )
    return parser.parse_args()


# ─── Startup validation ───────────────────────────────────────────────────────

def validate_config() -> list[str]:
    """
    Checks for placeholder API keys and returns a list of warning messages.
    Pipeline will still run, but real API calls will fail without valid keys.
    """
    warnings = []
    placeholders = {
        "OCEAN_API_KEY":     config.OCEAN_API_KEY,
        "PROSPEO_API_KEY":   config.PROSPEO_API_KEY,
        "EAZYREACH_API_KEY": config.EAZYREACH_API_KEY,
        "BREVO_API_KEY":     config.BREVO_API_KEY,
    }
    for name, value in placeholders.items():
        if "PLACEHOLDER" in value or not value:
            warnings.append(f"  ⚠  {name} is not set (still using placeholder).")
    return warnings


# ─── Safety checkpoint ────────────────────────────────────────────────────────

def confirm_send(companies_count: int, contacts_count: int, emails_count: int) -> bool:
    """
    Displays a summary and prompts the user to confirm before sending emails.
    Returns True if the user types 'yes', False otherwise.
    """
    print("\n" + "═" * 50)
    print("  ⚡  READY TO SEND — PLEASE CONFIRM")
    print("═" * 50)
    print(f"  Companies discovered   : {companies_count}")
    print(f"  Decision-makers found  : {contacts_count}")
    print(f"  Emails ready to send   : {emails_count}")
    print("═" * 50)
    print("\n  Review the contacts above before proceeding.\n")

    try:
        answer = input("  Do you want to proceed? (yes/no): ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\n  Aborted by user.")
        return False

    return answer == "yes"


# ─── Pipeline orchestrator ────────────────────────────────────────────────────

def run_pipeline(seed_domain: str, dry_run: bool = False, mock: bool = False) -> None:
    """
    Executes the 4-stage cold outreach pipeline end-to-end.

    Each stage's output is automatically passed as input to the next stage.
    Partial failures are handled per-stage; the pipeline never hard-crashes.
    """
    start_time = datetime.now()
    log.info(f"Pipeline started at {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    log.info(f"Seed domain: {seed_domain}  |  Dry-run: {dry_run}  |  Mock: {mock}")

    # ── Stage 1: Ocean ────────────────────────────────────────────────────
    companies = run_ocean_stage(seed_domain, mock=mock)
    if not companies:
        log.error("Pipeline aborted: Stage 1 (Ocean) returned no companies.")
        sys.exit(1)

    # ── Stage 2: Prospeo ──────────────────────────────────────────────────
    contacts = run_prospeo_stage(companies, mock=mock)
    if not contacts:
        log.error("Pipeline aborted: Stage 2 (Prospeo) returned no contacts.")
        sys.exit(1)

    # ── Stage 3: Eazyreach ────────────────────────────────────────────────
    enriched_contacts = run_eazyreach_stage(contacts, mock=mock)
    if not enriched_contacts:
        log.error("Pipeline aborted: Stage 3 (Eazyreach) resolved no emails.")
        sys.exit(1)

    # ── Safety checkpoint ─────────────────────────────────────────────────
    if dry_run:
        print("\n  [DRY RUN] Skipping email send. All stages completed successfully.")
        utils.print_summary_table([
            ("Seed domain",          seed_domain),
            ("Companies found",      len(companies)),
            ("Decision-makers found",len(contacts)),
            ("Verified emails",      len(enriched_contacts)),
            ("Emails sent",          "— (dry run)"),
        ])
        return

    # Show checkpoint and ask user
    proceed = confirm_send(
        companies_count=len(companies),
        contacts_count=len(contacts),
        emails_count=len(enriched_contacts),
    )

    if not proceed:
        log.info("User chose not to send emails. Pipeline exiting safely.")
        print("\n  Emails NOT sent. Goodbye.")
        return

    # ── Stage 4: Brevo ────────────────────────────────────────────────────
    results = run_brevo_stage(enriched_contacts)

    # ── Final summary ─────────────────────────────────────────────────────
    elapsed = (datetime.now() - start_time).seconds
    utils.print_summary_table([
        ("Seed domain",           seed_domain),
        ("Companies found",       len(companies)),
        ("Decision-makers found", len(contacts)),
        ("Verified emails",       len(enriched_contacts)),
        ("Emails sent ✓",         results.get("sent", 0)),
        ("Emails failed ✗",       results.get("failed", 0)),
        ("Total time (seconds)",  elapsed),
    ])

    log.info("Pipeline completed successfully.")


# ─── Entry point ──────────────────────────────────────────────────────────────

def main() -> None:
    args = parse_args()

    # Resolve domain from positional arg or --domain flag
    seed_domain = args.domain or args.domain_flag
    if not seed_domain:
        print("\n  Error: Please provide a company domain.")
        print("  Usage:  python main.py zomato.com")
        print("          python main.py --domain zomato.com --dry-run\n")
        sys.exit(1)

    # Strip protocol if user accidentally includes it
    seed_domain = (
        seed_domain
        .replace("https://", "")
        .replace("http://", "")
        .rstrip("/")
        .lower()
    )

    # Warn about placeholder API keys (but don't block)
    warnings = validate_config()
    if warnings:
        print("\n" + "─" * 60)
        print("  ⚠  API KEY WARNINGS (pipeline will run but API calls may fail):")
        for w in warnings:
            print(w)
        print("  Set real keys in your environment or .env file.")
        print("─" * 60 + "\n")

    run_pipeline(seed_domain=seed_domain, dry_run=args.dry_run, mock=args.mock)


if __name__ == "__main__":
    main()
