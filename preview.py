"""
preview.py: prints the bot's data in the terminal without touching Discord.

Run it with:  python preview.py

Right now it prints your calendar events for the next 14 days. In
milestone 3 it will print the full morning plan instead.
"""

import config
from sources import calendar


def main():
    if not config.CALENDAR_ICAL_URLS:
        print("No CALENDAR_ICAL_URLS in .env, so there's nothing to show.")
        return

    print(f"Reading {len(config.CALENDAR_ICAL_URLS)} calendar feed(s)...\n")
    events = calendar.get_upcoming_events(config.CALENDAR_ICAL_URLS, config.TIMEZONE)

    if not events:
        print("No events in the next 14 days.")
        return

    print("Next 14 days:")
    for event in events:
        # e.g. "Tue Dec 01" plus "11:59 PM", or "all day"
        day = event["start"].strftime("%a %b %d")
        clock = "all day" if event["all_day"] else event["start"].strftime("%I:%M %p")
        print(f"  {day}  {clock:>8}  {event['title']}")


if __name__ == "__main__":
    main()
