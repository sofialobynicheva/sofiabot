"""
sources/calendar.py: reads events from your iCal feeds.

An iCal feed is a URL that returns a .ics text file listing calendar
events. Google Calendar and Canvas both provide one. This file:
  1. downloads each feed (fetch_feed)
  2. pulls out the events in a date range (parse_events)
  3. merges every feed into one sorted list (get_upcoming_events)

Each event is a plain dict:
  {"title": "Chem final", "start": <datetime in your timezone>,
   "all_day": True, "recurring": False}
"""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import icalendar
import recurring_ical_events
import requests


def fetch_feed(url):
    """Download one feed and return its .ics text."""
    # Some feeds (Canvas often does this) are given as webcal://, which is
    # just https:// with a different name.
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    response = requests.get(url, timeout=20)
    response.raise_for_status()  # turns HTTP errors (404, 500...) into exceptions
    return response.text


def _to_local_datetime(value, tz):
    """
    iCal dates come in three shapes. Turn all of them into a datetime
    in your timezone so they can be compared and sorted.
    Returns (datetime, all_day).
    """
    if isinstance(value, datetime):
        if value.tzinfo is None:
            # No timezone given ("floating" time): assume it's yours.
            return value.replace(tzinfo=tz), False
        # Has a timezone (often UTC): convert it to yours.
        return value.astimezone(tz), False
    # A plain date means an all-day event. Treat it as starting at midnight.
    return datetime.combine(value, time.min, tzinfo=tz), True


def parse_events(ics_text, start, end, tz):
    """Return the events in one .ics file that start between start and end."""
    cal = icalendar.Calendar.from_ical(ics_text)
    # Remember which events repeat (have an RRULE). Repeating events are
    # usually classes; one-off events are usually deadlines and exams.
    # The expanded copies below lose their RRULE, but keep their UID (ID).
    repeating_ids = {
        str(component.get("UID"))
        for component in cal.walk("VEVENT")
        if "RRULE" in component
    }
    events = []
    # recurring_ical_events expands repeating events ("every Tuesday") into
    # one entry per date in the range. One-off events come through as-is.
    for component in recurring_ical_events.of(cal).between(start, end):
        dtstart = component.get("DTSTART")
        if dtstart is None:
            continue
        when, all_day = _to_local_datetime(dtstart.dt, tz)
        # between() also returns multi-day events that began before today.
        # Only keep events that start inside the range.
        if start <= when < end:
            events.append({
                "title": str(component.get("SUMMARY", "(no title)")),
                "start": when,
                "all_day": all_day,
                "recurring": str(component.get("UID")) in repeating_ids,
            })
    return events


def get_upcoming_events(urls, timezone, days=14, days_back=0):
    """
    Get all events from today through the next `days` days, from every feed,
    sorted by time. days_back also includes that many past days (the Sunday
    check-in uses it to see last week's exams). If a feed fails to download
    or parse, it's skipped with a warning so the other feeds still work.
    """
    tz = ZoneInfo(timezone)
    # Start at midnight today (in your timezone, even if the computer is set
    # to another one) so today's earlier events still count.
    today = datetime.now(tz).date()
    midnight = datetime.combine(today, time.min, tzinfo=tz)
    start = midnight - timedelta(days=days_back)
    end = midnight + timedelta(days=days)

    events = []
    for number, url in enumerate(urls, start=1):
        try:
            ics_text = fetch_feed(url)
            events.extend(parse_events(ics_text, start, end, tz))
        except Exception as error:
            # Print the feed's number, never its URL: the URL is a secret.
            print(f"Warning: calendar feed #{number} failed: {error}")

    events.sort(key=lambda event: event["start"])
    return events
