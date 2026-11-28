"""
config.py: loads settings from the .env file.

Every other file imports its settings from here, so all the settings
are read in one place.
"""

import os

from dotenv import load_dotenv

# Read the .env file in this folder and put its values into os.environ.
load_dotenv()


def _required(name):
    """Get a setting that must be present, or stop with a clear error."""
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Missing {name} in .env (see .env.example)")
    return value


# --- Discord ---
DISCORD_TOKEN = _required("DISCORD_TOKEN")
DISCORD_CHANNEL_ID = int(_required("DISCORD_CHANNEL_ID"))
# Not used until milestone 3, so it's optional for now.
DISCORD_USER_ID = os.getenv("DISCORD_USER_ID", "").strip()

# --- Schedule ---
TIMEZONE = os.getenv("TIMEZONE", "America/Chicago")
PLAN_TIME = os.getenv("PLAN_TIME", "07:00")

# --- Calendar ---
# A comma-separated list in .env becomes a Python list of URLs.
# Blank entries are skipped, so a trailing comma is fine.
CALENDAR_ICAL_URLS = [
    url.strip()
    for url in os.getenv("CALENDAR_ICAL_URLS", "").split(",")
    if url.strip()
]

# The Claude and stock settings get loaded here in later milestones.
