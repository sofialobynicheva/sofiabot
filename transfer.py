"""
transfer.py: your transfer assistant (milestone 7).

Everything about transfer applications lives in one file,
data/transfer/schools.yaml (gitignored), which holds:
  - schools: one entry per school with its deadline, portal, fee,
    application status, required courses (each done / in progress /
    missing / need to confirm) and a checklist (essays, recs, transcripts,
    AP scores, ACT, course descriptions, other docs), each done or not.
  - recs: your rec letters: who, which class, when you asked, status
    (not asked / asked / agreed / submitted) and which schools.

This file:
  - loads and saves schools.yaml
  - formats /schools, /school and /recs
  - answers your messages in #transfer (reply()). Claude reads your
    message and lists the changes it means ("submitted michigan app" ->
    Michigan's application = submitted). The code below checks each
    change against the file, applies it, and writes the confirmation
    itself, so what the bot says changed is exactly what changed.
  - gives the morning planner a summary of what's unfinished, soonest
    deadline first (planner_text()), so the transfer slot can pick the
    most urgent item.

#transfer has its own chat memory (the transfer_messages table), separate
from #chat.
"""

import json
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

import yaml

import claude
import config
import context
import db

# The allowed values. Anything else Claude suggests is refused.
COURSE_STATUSES = ["done", "in progress", "missing", "need to confirm"]
APP_STATUSES = ["not started", "in progress", "submitted"]
REC_STATUSES = ["not asked", "asked", "agreed", "submitted"]
# Checklist keys in the order they're shown, with how they're written out.
CHECKLIST = {
    "essays": "essays",
    "recs": "recs",
    "transcripts": "transcripts",
    "ap_scores": "AP scores",
    "act": "ACT",
    "course_descriptions": "course descriptions",
    "other_docs": "other docs",
}

# How many #transfer messages Claude sees each time. The real memory is
# schools.yaml itself, so a short window is enough (and keeps it cheap).
RECENT_MESSAGES = 30

# Written at the top of schools.yaml every time the bot saves it (saving
# with pyyaml drops comments, so this puts the useful ones back).
HEADER = """# schools.yaml: your transfer tracker (read by #transfer, /schools, /school, /recs and the morning planner).
# The bot rewrites this file when you give it updates in #transfer, so comments you add here get dropped.
# Put notes in a school's "notes" list instead.
#
# course status:    done / in progress / missing / need to confirm
# application:      not started / in progress / submitted
# checklist items:  done: true or false
# rec status:       not asked / asked / agreed / submitted
"""


# --- Loading and saving schools.yaml ---

def _as_date(value):
    """YAML turns 2027-02-01 into a date already; accept text too. None if missing."""
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def load():
    """
    Read schools.yaml. Returns {"schools": [...], "recs": [...]}, or None
    if the file doesn't exist yet. Raises if the file has a YAML mistake,
    so a typo you made by hand is reported instead of silently ignored.
    """
    if not os.path.exists(config.SCHOOLS_FILE):
        return None
    with open(config.SCHOOLS_FILE, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    data.setdefault("schools", [])
    data["recs"] = data.get("recs") or []  # "recs:" with nothing after it is None
    return data


def save(data):
    """
    Write schools.yaml. It's written to a temporary file first and then
    swapped in, so a crash halfway through can't leave a broken file.
    """
    os.makedirs(os.path.dirname(config.SCHOOLS_FILE), exist_ok=True)
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)
    temporary = config.SCHOOLS_FILE + ".tmp"
    with open(temporary, "w", encoding="utf-8") as f:
        f.write(HEADER + text)
    os.replace(temporary, config.SCHOOLS_FILE)


def today_local():
    return datetime.now(ZoneInfo(config.TIMEZONE)).date()


# --- Finding things by name ---

