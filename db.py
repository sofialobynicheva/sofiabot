"""
db.py: saves the bot's memory in a SQLite database (data/sofiabot.db).

SQLite is a whole database stored in one file; Python has it built in.
There are three tables:

  plans  - one row per plan the bot posts (date + the full plan as JSON),
           which is the history of every plan
  items  - one row per goal in "today's goals", with its done state
  tasks  - one-off tasks you added with /add
  chat_messages - everything said in #chat, yours and the bot's
  chat_summary  - one row: a short running summary of older chat messages
  reminders     - "remind me at 9pm to ...", with whether it was sent or cancelled
  transfer_messages - everything said in #transfer (its own memory, apart from #chat)

Each function opens the database, does one job, and closes it again.
That's a bit slower than keeping it open, but simpler and safe.
"""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

import config


@contextmanager
def _connect():
    """Open the database, create the tables if needed, and close it after."""
    os.makedirs(os.path.dirname(config.DB_FILE), exist_ok=True)
    conn = sqlite3.connect(config.DB_FILE)
    conn.row_factory = sqlite3.Row  # rows act like dicts: row["text"]
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS plans (
            id         INTEGER PRIMARY KEY,
            date       TEXT NOT NULL,   -- e.g. 2026-11-28
            created_at TEXT NOT NULL,
            plan_json  TEXT NOT NULL    -- the whole plan, for history
        );
        CREATE TABLE IF NOT EXISTS items (
            id       INTEGER PRIMARY KEY,
            plan_id  INTEGER NOT NULL REFERENCES plans(id),
            number   INTEGER NOT NULL,  -- 1, 2, 3... as shown in the message
            text     TEXT NOT NULL,
            is_min   INTEGER NOT NULL,  -- 1 if marked (min)
            task_id  INTEGER,           -- the /add task it came from, if any
            done     INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS tasks (
            id       INTEGER PRIMARY KEY,
            text     TEXT NOT NULL,
            due      TEXT NOT NULL,     -- as you typed it, e.g. "fri"; "" if none
            added_on TEXT NOT NULL,     -- the date you added it
            done     INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS chat_messages (
            id         INTEGER PRIMARY KEY,
            role       TEXT NOT NULL,   -- "user" (you) or "assistant" (the bot)
            content    TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reminders (
            id        INTEGER PRIMARY KEY,
            text      TEXT NOT NULL,
            due_at    TEXT NOT NULL,   -- UTC, e.g. 2026-11-29T03:00:00+00:00
            sent      INTEGER NOT NULL DEFAULT 0,
            cancelled INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS transfer_messages (
            id         INTEGER PRIMARY KEY,
            role       TEXT NOT NULL,   -- "user" (you) or "assistant" (the bot)
            content    TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS chat_summary (
            id          INTEGER PRIMARY KEY CHECK (id = 1),  -- only ever one row
            summary     TEXT NOT NULL,
            up_to_id    INTEGER NOT NULL  -- covers chat messages up to this id
        );
    """)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# --- Plans and their goal items ---

def save_plan(today, plan):
    """Save a plan and its goals. Returns the goal items (with their IDs)."""
    with _connect() as conn:
        cursor = conn.execute(
            "INSERT INTO plans (date, created_at, plan_json) VALUES (?, ?, ?)",
            (today.isoformat(), datetime.now().isoformat(timespec="seconds"), json.dumps(plan)),
        )
        plan_id = cursor.lastrowid
        for number, goal in enumerate(plan["goals"], start=1):
            conn.execute(
                "INSERT INTO items (plan_id, number, text, is_min, task_id) VALUES (?, ?, ?, ?, ?)",
                (plan_id, number, goal["text"], number in plan["minimum"], goal["task_id"] or None),
            )
    return get_plan_items(plan_id)


def get_item(item_id):
    """Return one goal item as a dict, or None if it doesn't exist."""
    with _connect() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return dict(row) if row else None


def get_plan_items(plan_id):
    """Return all goal items of one plan, in order."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM items WHERE plan_id = ? ORDER BY number", (plan_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def toggle_item(item_id):
    """
    Flip a goal between done and not done. If the goal came from an /add
    task, the task gets the same done state. Returns the updated item.
    """
    with _connect() as conn:
        conn.execute("UPDATE items SET done = 1 - done WHERE id = ?", (item_id,))
        conn.execute(
            "UPDATE tasks SET done = (SELECT done FROM items WHERE id = ?)"
            " WHERE id = (SELECT task_id FROM items WHERE id = ?)",
            (item_id, item_id),
        )
    return get_item(item_id)


def get_rollover(today):
    """
    Unfinished goals from the most recent plan before today, so the planner
    can carry them over. Goals from /add tasks are left out, because open
    tasks are already passed to the planner separately.
    """
    with _connect() as conn:
        last_plan = conn.execute(
            "SELECT id, date FROM plans WHERE date < ? ORDER BY date DESC, id DESC LIMIT 1",
            (today.isoformat(),),
        ).fetchone()
        if last_plan is None:
            return None, []
        rows = conn.execute(
            "SELECT text FROM items WHERE plan_id = ? AND done = 0 AND task_id IS NULL ORDER BY number",
            (last_plan["id"],),
        ).fetchall()
    return last_plan["date"], [row["text"] for row in rows]


def get_latest_plan(today):
    """
    Today's most recent plan with its goal items, for #chat.
    Returns (plan dict, items) or (None, []) if nothing was posted today.
    """
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, plan_json FROM plans WHERE date = ? ORDER BY id DESC LIMIT 1",
            (today.isoformat(),),
        ).fetchone()
    if row is None:
        return None, []
    return json.loads(row["plan_json"]), get_plan_items(row["id"])


# --- /add tasks ---

def add_task(text, due, today):
    """Save a new one-off task."""
    with _connect() as conn:
        conn.execute(
            "INSERT INTO tasks (text, due, added_on) VALUES (?, ?, ?)",
            (text, due, today.isoformat()),
        )


def get_open_tasks():
    """All /add tasks that aren't done yet, oldest first."""
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM tasks WHERE done = 0 ORDER BY id").fetchall()
    return [dict(row) for row in rows]


# --- #chat memory ---

def add_chat_message(role, content):
    """Save one chat message ("user" or "assistant")."""
    with _connect() as conn:
        conn.execute(
            "INSERT INTO chat_messages (role, content, created_at) VALUES (?, ?, ?)",
            (role, content, datetime.now().isoformat(timespec="seconds")),
        )


def get_chat_summary():
    """Return (summary text, id of the last message it covers). ("", 0) at first."""
    with _connect() as conn:
        row = conn.execute("SELECT summary, up_to_id FROM chat_summary WHERE id = 1").fetchone()
    return (row["summary"], row["up_to_id"]) if row else ("", 0)


def save_chat_summary(summary, up_to_id):
    """Replace the running summary."""
    with _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO chat_summary (id, summary, up_to_id) VALUES (1, ?, ?)",
            (summary, up_to_id),
        )


def get_chat_messages_after(message_id):
    """All chat messages newer than message_id, oldest first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM chat_messages WHERE id > ? ORDER BY id", (message_id,)
        ).fetchall()
    return [dict(row) for row in rows]


# --- Reminders ---
# Times are stored in UTC, so they sort and compare correctly as text.

def _utc(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def add_reminder(text, due):
    """Save a reminder due at `due` (a datetime with a timezone)."""
    with _connect() as conn:
        conn.execute("INSERT INTO reminders (text, due_at) VALUES (?, ?)", (text, _utc(due)))


def get_due_reminders(now):
    """Reminders that are due by `now` and haven't been sent or cancelled."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE sent = 0 AND cancelled = 0 AND due_at <= ? ORDER BY due_at",
            (_utc(now),),
        ).fetchall()
    return [dict(row) for row in rows]


def get_upcoming_reminders():
    """All reminders not sent or cancelled yet, soonest first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE sent = 0 AND cancelled = 0 ORDER BY due_at"
        ).fetchall()
    return [dict(row) for row in rows]


def mark_reminder_sent(reminder_id):
    with _connect() as conn:
        conn.execute("UPDATE reminders SET sent = 1 WHERE id = ?", (reminder_id,))


def cancel_reminder(reminder_id):
    """Cancel a reminder. Returns it (as a dict), or None if it doesn't exist."""
    with _connect() as conn:
        conn.execute("UPDATE reminders SET cancelled = 1 WHERE id = ?", (reminder_id,))
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
    return dict(row) if row else None


# --- #transfer memory ---
# Kept apart from #chat. No running summary here: the real memory is
# data/transfer/schools.yaml, so only the last few messages are needed.

def add_transfer_message(role, content):
    """Save one #transfer message ("user" or "assistant")."""
    with _connect() as conn:
        conn.execute(
            "INSERT INTO transfer_messages (role, content, created_at) VALUES (?, ?, ?)",
            (role, content, datetime.now().isoformat(timespec="seconds")),
        )


def get_recent_transfer_messages(limit):
    """The newest `limit` #transfer messages, oldest first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM transfer_messages ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in reversed(rows)]
