# SofiaBot plan

A personal Discord bot that runs 24/7 on a Raspberry Pi 5 and sends me a short plan every morning, so I always know what to work on. This file is the source of truth for what we're building. Build it in the milestones below, one at a time.

## Setup facts
- **Hardware:** Raspberry Pi 5, Raspberry Pi OS 64-bit (Debian). It lives at home on home wifi and runs 24/7.
- **Access:** SSH over Tailscale: `ssh sofialoby@100.110.90.78` (hostname `sofiapi`).
- **Development:** code is written on my Mac with Claude Code, pushed to GitHub (`sofialobynicheva/sofiabot`), then pulled onto the Pi.
- **Timezone:** America/Chicago.

## The morning message (the core feature)
Sent at 7:00 AM to a channel in my private Discord server, @mentioning me so I get a phone notification.

- **Voice:** written like me. Casual, lowercase is fine, short, like my own to-do lists. No emojis. Not corporate, not cringe. The whole point is to reduce anxiety, so never dump a giant list.
- **Sections, in order:**
  1. **Header:** the date, plus a short note if it's a special day (like a redefined day).
  2. **"today":** my classes with times (from the calendar's repeating events) plus anything due today. Built straight from the calendar, not by Claude, so times are exact.
  3. **"top 3 priorities":** the 3 things that matter most right now, each with a why of about 5 words (exam soon, grade at risk, big deadline). The planner actually analyzes: on heavy exam days all 3 are exams and side projects drop out. It uses the "Class notes" section of `data/goals.md` (grading policies, scores so far) to judge what matters most. My long-term goal (transfer) only gets a slot when it's actually urgent.
  4. **"today's goals":** small concrete tasks for TODAY that say what to actually do ("chem practice exam 2, first half", not "chem exam prep"). Tasks are sized from the real resources listed in my class notes (practice exams, problem sets, chapters, webassigns), never invented numbers. Never invent resources that aren't in my notes or context files, never assume progress I haven't reported, and no vague goals like "redo quiz 6 problems" unless it knows what that means. If it doesn't know, it asks (section 5) instead of guessing. Max about 6. No filler or redundant steps like "check your answers" or "review what you missed". The 2-3 goals that make today count if done (the "minimum to call today productive") are marked "(min)" in place, not repeated as a separate list.
  5. **"questions for you":** only when the planner needed something it couldn't find (which problems, what's on an exam). 0-2 short questions; I answer in #chat and the answers become updates.
  6. **Stocks line:** for each ticker in the watchlist (default `NVDA`), the price and daily % change, plus a short note only if something notable happened. No emoji. It just reports and never gives buy/sell advice.
- **"heads up":** exactly one item, only if a big exam or deadline is within 7 days and isn't already mentioned. (There's no "coming up" list.)

Example:
```
tue dec 1 · redefined day, thursday schedule

today
9:30 am  chem 1411
1:00 pm  engr 1201
math webassign 12 due 11:59 pm

top 3 priorities
1. engr exam (thu, 25% of grade)
2. chem final (fri, grade at risk)
3. math webassign 12 (due tonight)

today's goals
- engr practice exam 2, first half (min)
- chem ch. 9 problems 1-15
- gas laws formula sheet
- finish webassign 12 (min)

NVDA $___ +1.2%
heads up: math final mon
```

## Interaction in Discord
- **Check-off buttons** for each of today's goals (discord.py UI buttons). Use persistent views so the buttons still work after the bot restarts.
- **Rollover:** anything not checked off feeds into the next day's planning.
- **Slash commands:**
  - `/plan`: generate and post today's plan now
  - `/add <task> [due date]`: add a one-off task
  - `/ping`: health check
  - `/quote <text> [author]`: save a quote to my list (milestone 6)
  - `/remember <text>`: save a permanent note to `data/context/notes.md` (milestone 6)
  - `/notes`: show everything in `notes.md` (milestone 6)
  - `/remind <when> <what>`: set a reminder (milestone 6)
  - `/reminders`: show upcoming reminders and cancel one (milestone 6)
  - `/schools`: every transfer school with a deadline countdown (milestone 7)
  - `/school <name>`: one school's full checklist (milestone 7)
  - `/recs`: rec letter status (milestone 7)

