"""
config.py
---------
Loads all credentials and settings from environment variables.
For local development, put values in a .env file.
In GitHub Actions, add them as repository Secrets.

NEVER hardcode credentials here.
"""

import os
from dotenv import load_dotenv

load_dotenv()


def _require(key: str) -> str:
    """Fetch a required env var — raises clearly if missing."""
    value = os.environ.get(key)
    if not value:
        raise EnvironmentError(
            f"[config] Required variable '{key}' is not set. "
            f"Add it to your .env file (local) or GitHub Actions secrets (CI)."
        )
    return value


def _optional(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


# ── MeroShare Credentials ────────────────────────────────────────────────────
DP_ID           : str = _require("DP_ID")
# "USERNAME" collides with the Windows built-in env var (the Windows login
# name). load_dotenv() does NOT override existing system vars by default,
# so os.environ.get("USERNAME") returns the Windows user instead of the
# .env value. Accept both MEROSHARE_USERNAME (preferred) and USERNAME (CI).
USERNAME        : str = os.environ.get("MEROSHARE_USERNAME") or _require("USERNAME")
PASSWORD        : str = _require("PASSWORD")
CRN_NUMBER      : str = _require("CRN_NUMBER")
TRANSACTION_PIN : str = _require("TRANSACTION_PIN")
APPLIED_KITTA   : str = _require("APPLIED_KITTA")

# ── Email Notification ───────────────────────────────────────────────────────
# The Gmail address you send FROM (must match the App Password account)
SENDER_EMAIL    : str = _require("SENDER_EMAIL")

# Gmail App Password — NOT your Gmail login password.
# Get it at: myaccount.google.com → Security → App passwords
SENDER_APP_PASS : str = _require("SENDER_APP_PASS")

# The address to receive notifications (can be any email)
RECEIVER_EMAIL  : str = _require("RECEIVER_EMAIL")

# ── Browser Settings ─────────────────────────────────────────────────────────
HEADLESS    : bool = _optional("HEADLESS", "true").lower() == "true"
MEROSHARE_URL = "https://meroshare.cdsc.com.np"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
VIEWPORT = {"width": 1366, "height": 768}

# ── Retry Settings ───────────────────────────────────────────────────────────
MAX_RETRIES      : int   = 3
RETRY_BASE_DELAY : float = 5.0

# ── State File ───────────────────────────────────────────────────────────────
STATE_FILE_PATH : str = "state/applied_ipos.json"