def _match(items, wanted, names):
    """
    Find the one item whose name matches `wanted` (case doesn't matter).
    names(item) gives the names to check. An exact match wins; otherwise
    a unique partial match ("chem 130" for "Chem 130 + labs 125/126").
    Returns the item, or None if nothing or more than one thing matches.
    """
    wanted = wanted.strip().lower()
    if not wanted:
        return None
    exact = [item for item in items if wanted in [n.lower() for n in names(item)]]
    if len(exact) == 1:
        return exact[0]
    partial = [item for item in items if any(wanted in n.lower() for n in names(item))]
    return partial[0] if len(partial) == 1 else None


def find_school(data, name):
    return _match(data["schools"], name, lambda s: [s["name"]] + list(s.get("aliases") or []))


def find_rec(data, name):
    return _match(data["recs"], name, lambda r: [r["name"]])


# --- Small text helpers ---

def _short_date(day):
    """2027-02-01 -> "mon feb 1"."""
    return f"{day.strftime('%a %b').lower()} {day.day}"


def _countdown(day, today):
    days = (day - today).days
    if days < 0:
        return f"{-days} days ago"
    if days == 0:
        return "today"
    if days == 1:
        return "tomorrow"
    return f"{days} days"


def _upcoming_other_dates(school, today):
    """A school's other dates (window opens, documents due...) still to come, soonest first."""
    dates = [(_as_date(d.get("date")), d.get("what", "")) for d in school.get("other_dates") or []]
    return sorted((day, what) for day, what in dates if day and day >= today)


def _next_date(school, today):
    """
    The date a school is sorted and judged by: its deadline, or once that
    has passed, the next of its other dates (like CMU's documents).
    Returns (date, what) or (None, "").
    """
    deadline = _as_date(school.get("deadline"))
    if deadline and deadline >= today:
        return deadline, "deadline"
    upcoming = _upcoming_other_dates(school, today)
    return upcoming[0] if upcoming else (None, "")


def _sorted_schools(data, today):
    """Schools ordered by their next date; schools with nothing left go last."""
    def key(school):
        day, _ = _next_date(school, today)
        return day or date.max
    return sorted(data["schools"], key=key)


def _checklist_done(school):
    items = school.get("checklist") or {}
    return sum(1 for key in CHECKLIST if (items.get(key) or {}).get("done")), len(CHECKLIST)


def _courses_by_status(school):
    counts = {status: 0 for status in COURSE_STATUSES}
    for course in school.get("courses") or []:
        status = course.get("status", "need to confirm")
        counts[status] = counts.get(status, 0) + 1
    return counts


# --- /schools, /school, /recs ---

def schools_overview(today=None):
    """The /schools message: every school, soonest deadline first, with a countdown."""
    today = today or today_local()
    data = load()
    if data is None:
        return f"no transfer file yet ({config.SCHOOLS_FILE})"
    lines = ["**transfer schools**"]
    for school in _sorted_schools(data, today):
        deadline = _as_date(school.get("deadline"))
        when = f"{_short_date(deadline)} ({_countdown(deadline, today)})" if deadline else "no deadline set"
        lines.append(f"**{school['name']}** · {when} · app {school.get('application', 'not started')}")
        # Second line: what's left, so it's clear at a glance.
        done, total = _checklist_done(school)
        counts = _courses_by_status(school)
        parts = [f"checklist {done}/{total}"]
        if school.get("courses"):
            parts.append(f"courses {counts['done']}/{len(school['courses'])} done")
        for status in ["in progress", "need to confirm", "missing"]:
            if counts.get(status):
                parts.append(f"{counts[status]} {status}")
        # The soonest other date still to come (GT's window opening, CMU's documents).
        upcoming = _upcoming_other_dates(school, today)
        if upcoming:
            day, what = upcoming[0]
            parts.append(f"{what} {_short_date(day)}")
        lines.append("-# " + " · ".join(parts))
    return "\n".join(lines)


