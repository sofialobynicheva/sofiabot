"""
reminders.py: reminders like "remind me at 9pm to do packback".

How a reminder gets set:
  - In #chat, Claude reads your message and fills in a "reminder" field
    (see chat.py). /remind asks Claude to read just the "when" part.
  - Claude gives back either a number of minutes ("in 30 min" -> 30) or a
    Chicago date and time ("tomorrow at 2" -> 2026-11-29T14:00). The code
    below does the actual time math, so Claude never has to add up times.
  - The confirmation ("ok, 9:00 pm tonight: do packback") is built from
    the time that was actually saved, so you can catch a misread.

Reminders are stored in SQLite (db.py), so they survive restarts. bot.py
checks every 30 seconds and pings you when one is due; if the bot was
off at that time, it sends it as soon as it's back and says it's late.
"""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import claude
import config
import db

# A reminder sent more than this long after its time is marked "late".
LATE_AFTER = timedelta(minutes=2)
# Don't accept reminders further out than this (probably a misread).
MAX_AHEAD = timedelta(days=366)

# The shape Claude fills in for a reminder (used by chat.py and /remind).
REMINDER_FIELDS = {
    "type": "object",
    "properties": {
        "what": {"type": "string"},        # "do packback"; "" = no reminder
        "in_minutes": {"type": "integer"},  # for "in 30 min"; 0 if not relative
        "at": {"type": "string"},          # "2026-11-28T21:00" Chicago time; "" if relative
    },
    "required": ["what", "in_minutes", "at"],
    "additionalProperties": False,
}

# How Claude should fill in REMINDER_FIELDS. Shared by chat and /remind.
TIME_RULES = """For a reminder, fill in:
- what: the thing to do, short and in her words ("do packback", "switch laundry").
- For a relative time ("in 30 min", "in 2 hours"): in_minutes = the number of minutes, at = "".
- For a clock time or day ("at 9pm", "tomorrow at 2", "monday 8am"): at = the date and time in Chicago time as YYYY-MM-DDTHH:MM, in_minutes = 0.
Use "right now" to work out dates. If she leaves out am/pm, pick the next time that makes sense for a student ("at 2" means 2 pm, "at 9" means 9 pm unless it's clearly morning). A time today that has already passed with no day given means the next one (e.g. tonight or tomorrow)."""


def _tz():
    return ZoneInfo(config.TIMEZONE)


def now_local():
    """The current time in your timezone."""
    return datetime.now(_tz())


def resolve_time(in_minutes, at, now=None):
    """
    Turn Claude's answer into the exact moment the reminder is due.
    Raises ValueError with a short reason if the time doesn't make sense.
    """
    now = now or now_local()
    if in_minutes and in_minutes > 0:
        due = now + timedelta(minutes=in_minutes)
    elif at:
        try:
            due = datetime.fromisoformat(at)
        except ValueError:
            raise ValueError(f"couldn't read the time '{at}'")
        # Claude gives Chicago time without an offset; attach the timezone.
        due = due.replace(tzinfo=_tz()) if due.tzinfo is None else due.astimezone(_tz())
    else:
        raise ValueError("no time given")
    if due <= now - timedelta(minutes=1):
        raise ValueError(f"that's in the past ({format_when(due, now)})")
    if due > now + MAX_AHEAD:
        raise ValueError(f"that's more than a year away ({format_when(due, now)})")
    return due


def format_when(due, now=None):
    """
    A friendly time like "9:00 pm tonight", "2:00 pm tomorrow",
    "8:00 am mon" or "9:00 am thu dec 17".
    """
    now = now or now_local()
    due = due.astimezone(_tz())
    clock = due.strftime("%I:%M %p").lstrip("0").lower()
    days = (due.date() - now.date()).days
    if days == 0:
        return f"{clock} tonight" if due.hour >= 17 else f"{clock} today"
    if days == 1:
        return f"{clock} tomorrow"
    if days == -1:
        return f"{clock} yesterday"
    if 1 < days < 7:
        return f"{clock} {due.strftime('%a').lower()}"
    return f"{clock} {due.strftime('%a %b').lower()} {due.day}"


def create(what, due):
    """Save a reminder. Returns the confirmation text to show."""
    what = " ".join(what.split())
    db.add_reminder(what, due)
    return f"ok, {format_when(due)}: {what}"


PARSE_PROMPT = """You read the time for a reminder. She typed when she wants to be reminded; turn it into the fields given.

""" + TIME_RULES + """

If you can't tell what time she means, set in_minutes = 0 and at = "". Put the reminder text you're given into what, unchanged."""


def create_from_text(when_text, what):
    """
    For /remind: ask Claude what time `when_text` means, then save it.
    Returns the confirmation text. Raises ValueError if the time can't be
    understood, or another error if Claude can't be reached.
    """
    now = now_local()
    live = f"Right now (Chicago time): {now.strftime('%A, %B %d, %Y, %I:%M %p').lower()}"
    request = f"when: {when_text}\nwhat: {what}"
    answer = json.loads(claude.ask(
        PARSE_PROMPT, [{"role": "user", "content": request}],
        json_schema=REMINDER_FIELDS, live=live,
    ))
    due = resolve_time(answer["in_minutes"], answer["at"], now)
    return create(what, due)


def due_message(reminder, now=None):
    """The ping text for a due reminder, saying so if it's late."""
    now = now or now_local()
    due = datetime.fromisoformat(reminder["due_at"])
    if now - due > LATE_AFTER:
        return f"reminder (late, was due {format_when(due, now)}, the bot was offline): {reminder['text']}"
    return f"reminder: {reminder['text']}"
