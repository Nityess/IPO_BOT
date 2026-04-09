"""
main.py
nitesh
-------
Async entry point for the MeroShare IPO automation bot.

Orchestration flow:
  1. Launch a realistic Playwright browser context (anti-WAF measures applied).
  2. Log in to MeroShare.
  3. Fetch all current issues from the ASBA section.
  4. Filter to Ordinary Shares only.
  5. Skip IPOs already recorded in state/applied_ipos.json.
  6. Apply for each new IPO with exponential-backoff retries.
  7. Persist updated state back to the JSON file.
  8. Send a Telegram notification summarising the run.

Run locally:
    python main.py

In GitHub Actions:
    Triggered by .github/workflows/meroshare_bot.yml on a cron schedule.
"""

import asyncio
import logging
import sys
import time
from typing import Optional

from playwright.async_api import async_playwright, Browser, BrowserContext, Page

import config
import scraper
import state as state_module
import notify

# ── Logging Setup ─────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("main")

# ── Share-type filter — only apply for Ordinary Share IPOs ──────────────────
ORDINARY_SHARE_KEYWORDS = ["ordinary"]


def is_ordinary_share(issue: dict) -> bool:
    """
    Return True only for Ordinary-Share IPOs; skip everything else
    (Right Shares, FPOs, Debentures, Mutual Funds, etc.).

    The IPO card has TWO relevant fields:
      - share_type:  'IPO' / 'FPO' / 'Right' / ...
      - share_group: 'Ordinary Shares' / 'Right Share' / 'Promoter Share' / ...
    We require BOTH: type must be IPO and group must contain 'ordinary'.
    """
    share_type  = (issue.get("share_type")  or "").lower()
    share_group = (issue.get("share_group") or "").lower()
    if "ipo" not in share_type:
        return False
    return any(kw in share_group for kw in ORDINARY_SHARE_KEYWORDS)


# ── Exponential-backoff retry wrapper ────────────────────────────────────────
async def apply_with_retry(
    page: Page,
    issue: dict,
    max_retries: int = config.MAX_RETRIES,
    base_delay: float = config.RETRY_BASE_DELAY,
) -> dict:
    """
    Attempt to apply for an IPO up to `max_retries` times.

    Retries are triggered for:
      - Playwright TimeoutError (MeroShare overload during high-traffic)
      - Any 5xx-class response (detected from the page message)

    On permanent failures (ALREADY_APPLIED, INVALID_CRN, INVALID_PIN),
    we stop immediately — retrying won't help.

    Args:
        page:        Active Playwright page on the Current Issue list.
        issue:       IPO descriptor dict from scraper.get_current_issues().
        max_retries: Maximum number of attempts.
        base_delay:  Initial wait in seconds; doubles after each failure.

    Returns:
        The final result dict from scraper.apply_for_ipo().
    """
    permanent_statuses = {"ALREADY_APPLIED", "INVALID_CRN", "INVALID_PIN", "SUCCESS"}
    delay = base_delay

    for attempt in range(1, max_retries + 1):
        logger.info(
            "[main] Attempt %d/%d for '%s'.",
            attempt,
            max_retries,
            issue["company_name"],
        )
        result = await scraper.apply_for_ipo(page, issue)

        if result["status"] in permanent_statuses:
            # Either it worked or there's no point retrying
            return result

        if attempt < max_retries:
            logger.warning(
                "[main] Non-permanent failure (%s). Backing off %.1fs before retry.",
                result["status"],
                delay,
            )
            await asyncio.sleep(delay)
            delay *= 2  # Exponential backoff

    logger.error(
        "[main] All %d attempts exhausted for '%s'. Last status: %s",
        max_retries,
        issue["company_name"],
        result.get("status", "ERROR"),
    )
    return result


# ── Browser context factory ───────────────────────────────────────────────────
async def create_browser_context(playwright) -> tuple[Browser, BrowserContext]:
    """
    Launch Chromium with realistic settings to avoid WAF detection.

    Key anti-fingerprinting measures applied:
      - Custom User-Agent matching a real desktop Chrome version
      - Realistic viewport (1366×768 — most common laptop resolution)
      - locale, timezone, and extra HTTP headers mirroring a real Nepali browser
      - Webdriver automation flag suppressed via launch args
    """
    browser = await playwright.chromium.launch(
        headless=config.HEADLESS,
        args=[
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-blink-features=AutomationControlled",
            "--disable-infobars",
            "--window-size=1366,768",
        ],
    )

    context = await browser.new_context(
        user_agent=config.USER_AGENT,
        viewport=config.VIEWPORT,
        locale="en-US",
        timezone_id="Asia/Kathmandu",
        extra_http_headers={
            "Accept-Language": "en-US,en;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
        # Bypass 'navigator.webdriver' property that WAFs detect
        java_script_enabled=True,
    )

    # Suppress the 'webdriver' property that Playwright normally exposes
    await context.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )

    return browser, context


