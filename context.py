"""
context.py: reads your reference files in data/context/.

Drop syllabi, study guides, exam topic lists, your transfer doc, etc.
into data/context/ (gitignored, so they stay private) as .md, .txt or
.pdf. The planner, chat and the Sunday check-in all get their text.

PDFs are turned into text with pypdf. A scanned PDF (a picture of a page)
has no text in it, so it shows up as empty; save those as text instead.

Files are re-read only when they change, so a big PDF isn't converted
again on every chat message.

data/context/notes.md holds what you asked the bot to remember with
"remember: ..." in #chat or /remember. Each note is saved word for word
under its date, kept forever (no 14-day limit like updates), and read
like any other context file.
"""

import os

from pypdf import PdfReader

import config

READABLE = (".md", ".txt", ".pdf")
# Above roughly this many characters (~50,000 words), every plan and chat
# message gets noticeably more expensive, so the log warns about it.
WARN_CHARS = 300_000

# Remembered text for each file: path -> (time it was last changed, text)
_cache = {}


def _read_file(path):
    """Return one file's text, re-using the remembered copy if it hasn't changed."""
    changed = os.path.getmtime(path)
    if path in _cache and _cache[path][0] == changed:
        return _cache[path][1]
    if path.lower().endswith(".pdf"):
        pages = PdfReader(path).pages
        text = "\n".join(page.extract_text() or "" for page in pages)
    else:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    _cache[path] = (changed, text)
    return text


def read_context(name_contains=""):
    """
    All context files as one block of text, each under its file name.
    With name_contains, only files whose name contains that text (any
    case), e.g. "transfer" for #transfer.
    Returns "" if the folder is missing or empty. Never raises: a file
    that can't be read is skipped with a warning.
    """
    folder = config.CONTEXT_DIR
    if not os.path.isdir(folder):
        return ""
    parts = []
    # Sorted, so the text comes out the same every time (needed for caching).
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not os.path.isfile(path) or not name.lower().endswith(READABLE):
            continue
        if name_contains.lower() not in name.lower():
            continue
        try:
            text = _read_file(path).strip()
        except Exception as error:
            print(f"Warning: couldn't read context file {name}: {error}")
            continue
        if not text:
            print(f"Warning: no text in context file {name} (a scanned PDF?)")
            continue
        parts.append(f"=== {name} ===\n{text}")

    combined = "\n\n".join(parts)
    if len(combined) > WARN_CHARS:
        print(f"Warning: context files are large ({len(combined):,} characters); "
              "each plan and chat message costs more")
    return combined


# --- notes.md: things you asked the bot to remember ---

def add_note(text, today):
    """
    Save one note to data/context/notes.md exactly as written, under a
    date heading. Returns the text that was saved.
    """
    text = text.strip()  # only the spaces around it; the words stay as-is
    os.makedirs(os.path.dirname(config.NOTES_FILE), exist_ok=True)
    # A blank line between notes, so each date heading stands out.
    has_notes = os.path.exists(config.NOTES_FILE) and os.path.getsize(config.NOTES_FILE) > 0
    with open(config.NOTES_FILE, "a", encoding="utf-8") as f:
        f.write(("\n" if has_notes else "") + f"### {today.isoformat()}\n{text}\n")
    return text


def read_notes():
    """The whole notes file as text, or "" if there are no notes yet."""
    if not os.path.exists(config.NOTES_FILE):
        return ""
    with open(config.NOTES_FILE, encoding="utf-8") as f:
        return f.read().strip()
