"""
chat.py: answers your messages in #chat.

reply() is called by bot.py for each message you send there. It:
  1. saves your message in the database (chat memory)
  2. folds older messages into a short running summary when the history
     gets long, so each request stays small and cheap
  3. asks Claude, giving it: the summary, the recent messages, today's
     plan (with check-offs and its questions), your recent updates, your
     reference files in data/context/, data/goals.md (with your class
     notes) and the calendar
  4. if your message was an update ("chem exam 2 was an 85"), saves it
     to data/updates.md so the planner sees it tomorrow; if you asked for a
     reminder ("remind me at 9pm to do packback"), sets it (reminders.py)
  5. saves and returns the answer

weekly_checkin() writes the Sunday evening check-in that bot.py posts.

Memory math: Claude always sees the summary plus the last 20-30 messages.
Once more than 30 messages pile up after the summary, the oldest ones
(all but the newest 20) get folded into the summary.
"""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import claude
import config
import context
import db
import message
import planner
import reminders
import updates
from sources import calendar

KEEP_RECENT = 20      # messages always sent word for word
SUMMARIZE_AFTER = 30  # fold older messages in once there are more than this

CHAT_PROMPT = """You're Sofia's planning bot, chatting with her in her private Discord. She uses you to figure out what to work on, check what's coming up, and think through school stuff.

Voice: same as her morning plan. Casual, lowercase is fine, short. No emojis. Nothing corporate or cringe, no pep talks. Usually a few lines; longer only if she asks for detail. The point is to make her less anxious, not more.

Use what's below: her plan for today (with what she's checked off), her recent updates, her reference files (syllabi, study guides, exam topic lists, her transfer doc), her goals file (with class notes: grading policies and scores so far), her calendar, and the summary of earlier chats. Never give buy or sell advice about stocks.

Don't guess. Only use resources and facts that appear in that material. Never invent a practice exam, problem set, chapter, exam topic, grade, date or number. Don't assume progress she hasn't reported either: no "the problems you got stuck on" for something she hasn't started. If you don't know something she needs (which problems to do, what's on an exam), say so and ask her; her answer will be saved as an update. Suggestions have to be specific enough that she knows exactly what to open: "redo quiz 6 problems" only if you know what quiz 6 covered or where its problems are.

notes.md in her reference files is things she explicitly asked you to remember, with dates. Treat it as true and current unless a newer update says otherwise.

If this morning's plan had questions for her and she's answering them, save the answer as an update ("chem exam 3: ch 9-12").

Updates: if her message reports something the planner should know, put it in "update" as one short line in her words, with the class or item named. Examples: "chem exam 2: 85", "finished pols ch 11", "sick today, wants an easy day", "engr lab moved to fri". That covers scores and grades, finished work, how she's feeling or her energy, and changes to her schedule or deadlines. Questions, venting with nothing to record, and small talk are not updates: use "". When you save an update, the bot adds its own line showing exactly what was saved, so never say you saved or noted it in "reply" (no "got it, saved", "noted", "logged that"). Just respond naturally (for a score, a quick take on what it means for the class is nice).

Reminders: if she asks to be reminded of something ("remind me at 9pm to do packback", "remind me in 30 min to switch laundry"), fill in "reminder". Otherwise leave reminder.what as "" (and in_minutes 0, at ""). """ + reminders.TIME_RULES + """
The bot shows her its own confirmation with the exact time it saved, so don't repeat the time in "reply"; "reply" can be "" or a few words.

Otherwise you can't change anything yourself. If she wants to add a task, tell her to use /add. To save a quote she can say "add quote: ..." or use /quote. To save something permanently (word for word, never forgotten), she can start a message with "remember:" or use /remember, and see everything saved with /notes. /reminders shows her upcoming reminders and lets her cancel one."""

# Chat replies come back as JSON in this shape.
REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "update": {"type": "string"},  # "" if the message wasn't an update
        "reminder": reminders.REMINDER_FIELDS,  # what = "" if no reminder
    },
    "required": ["reply", "update", "reminder"],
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
    if plan.get("questions"):
        lines.append("Questions the plan asked her (she may answer them here):")
        for question in plan["questions"]:
            lines.append(f"- {question}")
    return "\n".join(lines)


