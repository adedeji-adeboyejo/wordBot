"""Read .env and check each setting looks right before anything uses it.

A placeholder or a mangled value would otherwise reach Discord or AWS and come back as
a vague 401 or a failed deploy. require() stops at once with the setting's name and
where to copy it from. Values are never printed, so a token can't leak into a terminal.

    from wordbot.envcheck import load_dotenv, require
    load_dotenv()
    token = require("DISCORD_BOT_TOKEN")
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

SNOWFLAKE = re.compile(r"\d{17,20}")  # every Discord ID: 17 to 20 digits
PUBLIC_KEY = re.compile(r"[0-9a-fA-F]{64}")  # an Ed25519 public key in hex
BOT_TOKEN = re.compile(r"[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{20,}")
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")  # one @, and a dot after it
PLACEHOLDER = re.compile(r"paste|[<>\s]", re.IGNORECASE)

PORTAL = "Discord Developer Portal > your app"
DEVELOPER_MODE = "Discord, with Developer Mode on (User Settings > Advanced)"

# name -> (pattern, what it should look like, where to copy it from)
SETTINGS: dict[str, tuple[re.Pattern, str, str]] = {
    "DISCORD_BOT_TOKEN": (
        BOT_TOKEN,
        "three parts joined by dots",
        f"{PORTAL} > Bot > Reset Token",
    ),
    "DISCORD_PUBLIC_KEY": (
        PUBLIC_KEY,
        "64 hex characters",
        f"{PORTAL} > General Information > Public Key",
    ),
    "DISCORD_APPLICATION_ID": (
        SNOWFLAKE,
        "17 to 20 digits",
        f"{PORTAL} > General Information > Application ID",
    ),
    "DISCORD_GUILD_ID": (
        SNOWFLAKE,
        "17 to 20 digits",
        f"{DEVELOPER_MODE}: right-click your server's icon > Copy Server ID",
    ),
    "WORDLE_CHANNEL_ID": (
        SNOWFLAKE,
        "17 to 20 digits",
        f"{DEVELOPER_MODE}: right-click the Wordle channel > Copy Channel ID",
    ),
    "WORDLE_APP_ID": (
        SNOWFLAKE,
        "17 to 20 digits",
        "make_fixtures.py's output (or right-click the Wordle app > Copy User ID)",
    ),
    "ALERT_EMAIL": (
        EMAIL,
        "an email address",
        "the address that should get wordbot's error alerts",
    ),
}


def load_dotenv(path: Path | str = ".env") -> None:
    """Copy KEY=value lines from .env into environment variables (if not already set)."""
    path = Path(path)
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def problem(name: str, value: str | None) -> str | None:
    """What's wrong with a setting's value, or None if it looks right."""
    pattern, expected, where = SETTINGS[name]
    value = (value or "").strip()
    if not value:
        return f"{name} is missing. Copy it from {where} into .env (see .env.example)."
    if PLACEHOLDER.search(value):
        return f"{name} looks like a placeholder. Copy the real value from {where} into .env."
    if not pattern.fullmatch(value):
        return f"{name} doesn't look right: expected {expected}. Copy it again from {where}."
    return None


def require(name: str) -> str:
    """The setting's value. Stops the program with a clear message if it's missing or wrong."""
    value = os.environ.get(name, "")
    message = problem(name, value)
    if message:
        sys.exit(message)
    return value.strip()


def optional(name: str) -> str | None:
    """The setting's value, or None if it isn't set. Stops the program if it's set but wrong."""
    if not os.environ.get(name, "").strip():
        return None
    return require(name)