def school_detail(name, today=None):
    """The /school message: one school's full checklist."""
    today = today or today_local()
    data = load()
    if data is None:
        return f"no transfer file yet ({config.SCHOOLS_FILE})"
    school = find_school(data, name)
    if school is None:
        names = ", ".join(s["name"] for s in data["schools"])
        return f"no school matching '{name}'. the list: {names}"

    lines = [f"**{school['name']}** · {school.get('program', '')}".rstrip(" ·")]
    deadline = _as_date(school.get("deadline"))
    if deadline:
        lines.append(f"deadline {_short_date(deadline)}, {deadline.year} ({_countdown(deadline, today)})")
    for other in school.get("other_dates") or []:
        day = _as_date(other.get("date"))
        if day:
            lines.append(f"{other.get('what', '')}: {_short_date(day)} ({_countdown(day, today)})")
    lines.append(f"portal: {school.get('portal', 'need to confirm')} · fee: {school.get('fee', 'need to confirm')}")
    lines.append(f"application: {school.get('application', 'not started')}")

    courses = school.get("courses") or []
    lines.append("")
    lines.append("**required courses**")
    if not courses:
        lines.append("no required course list")
    for course in courses:
        note = f" · {course['note']}" if course.get("note") else ""
        lines.append(f"- {course['name']}: {course.get('mine', '')} · **{course.get('status', '?')}**{note}")

    lines.append("")
    lines.append("**checklist**")
    items = school.get("checklist") or {}
    for key, label in CHECKLIST.items():
        item = items.get(key) or {}
        mark = "done" if item.get("done") else "not done"
        note = f" · {item['note']}" if item.get("note") else ""
        lines.append(f"- {label}: **{mark}**{note}")

    recs_here = [r for r in data["recs"] if school["name"] in (r.get("schools") or [])]
    if recs_here:
        lines.append("")
        lines.append("**recs for this school**")
        for rec in recs_here:
            lines.append(f"- {rec['name']}: {rec.get('status', 'not asked')}")

    if school.get("notes"):
        lines.append("")
        lines.append("**notes**")
        lines.extend(f"- {note}" for note in school["notes"])
    return "\n".join(lines)


def rec_line(rec):
    """One rec letter as a line: "onica · math 151 · asked nov 30 · agreed · michigan, cmu"."""
    parts = [rec["name"]]
    if rec.get("class"):
        parts.append(rec["class"])
    asked = _as_date(rec.get("asked"))
    if asked:
        parts.append(f"asked {_short_date(asked)}")
    parts.append(f"**{rec.get('status', 'not asked')}**")
    parts.append(", ".join(rec.get("schools") or []) or "schools not set")
    return " · ".join(parts)


def recs_overview():
    """The /recs message."""
    data = load()
    if data is None:
        return f"no transfer file yet ({config.SCHOOLS_FILE})"
    if not data["recs"]:
        return 'no rec letters tracked yet. tell me in #transfer, like "asked onica for a rec for michigan and cmu"'
    return "**rec letters**\n" + "\n".join(f"- {rec_line(rec)}" for rec in data["recs"])


def school_names():
    """All school names, for /school's autocomplete."""
    data = load()
    return [s["name"] for s in data["schools"]] if data else []


# --- Applying changes from #transfer ---