## Data
- **Calendar:** Google Calendar is the master calendar. It's read through its secret iCal address, so no Google login or OAuth is needed. Support a list of iCal URLs in `.env` so a Canvas calendar feed can be added directly too. (Getting the calendar accurate is a separate job I'm doing by hand.)
- **Private goals file:** `data/goals.md`, which is gitignored. Plain text I write myself: long-term goals, the main long-term goal, steps/deadlines for each, and a "Class notes" section (grading policies, scores so far per class).
- **Grades:** Canvas access tokens are disabled at my school, so there's no grade fetching. The class notes in `data/goals.md` are the grade source.
- **Context folder (milestone 6):** `data/context/`, gitignored. Syllabi, study guides, exam topic lists and my transfer doc as `.md`, `.txt` or `.pdf` (PDF text is read with `pypdf`; scanned PDFs have no text). The planner, chat and the Sunday check-in all read it. It's sent with prompt caching so back-to-back chat messages stay cheap.
- **Updates file (milestone 6):** `data/updates.md`, gitignored. Dated lines from what I tell the bot in #chat (scores, finished work, how I'm feeling, schedule changes), like `- 2026-11-28: chem exam 2: 85`.
- **Quotes file (milestone 6):** `data/quotes.md`, gitignored. My own list of quotes, one per line, with an optional author. I can edit it by hand, or add to it with `/quote` or "add quote: ..." in #chat.
- **Database:** SQLite at `data/sofiabot.db`, also gitignored. Stores daily plans, items, done state, and history, plus chat messages and the chat summary (milestone 6).
- **Transfer tracker (milestone 7):** `data/transfer/schools.yaml`, gitignored. One entry per school plus the rec letter list; see milestone 7.
- **Stocks:** a free data source (e.g. `yfinance`). If it fails, skip the section and don't crash.

## Planner
- Uses the Claude API (`anthropic` Python SDK). The model is set by `CLAUDE_MODEL` in `.env` (default `claude-sonnet-5-5`).
- **Input:** today's date, calendar events for the next 14 days, unfinished items from previous days, my `/add` tasks, my updates from the last 14 days, the goals file, the context folder, and what's still open in the transfer tracker (milestone 7). Updates are newer than the goals file, so they win when they disagree; a "sick, go easy" update makes that day's plan lighter.
- **Output:** strict JSON: a day note, exactly 3 priorities (title + short why), today's goals (max ~6), which 2-3 goals are the minimum (shown as "(min)"), an optional heads-up, and stock notes. Validate it.
- **Fallback:** if the API call or validation fails, build a simple deadline-sorted plan without AI in the same format, so a message always goes out.
- The planner's system prompt has to enforce the message rules above (my voice, exactly 3 priorities, concrete tasks, no redundancy, grade-aware analysis, long-term goal only when urgent).