# ── Main orchestrator ─────────────────────────────────────────────────────────
async def run() -> None:
    """
    Top-level coroutine that drives the entire bot run.
    Collects per-IPO results and top-level errors, then sends a Telegram summary.
    """
    results: list[dict] = []
    run_errors: list[str] = []

    # Load persisted state from the previous run
    current_state = state_module.load_state()

    async with async_playwright() as playwright:
        browser, context = await create_browser_context(playwright)
        page = await context.new_page()

        # Set default timeouts on the page as a safety net
        page.set_default_timeout(scraper.DEFAULT_TIMEOUT)
        page.set_default_navigation_timeout(scraper.NAVIGATION_TIMEOUT)

        try:
            # ── Step 1: Login ─────────────────────────────────────────────────
            try:
                await scraper.login(page)
            except Exception as exc:
                error_msg = f"Login failed: {exc}"
                logger.critical("[main] %s", error_msg)
                run_errors.append(error_msg)
                notify.send_error_alert(error_msg)
                return  # Cannot continue without a valid session

            # ── Step 2: Fetch current issues ──────────────────────────────────
            try:
                all_issues = await scraper.get_current_issues(page)
            except Exception as exc:
                error_msg = f"Failed to fetch current issues: {exc}"
                logger.error("[main] %s", error_msg)
                run_errors.append(error_msg)
                all_issues = []

            if not all_issues:
                logger.info("[main] No current issues returned. Nothing to process.")
                results.append({
                    "company_name": "N/A",
                    "share_id": "N/A",
                    "status": "NO_ISSUES",
                    "message": "No active issues found in MeroShare.",
                })

            # ── Step 3–6: Filter, skip, apply ─────────────────────────────────
            for issue in all_issues:
                company_name = issue["company_name"]
                share_id = issue["share_id"]
                # Filter: Ordinary Share IPOs only
                if not is_ordinary_share(issue):
                    logger.info(
                        "[main] Skipping '%s' — type=%r group=%r is not an Ordinary Share IPO.",
                        company_name,
                        issue.get("share_type"),
                        issue.get("share_group"),
                    )
                    continue

                # State check: skip if we've already applied in a past run
                if state_module.is_already_applied(current_state, share_id, company_name):
                    results.append({
                        "company_name": company_name,
                        "share_id": share_id,
                        "status": "SKIPPED_STATE",
                        "message": "Already in state file from a previous run.",
                    })
                    continue

                # Apply (with retry on transient failures)
                try:
                    result = await apply_with_retry(page, issue)
                except Exception as exc:
                    # Catch any unexpected exception so one IPO can't kill the run
                    error_msg = f"Unexpected error for '{company_name}': {exc}"
                    logger.exception("[main] %s", error_msg)
                    result = {
                        "company_name": company_name,
                        "share_id": share_id,
                        "status": "ERROR",
                        "message": str(exc),
                    }
                    run_errors.append(error_msg)

                results.append(result)

                # Persist state for successful or duplicate applications
                if result["status"] in {"SUCCESS", "ALREADY_APPLIED"}:
                    current_state = state_module.mark_as_applied(
                        current_state,
                        share_id=share_id,
                        company_name=company_name,
                        status=result["status"],
                    )
                    state_module.save_state(current_state)

                # Brief pause between applications to be a polite HTTP client
                await asyncio.sleep(2)

        finally:
            # Always close the browser, even if an exception occurred above
            await context.close()
            await browser.close()
            logger.info("[main] Browser closed.")

    # ── Step 7: Send email notification ───────────────────────────────────────
    # Always send an email so the user knows what happened, even if all IPOs
    # were already applied or there are none available.
    if results or run_errors:
        logger.info("[main] Sending email notification...")
        notify.send_notification(results, run_errors)
    else:
        logger.info("[main] No results at all. Skipping email.")

    # ── Print final summary to stdout (visible in GitHub Actions logs) ────────
    logger.info("[main] --- Run complete -----------------------------------")
    for r in results:
        logger.info(
            "[main]   %-20s  %s  %s",
            r.get("status", "?"),
            r.get("company_name", "?"),
            r.get("message", ""),
        )
    if run_errors:
        logger.warning("[main] Run-level errors: %s", run_errors)
    logger.info("[main] -----------------------------------------------------")


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        logger.info("[main] Interrupted by user.")
    except Exception as critical_exc:
        logger.critical("[main] Unhandled critical error: %s", critical_exc, exc_info=True)
        # Attempt a last-resort alert even if notify module itself fails
        try:
            notify.send_error_alert(str(critical_exc))
        except Exception:
            pass
        sys.exit(1)