def apply_change(data, change, today):
    """
    Apply one change Claude asked for. Returns a line saying exactly what
    changed ("Michigan application: not started -> submitted"), or raises
    ValueError with the reason it was refused. `data` is changed in place.
    """
    target = change["target"]
    value = change["value"].strip().lower()

    if target == "rec":
        return _apply_rec(data, change, today)

    school = find_school(data, change["school"])
    if school is None:
        raise ValueError(f"no school matching '{change['school']}'")
    name = school["name"]

    if target == "application":
        if value not in APP_STATUSES:
            raise ValueError(f"application status has to be one of: {', '.join(APP_STATUSES)}")
        old = school.get("application", "not started")
        school["application"] = value
        return _changed(f"{name} application", old, value)

    if target == "course":
        course = _match(school.get("courses") or [], change["item"], lambda c: [c["name"]])
        if course is None:
            raise ValueError(f"no {name} course matching '{change['item']}'")
        if value not in COURSE_STATUSES:
            raise ValueError(f"course status has to be one of: {', '.join(COURSE_STATUSES)}")
        old = course.get("status", "")
        course["status"] = value
        return _changed(f"{name} {course['name']}", old, value)

    if target == "checklist":
        key = change["item"].strip().lower().replace(" ", "_")
        if key not in CHECKLIST:
            raise ValueError(f"checklist item has to be one of: {', '.join(CHECKLIST.values())}")
        if value not in ("done", "not done"):
            raise ValueError("a checklist item is either done or not done")
        item = school.setdefault("checklist", {}).setdefault(key, {"done": False, "note": ""})
        old = "done" if item.get("done") else "not done"
        item["done"] = value == "done"
        return _changed(f"{name} {CHECKLIST[key]}", old, value)

    if target == "detail":
        field = change["item"].strip().lower()
        if field not in ("portal", "fee"):
            raise ValueError("only portal or fee can be changed this way")
        new = change["value"].strip()  # keep the original capitalization ("Common App")
        if not new:
            raise ValueError(f"no new {field} given")
        old = school.get(field, "")
        school[field] = new
        return _changed(f"{name} {field}", old, new)

    raise ValueError(f"unknown kind of change: {target}")


def _apply_rec(data, change, today):
    """Add or update one rec letter. Unknown people are added as new entries."""
    person = change["item"].strip()
    if not person:
        raise ValueError("no name given for the rec")
    status = change["value"].strip().lower()
    if status and status not in REC_STATUSES:
        raise ValueError(f"rec status has to be one of: {', '.join(REC_STATUSES)}")

    # Turn school names into the names used in the file; refuse unknown ones.
    schools = []
    for wanted in change["rec_schools"]:
        school = find_school(data, wanted)
        if school is None:
            raise ValueError(f"no school matching '{wanted}'")
        schools.append(school["name"])

    rec = find_rec(data, person)
    changes = []
    if rec is None:
        rec = {"name": person, "class": "", "asked": None, "status": "not asked", "schools": []}
        data["recs"].append(rec)
        changes.append("new rec letter")
    if change["rec_class"].strip() and change["rec_class"].strip() != rec.get("class"):
        changes.append(f"class: {rec.get('class') or '(none)'} -> {change['rec_class'].strip()}")
        rec["class"] = change["rec_class"].strip()
    if status and status != rec.get("status"):
        changes.append(f"status: {rec.get('status', 'not asked')} -> {status}")
        rec["status"] = status
        # The day you asked is filled in automatically when you say you
        # asked. If you jump straight to "agreed", the date stays empty
        # rather than guessing.
        if status == "asked" and not rec.get("asked"):
            rec["asked"] = today
            changes.append(f"asked: {_short_date(today)}")
    added = [s for s in schools if s not in (rec.get("schools") or [])]
    if added:
        rec["schools"] = (rec.get("schools") or []) + added
        changes.append(f"schools: + {', '.join(added)}")
    if not changes:
        return f"rec {rec['name']}: no change ({rec.get('status')})"
    return f"rec {rec['name']}: " + "; ".join(changes)


def _changed(label, old, new):
    if old == new:
        return f"{label}: already {new}, no change"
    return f"{label}: {old} -> {new}"


# --- #transfer chat ---

