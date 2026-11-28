"""
quotes.py: your quote list (data/quotes.md) and the daily quote.

data/quotes.md has one quote per line, optionally with the author after
" - ", like:
    stay hungry, stay foolish - steve jobs
    done is better than perfect
Blank lines and lines starting with "#" are ignored, so you can add a
heading or notes. You can edit it by hand, or add to it with /quote or
"add quote: ..." in #chat.
"""

import os
import random

import config

# About 1 day in 3, the daily quote is Claude's own original line.
CLAUDE_LINE_CHANCE = 1 / 3


def read_quotes():
    """Return the quotes in data/quotes.md as a list of lines ([] if none)."""
    if not os.path.exists(config.QUOTES_FILE):
        return []
    with open(config.QUOTES_FILE, encoding="utf-8") as f:
        lines = [line.strip() for line in f]
    return [line for line in lines if line and not line.startswith("#")]


def pick_daily_quote(original_line):
    """
    Choose the line that ends the morning message.
    original_line is Claude's own line from the plan ("" if Claude was
    unavailable). Returns "" if there's nothing to show.
    """
    saved = read_quotes()
    # Use Claude's line about 1 day in 3, or always if the list is empty.
    use_claude = not saved or random.random() < CLAUDE_LINE_CHANCE
    if use_claude and original_line:
        return original_line
    if saved:
        return random.choice(saved)
    return ""  # empty list and no Claude line: skip the quote


def parse_quote(text):
    """
    Split "stay hungry - steve jobs" into ("stay hungry", "steve jobs").
    Uses the last " - ", so a quote that contains " - " keeps it.
    Returns (text, "") if there's no author.
    """
    if " - " in text:
        quote, author = text.rsplit(" - ", 1)
        return quote.strip(), author.strip()
    return text.strip(), ""


def add_quote(text, author=""):
    """Append one quote to data/quotes.md. Returns the line that was saved."""
    # Keep it on one line, since the file has one quote per line.
    text = " ".join(text.split())
    author = " ".join(author.split())
    line = f"{text} - {author}" if author else text
    os.makedirs(os.path.dirname(config.QUOTES_FILE), exist_ok=True)
    # If you edited the file by hand and the last line has no line break,
    # add one first so the new quote doesn't get glued onto it.
    needs_newline = False
    if os.path.exists(config.QUOTES_FILE) and os.path.getsize(config.QUOTES_FILE) > 0:
        with open(config.QUOTES_FILE, "rb") as f:
            f.seek(-1, os.SEEK_END)
            needs_newline = f.read(1) != b"\n"
    with open(config.QUOTES_FILE, "a", encoding="utf-8") as f:
        f.write(("\n" if needs_newline else "") + line + "\n")
    return line
