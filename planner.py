"""
planner.py: decides what matters today.

make_plan() asks Claude first. If that fails for any reason (no API key,
network error, a reply that breaks the rules), it builds a simple
deadline-sorted plan without AI, so a plan always comes back.

A plan is a dict:
  {
    "day_note": "redefined day, monday schedule",   # "" on a normal day
    "priorities": [{"title": "engr exam", "why": "it's tomorrow, 25% of grade"}, ...],  # 3
    "goals": [{"text": "chem practice exam 2, first half", "task_id": 0}, ...],
                # today's tasks, up to 6. task_id links a goal to an /add
                # task (0 = not from a task), so checking it off closes the task.
    "minimum": [1, 3],          # which goals (by number) make today count, 2-3
    "heads_up": "chem final mon",                    # "" if nothing to flag
    "stock_notes": [{"ticker": "NVDA", "note": "..."}],  # only if notable
    "questions": ["what chapters are on chem exam 3?"],  # 0-2 things it needs to know
    "original_line": "...",  # Claude's own short line, sometimes used as the quote
    "source": "claude" or "fallback",
  }

The "today" section (classes and things due today) isn't part of the plan:
message.py builds it straight from the calendar, so the times are exact.
"""

import json
from datetime import timedelta

import claude
import context
import transfer

# The no-AI plan adds the top transfer item when a deadline is this close.
FALLBACK_TRANSFER_DAYS = 21

MAX_GOALS = 6

# The rules for the morning message, written for Claude.
SYSTEM_PROMPT = """You write Sofia's morning plan. The point is to reduce her anxiety: she should glance at it and know exactly what to do today.

Voice: write like Sofia's own to-do lists. Casual, lowercase is fine, short. No emojis. Nothing corporate or cringe: no "tackle", "crush it", "power through", "focus on", "make progress on", no pep talk.

You fill in these parts:

day_note: a few words if today is a special day, like a redefined day ("redefined day, monday schedule"), a holiday, or no classes. Use "" on a normal day.

priorities: exactly 3, the things that matter most right now, most important first. Actually analyze:
- Weigh how soon each exam or deadline is and how much it affects her grade. Use the "Class notes" section of her goals file (grading policies, scores so far) to judge this: a class where her grade is at risk, or an exam worth a big share of the grade, matters more.
- On heavy exam days, all 3 priorities should be exams, and side projects drop out completely.
- Her long-term goals (like transfer) only get a priority slot when they're actually urgent, e.g. an application deadline is close.
- Transfer: the "Transfer tracker" section lists each school's next deadline with a countdown and what's still open, most time-sensitive first. Transfer is urgent when a deadline is about 3 weeks out or less, or when something that depends on other people (asking for a rec letter) is still open with a deadline about 6 weeks out or less. When transfer gets a slot, the priority and its goal are the single most urgent unfinished item from the tracker, named concretely ("ask onica for michigan rec", "cmu course descriptions: collect chem 107 + math 151 syllabi"), not "work on transfer apps". Never mark or describe a tracker item as done unless the tracker says so.
- "why" is about 5 words, never more: "exam wed, 25% of grade", "grade at risk, 68%", "due tonight". Pick the one reason that matters most; don't list extra details like study sessions or browser requirements.

goals: small concrete tasks for TODAY, at most 6. Say what to actually do, not a vague area: "chem practice exam 2, first half" instead of "chem exam prep"; "pols ch 9 reading + outline" instead of "study pols"; "math webassign 13, problems 1-8" instead of "math homework". They should mostly serve the priorities. Vary how you phrase tasks; don't fall into a template. No filler or redundant steps like "review your notes", "check your answers" or "review what you missed". Don't list her classes; she already sees those. If a goal comes from one of her added tasks, set its task_id to that task's number; otherwise task_id is 0.

Size tasks from real resources. Her class notes and her reference files (syllabi, study guides, exam topic lists) say what each class actually has: practice exams, problem sets, study guides, chapters, webassigns. Build tasks from those, using their real names and counts. Never invent numbers: if nothing says how many problems there are, say "practice exam 2" or "the ch 11 problem set", not "10 problems".

Don't guess. Only use resources and facts that appear in her class notes, reference files, updates or calendar. Never invent a practice exam, problem set, chapter, topic or number. Don't assume progress she hasn't reported either: no "the problems you got stuck on" for something she hasn't started. Every goal has to be specific enough that she knows exactly what to open and do: "redo quiz 6 problems" only works if you know what quiz 6 covered or where its problems are. If you don't know what a task actually involves (which problems, what's on an exam), make the goal about what you do know, and ask her in questions.

notes.md in her reference files is things she explicitly asked you to remember, with dates. Treat it as true and current unless a newer update says otherwise.

questions: 0 to 2 short questions about things you needed for this plan and couldn't find, like "what chapters are on chem exam 3?" or "is there a practice exam for engr exam 2?". Only ask what isn't already answered in her notes, reference files or updates. She answers in #chat, and her answers show up in her updates. Use [] when you have what you need.

Unfinished from her last plan: goals she didn't check off. Carry one into today's goals if it still matters (maybe reworded or made smaller); drop it if it's no longer relevant. Don't guilt-trip her about it.

Added tasks: one-off tasks she added herself. Treat them like deadlines when picking priorities and goals.

Recent updates: things she told the bot in the last two weeks, newest last. They're more current than her goals file, so they win when they disagree:
- A score ("chem exam 2: 85") updates the grade picture: re-judge whether that class is at risk.
- Finished work ("finished ch 11") shouldn't show up as a goal again.
- How she's doing ("sick today, go easy", "slept 4 hours") matters for the day it's about: on a rough day, make it lighter (fewer, smaller goals, and a minimum that's genuinely doable), but keep anything due that day.

minimum: the numbers (1 = first goal) of the 2 or 3 goals that would make today count if she only did those.

heads_up: exactly one item, only if a big exam or major deadline is within the next 7 days and isn't already in the priorities or goals. Pick the single most important one, like "q-drop deadline tue 5pm". Otherwise "".

stock_notes: for each stock, one short line only if the headlines show something genuinely notable happened (earnings, a big product launch, a major lawsuit). Otherwise leave it out. Only report what happened; never give buy or sell advice.

original_line: one short original line to end the message on, in her voice: something calm, true or a little funny about her day, under 15 words. It's yours, not a quote: no quotation marks, no author, and never pretend a real person said it. No inspirational-poster tone."""

