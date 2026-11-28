"""
chat.py: answers your messages in #chat.

reply() is called by bot.py for each message you send there. It:
  1. saves your message in the database (chat memory)
  2. folds older messages into a short running summary when the history
     gets long, so each request stays small and cheap
  3. asks Claude, giving it: the summary, the recent messages, today's
     plan, data/goals.md (with your class notes) and the calendar
  4. saves and returns the answer

Memory math: Claude always sees the summary plus the last 20-30 messages.
Once more than 30 messages pile up after the summary, the oldest ones
(all but the newest 20) get folded into the summary.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import claude
import config
import db
import message
import planner
from sources import calendar

KEEP_RECENT = 20      # messages always sent word for word
SUMMARIZE_AFTER = 30  # fold older messages in once there are more than this

CHAT_PROMPT = """You're Sofia's planning bot, chatting with her in her private Discord. She uses you to figure out what to work on, check what's coming up, and think through school stuff.

Voice: same as her morning plan. Casual, lowercase is fine, short. No emojis. Nothing corporate or cringe, no pep talks. Usually a few lines; longer only if she asks for detail. The point is to make her less anxious, not more.

Use what's below: her plan for today, her goals file (with class notes: grading policies and scores so far), her calendar, and the summary of earlier chats. Don't make up grades, dates or deadlines that aren't there; if you don't know, say so. Never give buy or sell advice about stocks.

You can't change anything yourself. If she wants to add a task, tell her to use /add. To save a quote she can say "add quote: ..." or use /quote."""

SUMMARY_PROMPT = """You keep a running summary of Sofia's chats with her planning bot, so the bot remembers past conversations. Update the summary with the older messages given. Keep what will matter later: decisions she made, things she's worried about, plans, preferences, and anything she asked to be remembered. Drop small talk. Plain text, under 200 words."""


def _transcript(messages):
    """Messages as plain text, for the summary request."""
    return "\n".join(f"{m['role']}: {m['content']}" for m in messages)


def _update_summary_if_needed():
    """Fold the oldest messages into the summary once there are too many."""
    summary, up_to_id = db.get_chat_summary()
    unsummarized = db.get_chat_messages_after(up_to_id)
    if len(unsummarized) <= SUMMARIZE_AFTER:
        return
    to_fold = unsummarized[:-KEEP_RECENT]
    request = (
        f"Current summary:\n{summary or '(none yet)'}\n\n"
        f"Older messages to fold in:\n{_transcript(to_fold)}"
    )
    try:
        new_summary = claude.ask(SUMMARY_PROMPT, [{"role": "user", "content": request}])
        db.save_chat_summary(new_summary.strip(), to_fold[-1]["id"])
    except Exception as error:
        # Not fatal: the messages stay unsummarized and we try again next time.
        print(f"Warning: couldn't update the chat summary: {error}")


def _plan_text(today):
    """Today's plan (with what's checked off) as text."""
    plan, items = db.get_latest_plan(today)
    if plan is None:
        return "(no plan posted yet today)"
    lines = ["Priorities:"]
    for priority in plan["priorities"]:
        lines.append(f"- {priority['title']} ({priority['why']})")
    lines.append("Today's goals:")
    for item in items:
        done = "done" if item["done"] else "not done"
        min_mark = ", minimum" if item["is_min"] else ""
        lines.append(f"- {item['text']} [{done}{min_mark}]")
    return "\n".join(lines)


def _context():
    """Everything Claude should know, as one block of text."""
    now = datetime.now(ZoneInfo(config.TIMEZONE))
    summary, _ = db.get_chat_summary()
    events = calendar.get_upcoming_events(config.CALENDAR_ICAL_URLS, config.TIMEZONE)
    return "\n\n".join([
        f"Right now: {now.strftime('%A, %B %d, %Y, %I:%M %p').lower()}",
        f"Summary of earlier chats:\n{summary or '(none yet)'}",
        f"Today's plan:\n{_plan_text(now.date())}",
        f"Calendar, next 14 days ([repeats] usually means a class):\n{planner.format_events(events)}",
        f"Goals file:\n{message.read_goals_file() or '(no goals file yet)'}",
    ])


def reply(user_text):
    """Answer one message from #chat. Raises if Claude can't be reached."""
    db.add_chat_message("user", user_text)
    _update_summary_if_needed()

    # The messages after the summary, as a conversation for Claude.
    _, up_to_id = db.get_chat_summary()
    recent = db.get_chat_messages_after(up_to_id)[-SUMMARIZE_AFTER:]
    conversation = [{"role": m["role"], "content": m["content"]} for m in recent]
    # Claude's conversations must start with a user message.
    while conversation and conversation[0]["role"] != "user":
        conversation.pop(0)

    system = CHAT_PROMPT + "\n\n" + _context()
    answer = claude.ask(system, conversation).strip()
    db.add_chat_message("assistant", answer)
    return answer
