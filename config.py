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
# When the Sunday check-in is posted in #chat.
CHECKIN_TIME = os.getenv("CHECKIN_TIME", "").strip() or "18:00"

# --- Calendar ---
# A comma-separated list in .env becomes a Python list of URLs.
# Blank entries are skipped, so a trailing comma is fine.
CALENDAR_ICAL_URLS = [
    url.strip()
    for url in os.getenv("CALENDAR_ICAL_URLS", "").split(",")
    if url.strip()
]

# --- Claude planner ---
# Optional: without a key, the bot uses the simple no-AI plan instead.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "").strip() or "claude-sonnet-5-5"

# --- Stocks ---
STOCKS = [
    ticker.strip().upper()
    for ticker in os.getenv("STOCKS", "NVDA").split(",")
    if ticker.strip()
]

# --- Private goals file (gitignored, you write it yourself) ---
GOALS_FILE = "data/goals.md"

# --- Your reference files: syllabi, study guides, etc. (gitignored) ---
CONTEXT_DIR = "data/context"
# Things you tell the bot to remember ("remember: ..." or /remember).
# It's inside the context folder, so the planner and chat always read it.
NOTES_FILE = "data/context/notes.md"

# --- Your quote list (gitignored) ---
QUOTES_FILE = "data/quotes.md"

# --- Your updates from #chat: scores, progress, how you feel (gitignored) ---
UPDATES_FILE = "data/updates.md"

# --- Database (gitignored): plans, goal check-offs, /add tasks, chat ---
DB_FILE = "data/sofiabot.db"

# --- #chat channel (optional: chat is off until this is set) ---
_chat_channel = os.getenv("DISCORD_CHAT_CHANNEL_ID", "").strip()
DISCORD_CHAT_CHANNEL_ID = int(_chat_channel) if _chat_channel else None

# --- #transfer channel (milestone 7, optional: off until this is set) ---
_transfer_channel = os.getenv("DISCORD_TRANSFER_CHANNEL_ID", "").strip()
DISCORD_TRANSFER_CHANNEL_ID = int(_transfer_channel) if _transfer_channel else None

# --- Transfer tracker (gitignored): schools, checklists, rec letters ---
TRANSFER_DIR = "data/transfer"
SCHOOLS_FILE = "data/transfer/schools.yaml"
# #transfer reads only the context files whose name contains this, so it
# gets your transfer doc without every syllabus. Case doesn't matter.
TRANSFER_DOC_MATCH = "transfer"
