"""
state.py
--------
Manages persistent state to track which IPOs have already been applied for.
State is stored in a JSON file that is committed back to the repository after
each GitHub Actions run, so history survives across workflow executions.

Schema of applied_ipos.json:
{
    "applied": [
        {
            "share_id": "123",
            "company_name": "XYZ Hydropower Ltd",
            "applied_at": "2025-01-15T10:30:00",
            "status": "SUCCESS"   # or "ALREADY_APPLIED"
        },
        ...
    ]
}
"""

import json
import logging
import os
from datetime import datetime, timezone
from typing import Optional

import config

logger = logging.getLogger(__name__)


def _ensure_state_dir() -> None:
    """Create the state directory if it does not already exist."""
    directory = os.path.dirname(config.STATE_FILE_PATH)
    if directory and not os.path.exists(directory):
        os.makedirs(directory, exist_ok=True)
        logger.info("[state] Created state directory: %s", directory)


def load_state() -> dict:
    """
    Load the current state from the JSON file.
    Returns a dict with an 'applied' list.
    If the file doesn't exist, returns a fresh empty state.
    """
    _ensure_state_dir()

    if not os.path.exists(config.STATE_FILE_PATH):
        logger.info("[state] No state file found. Starting with empty state.")
        return {"applied": []}

    try:
        with open(config.STATE_FILE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            logger.info(
                "[state] Loaded state file with %d applied IPO(s).",
                len(data.get("applied", [])),
            )
            return data
    except (json.JSONDecodeError, OSError) as exc:
        logger.error(
            "[state] Failed to read state file (%s). Resetting to empty state.", exc
        )
        return {"applied": []}


def save_state(state: dict) -> None:
    """Persist the current state dict back to the JSON file."""
    _ensure_state_dir()
    try:
        with open(config.STATE_FILE_PATH, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
        logger.info(
            "[state] State saved. Total applied: %d IPO(s).",
            len(state.get("applied", [])),
        )
    except OSError as exc:
        logger.error("[state] Failed to write state file: %s", exc)


def is_already_applied(state: dict, share_id: str, company_name: str) -> bool:
    """
    Check whether a given IPO (identified by share_id OR company_name) has
    already been applied for in a previous run.

    We check both identifiers to guard against edge cases where the share_id
    changes between scraping attempts for the same company.
    """
    for entry in state.get("applied", []):
        if entry.get("share_id") == share_id or (
            company_name and entry.get("company_name", "").lower() == company_name.lower()
        ):
            logger.info(
                "[state] Skipping '%s' (share_id=%s) — already in state with status '%s'.",
                company_name,
                share_id,
                entry.get("status", "UNKNOWN"),
            )
            return True
    return False


def mark_as_applied(
    state: dict,
    share_id: str,
    company_name: str,
    status: str = "SUCCESS",
) -> dict:
    """
    Add a new entry to the state for a successfully processed IPO.

    Args:
        state:        The current in-memory state dict.
        share_id:     The MeroShare internal share/issue ID.
        company_name: Human-readable company name.
        status:       "SUCCESS", "ALREADY_APPLIED", or "ERROR".

    Returns:
        The updated state dict (caller should persist it with save_state).
    """
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    entry = {
        "share_id": share_id,
        "company_name": company_name,
        "applied_at": timestamp,
        "status": status,
    }
    state.setdefault("applied", []).append(entry)
    logger.info(
        "[state] Marked '%s' (share_id=%s) as %s at %s.",
        company_name,
        share_id,
        status,
        timestamp,
    )
    return state


def get_applied_names(state: dict) -> list[str]:
    """Return a list of company names that have been applied for (for reporting)."""
    return [e.get("company_name", "Unknown") for e in state.get("applied", [])]