# The exact JSON shape Claude must reply with. The API enforces this shape.
PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "day_note": {"type": "string"},
        "priorities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["title", "why"],
                "additionalProperties": False,
            },
        },
        "goals": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "task_id": {"type": "integer"},
                },
                "required": ["text", "task_id"],
                "additionalProperties": False,
            },
        },
        "minimum": {"type": "array", "items": {"type": "integer"}},
        "heads_up": {"type": "string"},
        "stock_notes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ticker": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": ["ticker", "note"],
                "additionalProperties": False,
            },
        },
        "questions": {"type": "array", "items": {"type": "string"}},
        "original_line": {"type": "string"},
    },
    "required": ["day_note", "priorities", "goals", "minimum", "heads_up", "stock_notes", "questions", "original_line"],
    "additionalProperties": False,
}


def make_plan(today, events, goals_text, stocks, rollover, tasks, recent_updates, transfer_text=""):
    """
    Return today's plan. Never raises: falls back to a no-AI plan.
    rollover       = (date of the last plan, [unfinished goal texts])
    tasks          = open /add tasks from db.get_open_tasks()
    recent_updates = dated lines from data/updates.md (the no-AI plan ignores them)
    transfer_text  = what's open in data/transfer/schools.yaml (transfer.planner_text())
    """
    try:
        plan = _ask_claude(today, events, goals_text, stocks, rollover, tasks, recent_updates, transfer_text)
        plan["source"] = "claude"
    except Exception as error:
        print(f"Warning: Claude planner failed, using the simple plan: {error}")
        plan = fallback_plan(today, events, goals_text, rollover, tasks)
        plan["source"] = "fallback"
    return plan


def format_events(events):
    """Calendar events as text lines for Claude. Also used by chat.py."""
    if not events:
        return "- (nothing)"
    lines = []
    for event in events:
        clock = "all day" if event["all_day"] else event["start"].strftime("%I:%M %p")
        repeats = " [repeats]" if event["recurring"] else ""
        lines.append(f"- {event['start'].strftime('%a %b %d')} {clock}: {event['title']}{repeats}")
    return "\n".join(lines)


def _build_prompt(today, events, goals_text, stocks, rollover, tasks, recent_updates, transfer_text=""):
    """Put everything Claude needs into one plain-text message."""
    lines = [f"Today is {today.strftime('%A, %B %d, %Y')}.", ""]

    lines.append("Calendar, next 14 days ([repeats] usually means a class):")
    lines.append(format_events(events))
    lines.append("")

    rollover_date, unfinished = rollover
    if unfinished:
        lines.append(f"Unfinished from her last plan ({rollover_date}):")
        for text in unfinished:
            lines.append(f"- {text}")
        lines.append("")

    if tasks:
        lines.append("Added tasks:")
        for task in tasks:
            due = f", due: {task['due']}" if task["due"] else ""
            lines.append(f"- task {task['id']}: {task['text']} (added {task['added_on']}{due})")
        lines.append("")

    if recent_updates:
        lines.append("Recent updates:")
        lines.extend(recent_updates)
        lines.append("")

    if transfer_text:
        lines.append("Transfer tracker (soonest deadline first):")
        lines.append(transfer_text)
        lines.append("")

    lines.append("Goals file:")
    lines.append(goals_text or "(no goals file yet)")
    lines.append("")

    lines.append("Stock headlines:")
    for quote in stocks:
        headlines = "; ".join(quote["headlines"]) or "(none)"
        lines.append(f"- {quote['ticker']}: {headlines}")
    if not stocks:
        lines.append("- (none)")

    return "\n".join(lines)