## Tech
- Python 3 in a venv. Libraries: `discord.py`, `anthropic`, `icalendar`, `recurring-ical-events`, `requests`, `yfinance`, `python-dotenv`, `pypdf`, `pyyaml` (milestone 7).
- **One long-running process:** the Discord bot runs the 7:00 job itself with `discord.ext.tasks` (`time=` with a ZoneInfo timezone). No cron.
- **Deployed on the Pi as a systemd service** (`sofiabot.service`, `Restart=always`).
- **Secrets go in `.env`, which is never committed.** Commit a `.env.example` with these keys:
  `DISCORD_TOKEN`, `DISCORD_CHANNEL_ID`, `DISCORD_USER_ID`, `DISCORD_CHAT_CHANNEL_ID` (optional), `DISCORD_TRANSFER_CHANNEL_ID` (optional, milestone 7), `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `CALENDAR_ICAL_URLS` (comma-separated), `STOCKS` (comma-separated, default `NVDA`), `TIMEZONE`, `PLAN_TIME` (default `07:00`), `CHECKIN_TIME` (default `18:00`).
- **`.gitignore`:** `.env`, `data/`, `.venv/`, `__pycache__/`.

Suggested layout:
```
bot.py              # Discord client, slash commands, buttons, daily scheduler
planner.py          # Claude call + JSON validation + no-AI fallback
sources/calendar.py # read iCal feeds
sources/stocks.py   # watchlist prices + news
db.py               # SQLite helpers
transfer.py         # #transfer assistant, /schools /school /recs, tracker summary for the planner
config.py           # load .env
preview.py          # print today's plan in the terminal without sending
data/               # gitignored: goals.md, sofiabot.db, context/, transfer/schools.yaml
```

## Milestones (finish one, stop, and let me test before the next)
1. **Skeleton:** repo structure, `.gitignore`, `.env.example`, `requirements.txt`, README. The bot comes online in my server and answers `/ping`. Run it on my Mac.
2. **Calendar:** read the iCal feeds. `python preview.py` prints the deadlines for the next 14 days.
3. **Planner + message:** Claude planner, fallback, stocks, and message formatting. `/plan` posts the plan, and `preview.py` prints it.
4. **Buttons + memory:** check-off buttons on today's goals, SQLite state, rollover, and `/add`.
5. **Deploy:** the 7:00 daily job, the systemd service, and setup on the Pi (clone, venv, `.env`), with step-by-step instructions for me.
6. **Daily quote + chat:**
   - **Daily quote** at the very end of the morning message. Mix two sources: about 2 days in 3, a quote from my list in `data/quotes.md`; about 1 day in 3, a short original line written by Claude. Claude's lines are never made-up quotes attributed to a real person. If the list is missing or empty, always use a Claude line. If Claude is unavailable, use the list, or skip the quote if the list is empty too.
   - **`/quote <text> [author]`** saves a quote from Discord by appending it to `data/quotes.md`. The bot confirms it was saved.
   - **#chat channel** where I can talk to the bot. It answers using today's plan, `data/goals.md` (including the class notes) and the calendar, in the same casual voice as the morning message. It only replies in that channel. Saying "add quote: ..." there saves that quote to `data/quotes.md`, same as `/quote`; text after " - " is the author ("add quote: stay hungry - steve jobs"). This needs a new `.env` key, `DISCORD_CHAT_CHANNEL_ID`, and the Message Content intent turned on in the Discord Developer Portal so the bot can read my messages.
   - **Updates in #chat:** when I tell it things like "chem exam 2 was an 85", "finished ch 11" or "i'm sick today, go easy", it saves a short dated line to `data/updates.md` and shows me exactly what it saved. Questions and small talk aren't saved. The planner and chat read the last 14 days of updates.
   - **Chat knows the plan:** it sees today's plan with which goals are checked off, the plan's questions, my recent updates, the context folder, the goals file and the calendar. If it doesn't know something, it says so and asks instead of guessing.
   - **Permanent notes:** a #chat message starting with "remember:" (or `/remember`) saves the rest word for word to `data/context/notes.md` under the date. No summarizing and no 14-day limit; since it's in the context folder, the planner and chat always read it. The bot confirms by echoing exactly what was saved. `/notes` shows the whole file (as an attachment if it's long).
   - **Reminders:** in #chat I can say "remind me at 9pm to do packback", "remind me in 30 min to switch laundry" or "remind me tomorrow at 2 to email onica", or use `/remind`. Claude reads the time (minutes for relative times, a Chicago date and time otherwise) and the code does the math. The bot confirms from the saved time ("ok, 9:00 pm tonight: do packback") so I can catch a misread. Reminders are stored in SQLite, checked every 30 seconds, and ping me in #chat. If the Pi was off when one was due, it's sent as soon as the bot is back, marked late. `/reminders` lists upcoming ones with a dropdown to cancel one.
   - **Sunday check-in:** every Sunday at `CHECKIN_TIME` (default 6pm), the bot posts a short check-in in #chat asking for new grades (naming last week's exams that have no score yet), upcoming exams that aren't on the calendar, and anything that changed. My answers become updates. If Claude is unavailable, it posts a fixed version.
   - **Chat memory:** chat remembers previous conversations. Messages are saved in the SQLite database in `data/` (gitignored). Each reply sends Claude only the recent messages plus a short running summary of older ones, so it stays cheap. The summary is updated as messages age out of the recent window.
7. **Transfer assistant:** a `#transfer` channel where the same bot acts as my transfer assistant, with its own data and its own chat memory. Needs a new `.env` key, `DISCORD_TRANSFER_CHANNEL_ID`, and the same Message Content intent as #chat.
   - **Part 1 (build now):**
     1. **Schools file:** `data/transfer/schools.yaml` (gitignored). One entry per school (UT Austin, Georgia Tech, Michigan, CMU, Cornell, MIT, Stanford, UMD) with the deadline (plus other dates like document deadlines), portal, fee, application status (not started / in progress / submitted), required courses with a status each (done / in progress / missing / need to confirm), and a checklist (essays, recs, transcripts, AP scores, ACT, course descriptions, other docs), each done or not done. Seeded from my transfer doc; anything the doc doesn't say is "need to confirm".
     2. **Rec letter tracker** in the same file: who, which class, the date I asked, status (not asked / asked / agreed / submitted) and which schools.
     3. **Commands:** `/schools` (overview, soonest deadline first, with countdowns), `/school <name>` (full checklist), `/recs` (rec letter status).
     4. **Talking in #transfer:** I can ask questions and give updates like "submitted michigan app", "onica agreed to write a rec" or "sent act to cmu". Claude says which changes it means; the code checks each against the file, applies it, and writes the confirmation itself, so the bot shows exactly what changed ("Michigan application: not started -> submitted") and refuses anything that doesn't match the file. Answers come from `schools.yaml` and the transfer doc in `data/context/`. If it doesn't know, it asks instead of guessing.
     5. **Morning planner:** reads `schools.yaml`. When transfer is urgent, the transfer slot is the single most urgent unfinished item (named concretely, like "ask onica for michigan rec"), not "work on transfer apps".
   - **Part 2 (later, don't build yet):**
     - **Essay helper:** I paste a draft in #transfer, and it tells me exactly what to fix for that school's prompt.
     - **LinkedIn outreach log:** a list of people I've reached out to on LinkedIn (who, where they are, when, status), kept in `data/transfer/`.
8. **Later, maybe:** a small web dashboard on the Pi for editing goals and tasks.

## Rules for building this
- I want to understand my own project. Explain what each file does and why, and keep the code simple and well commented.
- Never commit secrets or personal data.
- Don't add features that aren't in this plan without asking me first.
