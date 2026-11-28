"""
updates.py: your updates from #chat (data/updates.md).

When you tell the bot something like "chem exam 2 was an 85", "finished
ch 11" or "i'm sick today, go easy", chat.py saves it here as one dated
line:
    - 2026-11-28: chem exam 2: 85
The planner reads the recent ones when it makes the next plan, and chat
reads them too. You can also edit the file by hand.
"""

import os
from datetime import date, timedelta

import config

RECENT_DAYS = 14  # how far back the planner and chat look


def add_update(text, today):
    """Append one dated update. Returns the line that was saved."""
    text = " ".join(text.split())  # keep it on one line
    line = f"- {today.isoformat()}: {text}"
    os.makedirs(os.path.dirname(config.UPDATES_FILE), exist_ok=True)
    with open(config.UPDATES_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    return line


def recent_updates(today, days=RECENT_DAYS):
    """
    The updates from the last `days` days, oldest first, as text lines.
    Lines that don't look like "- YYYY-MM-DD: ..." (e.g. notes you typed
    by hand) are kept too, since there's no date to filter them by.
    """
    if not os.path.exists(config.UPDATES_FILE):
        return []
    cutoff = today - timedelta(days=days)
    kept = []
    with open(config.UPDATES_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                day = date.fromisoformat(line.lstrip("- ")[:10])
            except ValueError:
                kept.append(line)  # no date: keep it
                continue
            if day >= cutoff:
                kept.append(line)
    return kept