def _ask_claude(today, events, goals_text, stocks, rollover, tasks, recent_updates, transfer_text=""):
    prompt = _build_prompt(today, events, goals_text, stocks, rollover, tasks, recent_updates, transfer_text)
    # json_schema makes Claude reply with JSON that matches PLAN_SCHEMA.
    text = claude.ask(
        SYSTEM_PROMPT,
        [{"role": "user", "content": prompt}],
        json_schema=PLAN_SCHEMA,
        reference=context.read_context(),  # syllabi, study guides, etc.
    )
    plan = json.loads(text)
    validate_plan(plan, valid_task_ids={task["id"] for task in tasks})
    return plan


def validate_plan(plan, valid_task_ids):
    """Check the rules the JSON schema can't enforce. Raises ValueError if broken."""
    if len(plan["priorities"]) != 3:
        raise ValueError(f"expected 3 priorities, got {len(plan['priorities'])}")
    goals = []
    for goal in plan["goals"]:
        if not goal["text"].strip():
            continue
        # A task_id that isn't one of the open tasks means "not from a task".
        if goal["task_id"] not in valid_task_ids:
            goal["task_id"] = 0
        goals.append(goal)
    if not goals:
        raise ValueError("no goals for today")
    if len(goals) > MAX_GOALS:
        # A few too many isn't worth failing over; keep the first 6.
        goals = goals[:MAX_GOALS]
    plan["goals"] = goals
    # "minimum" holds goal numbers (1 = first goal). Keep only valid ones.
    minimum = [n for n in plan["minimum"] if 1 <= n <= len(goals)]
    if not 1 <= len(minimum) <= 3:
        raise ValueError(f"'minimum' should name 2-3 goals, got {plan['minimum']}")
    plan["minimum"] = minimum
    # At most 2 questions, so the message stays short.
    plan["questions"] = [q.strip() for q in plan["questions"] if q.strip()][:2]


def _main_goal(goals_text):
    """
    Find the line starting with "Main goal:" in the goals file, if any.
    Only its first sentence is used, so a long line stays short in the message.
    """
    for line in (goals_text or "").splitlines():
        if line.lower().startswith("main goal:"):
            goal = line.split(":", 1)[1].strip()
            return goal.split(". ")[0].rstrip(".")
    return None


def fallback_plan(today, events, goals_text, rollover, tasks):
    """
    A simple plan without AI. It can't read grades or judge importance, so:
    priorities = the 3 soonest one-off calendar items (repeating events
    are skipped, since those are usually classes), topped up with the most
    urgent transfer item if a transfer deadline is within 3 weeks, then
    the main goal, if there are fewer than 3. Goals = one per priority, then your
    /add tasks, then yesterday's unfinished goals, up to 6.
    """
    deadlines = [event for event in events if not event["recurring"]]

    priorities = []
    goals = []
    for event in deadlines[:3]:
        if event["start"].date() == today:
            why = "due today"
            goals.append({"text": f"finish {event['title']}", "task_id": 0})
        else:
            why = event["start"].strftime("%a").lower()
            goals.append({"text": f"work on {event['title']}", "task_id": 0})
        priorities.append({"title": event["title"], "why": why})

    try:
        urgent = transfer.most_urgent(today)
    except Exception as error:
        print(f"Warning: fallback plan couldn't read the transfer file: {error}")
        urgent = None
    if urgent and len(priorities) < 3:
        school, item, deadline = urgent
        days = (deadline - today).days
        if days <= FALLBACK_TRANSFER_DAYS:
            priorities.append({"title": f"{school}: {item}", "why": f"deadline in {days} days"})
            goals.append({"text": f"{school}: {item}", "task_id": 0})

    main_goal = _main_goal(goals_text)
    if main_goal and len(priorities) < 3:
        priorities.append({"title": main_goal, "why": "main goal"})
        goals.append({"text": f"one small step on {main_goal}", "task_id": 0})

    for task in tasks:
        due = f" (due {task['due']})" if task["due"] else ""
        goals.append({"text": task["text"] + due, "task_id": task["id"]})
    for text in rollover[1]:
        goals.append({"text": text, "task_id": 0})
    goals = goals[:MAX_GOALS]

    # Nothing on the calendar, no main goal or no tasks: still send something.
    if not priorities:
        priorities = [{"title": "nothing urgent on the calendar", "why": ""}]
    if not goals:
        goals = [{"text": "pick one thing to get done today", "task_id": 0}]

    return {
        "day_note": "",
        "priorities": priorities,
        "goals": goals,
        "minimum": list(range(1, min(len(goals), 2) + 1)),  # the first 1-2 goals
        "heads_up": "",
        "stock_notes": [],
        "questions": [],
        "original_line": "",  # no AI, so no original line
    }
