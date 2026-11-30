"""
message.py: builds the morning message.

make_today() collects everything (calendar, goals file, stocks, yesterday's
unfinished goals, /add tasks, your recent #chat updates, your transfer
tracker) and asks the planner for today's plan.
format_message() turns that into the Discord message text.
/plan in bot.py and preview.py both use these, so they always match.

The message looks like:
  sat nov 28 · redefined day, monday schedule
  today            <- classes and things due today, from the calendar
  top 3 priorities <- from the planner
  today's goals    <- numbered to match the check-off buttons; the 2-3
                      "minimum" goals are marked (min), done ones crossed out
  questions        <- only if the planner needs something from you
  stocks line, and a heads up line if needed
  the daily quote, at the very end
"""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

import config
import db
import planner
import quotes
import transfer
import updates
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


def goal_line(number, text, is_min, done):
    """
    One line of "today's goals", e.g. "2. 10 chem problems (min)".
    Done goals are crossed out with Discord's ~~strikethrough~~.
    bot.py uses this too, to find and update the line when you click a button.
    """
    shown = f"~~{text}~~" if done else text
    mark = " (min)" if is_min else ""
    return f"{number}. {shown}{mark}"


def replace_goal_line(content, old_line, new_line):
    """
    Swap one line under "today's goals" in a posted message. Only whole
    lines below that header are checked, so a priority line that starts
    the same way (e.g. "1. engr exam (exam wed)") is never touched.
    """
    lines = content.split("\n")
    in_goals = False
    for i, line in enumerate(lines):
        if line == "**today's goals**":
            in_goals = True
        elif in_goals and line == old_line:
            lines[i] = new_line
            break
    return "\n".join(lines)


def format_message(plan, events, stock_quotes, today, user_id="", daily_quote=""):
    """Turn the plan, today's calendar, stock prices and quote into the message text."""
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

    # Today's goals, numbered to match the buttons under the message.
    lines.append("")
    lines.append("**today's goals**")
    for number, goal in enumerate(plan["goals"], start=1):
        lines.append(goal_line(number, goal["text"], number in plan["minimum"], done=False))

    # Things the planner didn't know and didn't want to guess.
    # (.get: plans saved before this feature have no "questions".)
    if plan.get("questions"):
        lines.append("")
        where = " (answer in #chat)" if config.DISCORD_CHAT_CHANNEL_ID else ""
        lines.append(f"**questions for you**{where}")
        for question in plan["questions"]:
            lines.append(f"- {question}")

    # Stocks: price and daily change, plus a note only if Claude found one.
    notes = {note["ticker"]: note["note"] for note in plan["stock_notes"]}
    if stock_quotes:
        lines.append("")
    for quote in stock_quotes:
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

    if daily_quote:
        lines.append("")
        lines.append(daily_quote)

    return "\n".join(lines)


def make_today():
    """
    Collect all the data and make today's plan. Doesn't save anything:
    bot.py saves the plan when it posts it, and preview.py never does.
    """
    today = datetime.now(ZoneInfo(config.TIMEZONE)).date()
    events = calendar.get_upcoming_events(config.CALENDAR_ICAL_URLS, config.TIMEZONE)
    goals_text = read_goals_file()
    stock_quotes = stocks.get_quotes(config.STOCKS)
    rollover = db.get_rollover(today)
    tasks = db.get_open_tasks()
    recent = updates.recent_updates(today)
    transfer_text = transfer.planner_text(today)  # "" if there's no data/transfer/schools.yaml
    plan = planner.make_plan(today, events, goals_text, stock_quotes, rollover, tasks, recent, transfer_text)
    daily_quote = quotes.pick_daily_quote(plan["original_line"])
    return {"today": today, "events": events, "stock_quotes": stock_quotes,
            "plan": plan, "daily_quote": daily_quote}


def build_morning_message():
    """Make today's plan and return just the message text (for preview.py)."""
    data = make_today()
    return format_message(
        data["plan"], data["events"], data["stock_quotes"], data["today"],
        config.DISCORD_USER_ID, data["daily_quote"],
    )
