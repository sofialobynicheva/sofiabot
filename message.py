"""
message.py: builds the morning message.

build_morning_message() collects everything (calendar, goals file, stocks),
asks the planner for today's plan, and returns the Discord message text.
Both /plan in bot.py and preview.py call it, so they always show the
same thing.

The message looks like:
  sat nov 28 · redefined day, monday schedule
  today            <- classes and things due today, from the calendar
  top 3 priorities <- from the planner
  today's goals    <- the 2-3 "minimum" goals are marked (min)
  stocks line, and a heads up line if needed
"""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

import config
import planner
from sources import calendar, stocks


def read_goals_file():
    """Return the text of data/goals.md, or "" if it doesn't exist yet."""
    if not os.path.exists(config.GOALS_FILE):
        return ""
    with open(config.GOALS_FILE, encoding="utf-8") as f:
        return f.read()


def _clock(moment):
    """Format a time like "9:05 am"."""
    return moment.strftime("%I:%M %p").lstrip("0").lower()


def format_message(plan, events, quotes, today, user_id=""):
    """Turn the plan, today's calendar and stock quotes into the message text."""
    lines = []

    # Header. The @mention makes Discord send you a phone notification.
    mention = f"<@{user_id}> " if user_id else ""
    header = f"{today.strftime('%a %b').lower()} {today.day}"
    if plan["day_note"]:
        header += f" · {plan['day_note']}"
    lines.append(f"{mention}**{header}**")

    # Today: straight from the calendar (classes + anything due today).
    lines.append("")
    lines.append("**today**")
    todays_events = [event for event in events if event["start"].date() == today]
    for event in todays_events:
        if event["all_day"]:
            lines.append(event["title"])
        else:
            lines.append(f"{_clock(event['start'])}  {event['title']}")
    if not todays_events:
        lines.append("nothing on the calendar")

    lines.append("")
    lines.append("**top 3 priorities**")
    for number, priority in enumerate(plan["priorities"], start=1):
        why = f" ({priority['why']})" if priority["why"] else ""
        lines.append(f"{number}. {priority['title']}{why}")

    # Today's goals. The "minimum to call today productive" goals are
    # marked "(min)" in place instead of being listed a second time.
    lines.append("")
    lines.append("**today's goals**")
    for number, goal in enumerate(plan["goals"], start=1):
        mark = " (min)" if number in plan["minimum"] else ""
        lines.append(f"- {goal}{mark}")

    # Stocks: price and daily change, plus a note only if Claude found one.
    notes = {note["ticker"]: note["note"] for note in plan["stock_notes"]}
    if quotes:
        lines.append("")
    for quote in quotes:
        sign = "+" if quote["change_pct"] >= 0 else "-"
        line = f"{quote['ticker']} ${quote['price']:.2f} {sign}{abs(quote['change_pct']):.1f}%"
        if quote["ticker"] in notes:
            line += f" · {notes[quote['ticker']]}"
        lines.append(line)

    if plan["heads_up"]:
        lines.append(f"heads up: {plan['heads_up']}")

    if plan["source"] == "fallback":
        lines.append("")
        lines.append("_(claude was unavailable, so this is a simple deadline-sorted plan)_")

    return "\n".join(lines)


def build_morning_message():
    """Collect all the data, make the plan, and return the message text."""
    today = datetime.now(ZoneInfo(config.TIMEZONE)).date()
    events = calendar.get_upcoming_events(config.CALENDAR_ICAL_URLS, config.TIMEZONE)
    goals_text = read_goals_file()
    quotes = stocks.get_quotes(config.STOCKS)
    plan = planner.make_plan(today, events, goals_text, quotes)
    return format_message(plan, events, quotes, today, config.DISCORD_USER_ID)
