# SofiaBot

A personal Discord bot that sends me a short plan every morning. The full design is in [PLAN.md](PLAN.md).

## Files

| File | What it does |
|---|---|
| `bot.py` | The Discord bot: slash commands (`/ping`, `/plan`, `/add`) and the check-off buttons. |
| `db.py` | SQLite memory in `data/sofiabot.db`: plan history, goal check-offs, `/add` tasks, rollover. |
| `config.py` | Loads settings from `.env` so every other file reads them from one place. |
| `sources/calendar.py` | Downloads the iCal feeds and returns the upcoming events as one sorted list. |
| `sources/stocks.py` | Gets price, daily % change and headlines for each ticker in `STOCKS`. |
| `planner.py` | Asks Claude for today's priorities and goals as JSON and checks the rules. Falls back to a simple no-AI plan if anything fails. |
| `message.py` | Collects the data, calls the planner, and formats the morning message. |
| `preview.py` | Prints today's message in the terminal, without Discord. Run `python preview.py`. |
| `goals.example.md` | Template for your private `data/goals.md`. |
| `requirements.txt` | Python libraries to install. |
| `.env.example` | Template for `.env`, which holds the secrets. Copy it and fill it in. |
| `.gitignore` | Keeps `.env`, `data/`, `.venv/` and caches out of git. |

## Run it on the Mac

```bash
cd ~/sofiabot
python3 -m venv .venv          # one time: create the virtual environment
source .venv/bin/activate      # every new terminal: turn it on
pip install -r requirements.txt
cp .env.example .env           # one time, then fill in .env
python bot.py
```

Stop the bot with `Ctrl+C`.
