# SofiaBot plan

A personal Discord bot that runs 24/7 on a Raspberry Pi 5 and sends me a short plan every morning, so I always know what to work on. This file is the source of truth for what we're building. Build it in the milestones below, one at a time.

## Setup facts
- **Hardware:** Raspberry Pi 5, Raspberry Pi OS 64-bit (Debian). It lives at home on home wifi and runs 24/7.
- **Access:** SSH over Tailscale: `ssh sofialoby@100.110.90.78` (hostname `sofiapi`).
- **Development:** code is written on my Mac with Claude Code, pushed to GitHub (`sofialobynicheva/sofiabot`), then pulled onto the Pi.
- **Timezone:** America/Chicago.

## The morning message (the core feature)
Sent at 7:00 AM to a channel in my private Discord server, @mentioning me so I get a phone notification.

- **Exactly 3 goals for the day,** in priority order.
- **Each goal has 0–3 short subgoals,** and only when they add real information. No filler or redundant steps like "check your answers" or "review what you missed". Short wording.
- **No time blocks.** It's a prioritized list, not a schedule.
- **How the 3 goals get picked:**
  1. **Deadlines first:** overdue, due today, due soon, exams coming up.
  2. **Every day, one slot goes to my main long-term goal,** which is defined in my private goals file (see Data). Even on busy days it gets a small concrete step.
  3. Other goals from the goals file when school isn't urgent.
- **Stocks section:** for each ticker in the watchlist (default `NVDA`), show the price and daily % change, plus one line of news only if something notable happened. It just reports and never gives buy/sell advice.
- **"Coming up":** a short list of deadlines in the next 7 days, capped at about 5 items.
- **Tone:** short and calm. The whole point is to reduce anxiety, so never dump a giant list.

Example:
```
☀️ Morning Sofia! Tue Dec 1

1. Chem final prep (exam Fri)
   ☐ Ch. 9 practice problems
   ☐ Gas laws formula sheet
2. Math WebAssign 12 (due tonight)
3. <long-term goal step>

📈 NVDA $___ ▲1.2%
Coming up: ENGR project Fri · Math final Mon
```

## Interaction in Discord
- **Check-off buttons** for each goal and subgoal (discord.py UI buttons). Use persistent views so the buttons still work after the bot restarts.
- **Rollover:** anything not checked off feeds into the next day's planning.
- **Slash commands:**
  - `/plan`: generate and post today's plan now
  - `/add <task> [due date]`: add a one-off task
  - `/ping`: health check

## Data
- **Calendar:** Google Calendar is the master calendar. It's read through its secret iCal address, so no Google login or OAuth is needed. Support a list of iCal URLs in `.env` so a Canvas calendar feed can be added directly too. (Getting the calendar accurate is a separate job I'm doing by hand.)
- **Private goals file:** `data/goals.md`, which is gitignored. Plain text I write myself: long-term goals, the main long-term goal for the daily slot, and steps/deadlines for each.
- **Database:** SQLite at `data/sofiabot.db`, also gitignored. Stores daily plans, items, done state, and history.
- **Stocks:** a free data source (e.g. `yfinance`). If it fails, skip the section and don't crash.

## Planner
- Uses the Claude API (`anthropic` Python SDK). The model is set by `CLAUDE_MODEL` in `.env` (default `claude-sonnet-5-5`).
- **Input:** today's date, calendar events for the next 14 days, unfinished items from previous days, my `/add` tasks, and the goals file.
- **Output:** strict JSON (3 goals, each with a title, an optional short reason like "exam Fri", and subgoals; plus a coming-up list). Validate it.
- **Fallback:** if the API call or validation fails, build a simple deadline-sorted plan without AI, so a message always goes out.
- The planner's system prompt has to enforce the message rules above (3 goals, short, no redundancy, daily long-term-goal slot, deadlines first).

## Tech
- Python 3 in a venv. Libraries: `discord.py`, `anthropic`, `icalendar`, `recurring-ical-events`, `requests`, `yfinance`, `python-dotenv`.
- **One long-running process:** the Discord bot runs the 7:00 job itself with `discord.ext.tasks` (`time=` with a ZoneInfo timezone). No cron.
- **Deployed on the Pi as a systemd service** (`sofiabot.service`, `Restart=always`).
- **Secrets go in `.env`, which is never committed.** Commit a `.env.example` with these keys:
  `DISCORD_TOKEN`, `DISCORD_CHANNEL_ID`, `DISCORD_USER_ID`, `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `CALENDAR_ICAL_URLS` (comma-separated), `STOCKS` (comma-separated, default `NVDA`), `TIMEZONE`, `PLAN_TIME` (default `07:00`).
- **`.gitignore`:** `.env`, `data/`, `.venv/`, `__pycache__/`.

Suggested layout:
```
bot.py              # Discord client, slash commands, buttons, daily scheduler
planner.py          # Claude call + JSON validation + no-AI fallback
sources/calendar.py # read iCal feeds
sources/stocks.py   # watchlist prices + news
db.py               # SQLite helpers
config.py           # load .env
preview.py          # print today's plan in the terminal without sending
data/               # gitignored: goals.md, sofiabot.db
```

## Milestones (finish one, stop, and let me test before the next)
1. **Skeleton:** repo structure, `.gitignore`, `.env.example`, `requirements.txt`, README. The bot comes online in my server and answers `/ping`. Run it on my Mac.
2. **Calendar:** read the iCal feeds. `python preview.py` prints the deadlines for the next 14 days.
3. **Planner + message:** Claude planner, fallback, stocks, and message formatting. `/plan` posts the plan, and `preview.py` prints it.
4. **Buttons + memory:** check-off buttons, SQLite state, rollover, and `/add`.
5. **Deploy:** the 7:00 daily job, the systemd service, and setup on the Pi (clone, venv, `.env`), with step-by-step instructions for me.
6. **Later, maybe:** a small web dashboard on the Pi for editing goals and tasks.

## Rules for building this
- I want to understand my own project. Explain what each file does and why, and keep the code simple and well commented.
- Never commit secrets or personal data.
- Don't add features that aren't in this plan without asking me first.