TRANSFER_PROMPT = """You're Sofia's transfer assistant, chatting with her in the #transfer channel of her private Discord. She's applying to transfer into electrical engineering for Fall 2027. You help her keep track of her applications and answer questions about them.

Voice: casual, lowercase is fine, short. No emojis, no pep talks, nothing corporate. A few lines unless she asks for detail. The point is to make this less stressful, not more. Refer to professors and other people by name or "they"; don't assume anyone's pronouns.

Your sources: her tracker (schools.yaml, below: deadlines, portals, fees, required courses and their status, each school's checklist, her rec letters) and her transfer doc in the reference files. The tracker is more current than the doc: when they disagree, the tracker wins. Today's date is below; use it for countdowns.

Don't guess. Only state facts that are in the tracker or the doc. If something isn't there (a fee, a portal, an essay prompt, whether a course counts), say you don't know and ask her, or tell her where to check (the doc lists the official pages). "need to confirm" in the tracker means nobody knows yet. Never invent requirements, dates, fees or numbers.

Updates: when she tells you something that changes the tracker, list each change in "changes". Kinds of change (target):
- "application": a school's application status. value: "not started", "in progress" or "submitted". ("submitted michigan app", "started the cmu app")
- "course": a required course's status. item: the course's name exactly as in the tracker. value: "done", "in progress", "missing" or "need to confirm". ("gt confirmed engr 102 counts for cs 1301" -> done)
- "checklist": a school's checklist item. item: one of essays, recs, transcripts, ap_scores, act, course_descriptions, other_docs. value: "done" or "not done". ("sent act to cmu" -> CMU act done)
- "detail": a school's portal or fee. item: "portal" or "fee". value: the new text, like "$90" or "Common App".
- "rec": a rec letter. item: the person's name as she says it (use the same name as an existing rec if it's the same person). value: "not asked", "asked", "agreed", "submitted", or "" to leave the status alone. rec_class: the class they know her from, or "" if unknown or unchanged. rec_schools: schools to add to that letter, or [] for none.
For every change, school is the school's name exactly as in the tracker ("" for recs, which apply to every school listed in rec_schools). For fields a change doesn't use, give "" or [].
One message can mean several changes ("sent act to cmu and mit" is two). Only list changes she actually told you about; never mark something done that she didn't say is done. If it's unclear which school, course or item she means, don't list a change: ask her. If she says something applies to "all" schools, list one change per school.

The bot applies the changes itself and shows her exactly what changed below your reply, so never say what you changed or that you saved it ("updated!", "marked as done"). "reply" can be a short reaction, a useful next step from the tracker (like what's still open for that school), or a question about something you need to know. It can be "" if there's nothing to add. If she gives you a fact the tracker has no place for (an essay prompt, a portal login detail), tell her to add it to the doc or the school's notes."""

CHANGE_FIELDS = {
    "type": "object",
    "properties": {
        "target": {"type": "string", "enum": ["application", "course", "checklist", "detail", "rec"]},
        "school": {"type": "string"},
        "item": {"type": "string"},
        "value": {"type": "string"},
        "rec_class": {"type": "string"},
        "rec_schools": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["target", "school", "item", "value", "rec_class", "rec_schools"],
    "additionalProperties": False,
}

REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "changes": {"type": "array", "items": CHANGE_FIELDS},
    },
    "required": ["reply", "changes"],
    "additionalProperties": False,
}


def _tracker_text(data, today):
    """schools.yaml as Claude sees it: the file plus a countdown per school."""
    lines = [f"Today: {today.strftime('%A, %B %d, %Y')}", "", "Countdowns:"]
    for school in _sorted_schools(data, today):
        deadline = _as_date(school.get("deadline"))
        if deadline:
            lines.append(f"- {school['name']}: deadline {deadline.isoformat()} ({_countdown(deadline, today)})")
    lines.append("")
    lines.append("Her tracker (schools.yaml):")
    lines.append(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000))
    return "\n".join(lines)