def _context(days_back=0):
    """
    Everything that changes from message to message, as one block of text.
    (Your reference files are sent separately, so they can be cached.)
    days_back also shows that many past days of the calendar.
    """
    now = datetime.now(ZoneInfo(config.TIMEZONE))
    summary, _ = db.get_chat_summary()
    events = calendar.get_upcoming_events(
        config.CALENDAR_ICAL_URLS, config.TIMEZONE, days_back=days_back
    )
    calendar_label = f"past {days_back} days and next 14" if days_back else "next 14 days"
    return "\n\n".join([
        f"Right now (chicago time): {now.strftime('%A, %B %d, %Y, %I:%M %p').lower()}",
        f"Summary of earlier chats:\n{summary or '(none yet)'}",
        f"Today's plan:\n{_plan_text(now.date())}",
        "Her recent updates:\n" + ("\n".join(updates.recent_updates(now.date())) or "(none)"),
        f"Calendar, {calendar_label} ([repeats] usually means a class):\n{planner.format_events(events)}",
        f"Goals file:\n{message.read_goals_file() or '(no goals file yet)'}",
    ])


def reply(user_text):
    """
    Answer one message from #chat. Returns a dict:
      "answer":   Claude's reply text (may be "" when it only set a reminder)
      "update":   the update line saved to data/updates.md, or None
      "reminder": the reminder confirmation ("ok, 9:00 pm tonight: ..."),
                  a short "couldn't set that reminder" message, or None
    Raises if Claude can't be reached.
    """
    db.add_chat_message("user", user_text)
    _update_summary_if_needed()

    # The messages after the summary, as a conversation for Claude.
    _, up_to_id = db.get_chat_summary()
    recent = db.get_chat_messages_after(up_to_id)[-SUMMARIZE_AFTER:]
    conversation = [{"role": m["role"], "content": m["content"]} for m in recent]
    # Claude's conversations must start with a user message. If the oldest
    # one is the bot's (e.g. the Sunday check-in), add a placeholder before
    # it instead of dropping it, so her answer keeps its context.
    if conversation and conversation[0]["role"] != "user":
        conversation.insert(0, {"role": "user", "content": "(continuing our chat)"})

    result = json.loads(claude.ask(
        CHAT_PROMPT,
        conversation,
        json_schema=REPLY_SCHEMA,
        reference=context.read_context(),  # cached: syllabi, study guides, etc.
        live=_context(),
    ))
    answer = result["reply"].strip()

    saved = None
    if result["update"].strip():
        today = datetime.now(ZoneInfo(config.TIMEZONE)).date()
        saved = updates.add_update(result["update"], today)

    reminder_line = None
    wanted = result["reminder"]
    if wanted["what"].strip():
        try:
            due = reminders.resolve_time(wanted["in_minutes"], wanted["at"])
            reminder_line = reminders.create(wanted["what"], due)
        except ValueError as problem:
            reminder_line = f"couldn't set that reminder: {problem}. try again with a clearer time, or use /remind"

    # Remember the confirmation too, so later messages know a reminder was set.
    remembered = "\n".join(part for part in [answer, reminder_line] if part)
    db.add_chat_message("assistant", remembered or "(ok)")
    return {"answer": answer, "update": saved, "reminder": reminder_line}


# --- Sunday check-in ---

CHECKIN_PROMPT = """It's Sunday evening. Write Sofia's weekly check-in for #chat, in the same voice as always: casual, lowercase is fine, short, no emojis, no pep talk.

Ask her for three things, in a few short lines:
1. new grades or scores. Name the specific exams, quizzes or assignments from the past week on her calendar that have no score in her updates yet.
2. exams or big deadlines coming up that aren't on her calendar or in her notes yet.
3. anything that changed: a moved deadline, a dropped class, a new plan.
Only name items that really appear in her calendar, notes, updates or reference files. If there's nothing specific to name, ask generally. Keep the whole thing under about 8 lines. Plain text."""

# Used if Claude can't be reached, so the check-in still goes out.
CHECKIN_FALLBACK = """sunday check-in:
- any new grades or scores this week?
- any exams or big deadlines coming up that i don't know about?
- anything that changed (moved deadlines, new plans)?"""


def weekly_checkin():
    """
    Write the Sunday check-in and save it in the chat history, so your
    answers in #chat make sense to the bot. Returns the text to post.
    """
    try:
        text = claude.ask(
            CHECKIN_PROMPT,
            [{"role": "user", "content": "(write this week's check-in)"}],
            reference=context.read_context(),
            live=_context(days_back=7),  # also show last week's calendar
        ).strip()
    except Exception as error:
        print(f"Warning: check-in fell back to the fixed text: {error}")
        text = CHECKIN_FALLBACK
    db.add_chat_message("assistant", text)
    return text
