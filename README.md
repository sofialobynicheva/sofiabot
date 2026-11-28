# SofiaBot

A personal Discord bot that sends me a short plan every morning. The full design is in [PLAN.md](PLAN.md).

## Files

| File | What it does |
|---|---|
| `bot.py` | The Discord bot: logs in and handles slash commands (right now just `/ping`). |
| `config.py` | Loads settings from `.env` so every other file reads them from one place. |
| `sources/calendar.py` | Downloads the iCal feeds and returns the upcoming events as one sorted list. |
| `preview.py` | Prints the upcoming events in the terminal, without Discord. Run `python preview.py`. |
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