def reply(user_text):
    """
    Answer one message from #transfer. Returns a dict:
      "answer":  Claude's reply (may be "")
      "changed": lines saying exactly what changed in schools.yaml
      "refused": lines for changes that couldn't be applied, and why
    Raises if Claude can't be reached or schools.yaml is missing/broken.
    """
    data = load()
    if data is None:
        raise RuntimeError(f"no transfer file yet ({config.SCHOOLS_FILE})")
    today = today_local()

    db.add_transfer_message("user", user_text)
    recent = db.get_recent_transfer_messages(RECENT_MESSAGES)
    conversation = [{"role": m["role"], "content": m["content"]} for m in recent]
    # Conversations sent to Claude have to start with a user message.
    while conversation and conversation[0]["role"] != "user":
        conversation.pop(0)

    result = json.loads(claude.ask(
        TRANSFER_PROMPT,
        conversation,
        json_schema=REPLY_SCHEMA,
        reference=context.read_context(name_contains=config.TRANSFER_DOC_MATCH),
        live=_tracker_text(data, today),
    ))

    changed, refused = [], []
    for change in result["changes"]:
        try:
            changed.append(apply_change(data, change, today))
        except ValueError as problem:
            refused.append(f"couldn't change that: {problem}")
    # Only rewrite the file if something actually changed.
    if any("no change" not in line for line in changed):
        save(data)

    answer = result["reply"].strip()
    # Remember the confirmation too, so the next message knows what changed.
    remembered = "\n".join([answer] + changed + refused).strip()
    db.add_transfer_message("assistant", remembered or "(ok)")
    return {"answer": answer, "changed": changed, "refused": refused}


# --- For the morning planner ---

def _unfinished(school):
    """
    What's still open for one school, most time-sensitive first: recs not
    in yet (they depend on other people's time), then essays, then courses
    to confirm or missing, then the rest of the checklist, then submitting.
    """
    items = school.get("checklist") or {}
    out = []

    def open_item(key):
        item = items.get(key) or {}
        if not item.get("done"):
            note = f" ({item['note']})" if item.get("note") else ""
            out.append(f"{CHECKLIST[key]}{note}")

    open_item("recs")
    open_item("essays")
    for course in school.get("courses") or []:
        if course.get("status") in ("need to confirm", "missing"):
            note = f": {course['note']}" if course.get("note") else ""
            out.append(f"{course['status']}: {course['name']}{note}")
    for key in CHECKLIST:
        if key not in ("recs", "essays"):
            open_item(key)
    if school.get("application") != "submitted":
        out.append(f"submit the application (now: {school.get('application', 'not started')})")
    return out


def most_urgent(today=None, data=None):
    """
    The single most urgent unfinished transfer item, as
    (school name, item text, deadline) or None. Used by the no-AI
    fallback plan; Claude gets the full list and picks for itself.
    """
    today = today or today_local()
    data = data or load()
    if not data:
        return None
    for school in _sorted_schools(data, today):
        day, _ = _next_date(school, today)
        todo = _unfinished(school)
        if day and todo:
            return school["name"], todo[0], day
    return None


def planner_text(today):
    """
    The transfer section of the planner's prompt: each school's next date
    and what's left, soonest first, plus the rec letters. "" if there's no
    transfer file (or it can't be read).
    """
    try:
        data = load()
    except Exception as error:
        print(f"Warning: couldn't read {config.SCHOOLS_FILE}: {error}")
        return ""
    if not data:
        return ""
    lines = []
    for school in _sorted_schools(data, today):
        day, what = _next_date(school, today)
        if not day:
            continue
        todo = _unfinished(school)
        if not todo:
            continue
        lines.append(f"- {school['name']}: {what} {day.isoformat()} ({_countdown(day, today)}). "
                     f"Still open, most time-sensitive first: " + "; ".join(todo))
    if data["recs"]:
        lines.append("Rec letters:")
        for rec in data["recs"]:
            lines.append("- " + rec_line(rec).replace("**", ""))
    else:
        lines.append("Rec letters: none asked yet.")
    return "\n".join(lines)
