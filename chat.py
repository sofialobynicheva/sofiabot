"""
chat.py: answers your messages in #chat.

reply() is called by bot.py for each message you send there. It:
  1. saves your message in the database (chat memory)
  2. folds older messages into a short running summary when the history
     gets long, so each request stays small and cheap
  3. asks Claude, giving it: the summary, the recent messages, today's
     plan, your recent updates, data/goals.md (with your class notes)
     and the calendar
  4. if your message was an update ("chem exam 2 was an 85"), saves it
     to data/updates.md so the planner sees it tomorrow
  5. saves and returns the answer

Memory math: Claude always sees the summary plus the last 20-30 messages.
Once more than 30 messages pile up after the summary, the oldest ones
(all but the newest 20) get folded into the summary.
"""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import claude
import config
import db
import message
import planner
import updates
from sources import calendar

KEEP_RECENT = 20      # messages always sent word for word
SUMMARIZE_AFTER = 30  # fold older messages in once there are more than this

CHAT_PROMPT = """You're Sofia's planning bot, chatting with her in her private Discord. She uses you to figure out what to work on, check what's coming up, and think through school stuff.

Voice: same as her morning plan. Casual, lowercase is fine, short. No emojis. Nothing corporate or cringe, no pep talks. Usually a few lines; longer only if she asks for detail. The point is to make her less anxious, not more.

Use what's below: her plan for today, her goals file (with class notes: grading policies and scores so far), her calendar, and the summary of earlier chats. Don't make up grades, dates or deadlines that aren't there; if you don't know, say so. Never give buy or sell advice about stocks.

Updates: if her message reports something the planner should know, put it in "update" as one short line in her words, with the class or item named. Examples: "chem exam 2: 85", "finished pols ch 11", "sick today, wants an easy day", "engr lab moved to fri". That covers scores and grades, finished work, how she's feeling or her energy, and changes to her schedule or deadlines. Questions, venting with nothing to record, and small talk are not updates: use "". When you save an update, the bot adds its own line showing exactly what was saved, so never say you saved or noted it in "reply" (no "got it, saved", "noted", "logged that"). Just respond naturally (for a score, a quick take on what it means for the class is nice).

Otherwise you can't change anything yourself. If she wants to add a task, tell her to use /add. To save a quote she can say "add quote: ..." or use /quote."""

# Chat replies come back as JSON in this shape.
REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "update": {"type": "string"},  # "" if the message wasn't an update
    },
    "required": ["reply", "update"],
    "additionalProperties": False,
}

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
        "Her recent updates:\n" + ("\n".join(updates.recent_updates(now.date())) or "(none)"),
        f"Calendar, next 14 days ([repeats] usually means a class):\n{planner.format_events(events)}",
        f"Goals file:\n{message.read_goals_file() or '(no goals file yet)'}",
    ])


def reply(user_text):
    """
    Answer one message from #chat. Returns (answer, saved update line or None).
    Raises if Claude can't be reached.
    """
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
    result = json.loads(claude.ask(system, conversation, json_schema=REPLY_SCHEMA))
    answer = result["reply"].strip()

    saved = None
    if result["update"].strip():
        today = datetime.now(ZoneInfo(config.TIMEZONE)).date()
        saved = updates.add_update(result["update"], today)

    db.add_chat_message("assistant", answer)
    return answer, saved
