# SofiaBot

A personal Discord bot that sends me a short plan every morning. The full design is in [PLAN.md](PLAN.md).

## Files

| File | What it does |
|---|---|
| `bot.py` | The Discord bot: slash commands (`/ping`, `/plan`, `/add`, `/quote`, `/remember`, `/notes`, `/remind`, `/reminders`, `/schools`, `/school`, `/recs`), check-off buttons, the 7:00 job, the Sunday check-in, the 30-second reminder check, #chat and #transfer. |
| `db.py` | SQLite memory in `data/sofiabot.db`: plan history, goal check-offs, `/add` tasks, rollover, chat history and summary, reminders. |
| `claude.py` | The one place that calls the Claude API (used by the planner and chat). |
| `chat.py` | Answers messages in #chat using your plan, goals, class notes, calendar, updates and chat memory, and saves updates you give it. |
| `quotes.py` | Your quote list (`data/quotes.md`): picks the daily quote and saves new ones. |
| `context.py` | Reads your reference files in `data/context/` (.md, .txt, .pdf) for the planner and chat, and saves notes from "remember:" / `/remember` to `data/context/notes.md`. |
| `transfer.py` | Your transfer assistant: reads and saves `data/transfer/schools.yaml`, formats `/schools`, `/school` and `/recs`, answers #transfer and applies your updates (showing exactly what changed), and tells the planner what's still open. |
| `reminders.py` | Reminders: turns Claude's reading of "9pm" / "in 30 min" into an exact time, saves it, and words the confirmation and the ping. |
| `updates.py` | Your updates from #chat (`data/updates.md`): saves them with the date and reads the recent ones for the planner and chat. |
| `config.py` | Loads settings from `.env` so every other file reads them from one place. |
| `sources/calendar.py` | Downloads the iCal feeds and returns the upcoming events as one sorted list. |
| `sources/stocks.py` | Gets price, daily % change and headlines for each ticker in `STOCKS`. |
| `planner.py` | Asks Claude for today's priorities and goals as JSON and checks the rules. Falls back to a simple no-AI plan if anything fails. |
| `message.py` | Collects the data, calls the planner, and formats the morning message. |
| `preview.py` | Prints today's message in the terminal, without Discord. Run `python preview.py`. |
| `goals.example.md` | Template for your private `data/goals.md`. |
| `requirements.txt` | Python libraries to install. |
| `sofiabot.service` | Tells the Pi's systemd to run the bot at boot and restart it if it stops. |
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

## Deploy on the Pi

The bot runs 24/7 on the Pi as a systemd service and posts the plan every day at `PLAN_TIME` (7:00 Chicago time).

**Only one copy of the bot should run at a time.** If it's running on the Mac too, both will answer commands and post plans. Stop the Mac one (`Ctrl+C`) before starting it on the Pi.

### First-time setup

1. **On the Mac:** log in to the Pi.
   ```bash
   ssh sofialoby@100.110.90.78
   ```
2. **On the Pi:** install git and Python's venv tool, then download the code.
   ```bash
   sudo apt update
   sudo apt install -y git python3-venv
   git clone https://github.com/sofialobynicheva/sofiabot.git ~/sofiabot
   cd ~/sofiabot
   ```
3. **On the Pi:** create the venv and install the libraries. This can take several minutes on a Pi.
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
4. **On the Mac** (open a second terminal, don't ssh): copy your secrets and private data to the Pi. They're not on GitHub, so they have to be copied directly.
   ```bash
   scp ~/sofiabot/.env sofialoby@100.110.90.78:~/sofiabot/
   scp -r ~/sofiabot/data sofialoby@100.110.90.78:~/sofiabot/
   ```
   `data/` holds `goals.md` and `sofiabot.db`, so your history and the buttons on old messages carry over.
5. **On the Pi:** test it by hand first. Stop the Mac bot, then:
   ```bash
   cd ~/sofiabot
   .venv/bin/python preview.py      # should print today's plan
   .venv/bin/python bot.py          # should log in; try /ping, then Ctrl+C
   ```
6. **On the Pi:** install and start the service.
   ```bash
   sudo cp sofiabot.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now sofiabot
   ```
   `enable` makes it start at every boot; `--now` also starts it right away.

### Everyday commands (on the Pi)

| What | Command |
|---|---|
| Is it running? | `systemctl status sofiabot` |
| Watch its log live (Ctrl+C to stop watching) | `journalctl -u sofiabot -f` |
| Today's log | `journalctl -u sofiabot --since today` |
| Restart it | `sudo systemctl restart sofiabot` |
| Stop it | `sudo systemctl stop sofiabot` |

### Updating after new code is pushed

```bash
ssh sofialoby@100.110.90.78
cd ~/sofiabot
git pull
.venv/bin/pip install -r requirements.txt   # only needed if requirements.txt changed
sudo systemctl restart sofiabot
```

### Turning on #chat (one time)

1. In Discord, create a `#chat` channel in your server. Right-click it -> **Copy Channel ID**.
2. In the [Developer Portal](https://discord.com/developers/applications) -> your app -> **Bot** -> **Privileged Gateway Intents**, turn on **Message Content Intent** and click **Save Changes**. Do this *before* step 3: the bot asks for this permission once a chat channel is set, and Discord refuses to connect it if the switch is off.
3. On the Pi, add `DISCORD_CHAT_CHANNEL_ID=<the ID>` to `~/sofiabot/.env`, then `sudo systemctl restart sofiabot`.

### Turning on #transfer (one time)

1. In Discord, create a `#transfer` channel. Right-click it -> **Copy Channel ID**.
2. The Message Content intent has to be on (it already is if #chat works).
3. On the Pi, add `DISCORD_TRANSFER_CHANNEL_ID=<the ID>` to `~/sofiabot/.env`.
4. From the Mac, copy the tracker and the transfer doc (they're private, so they aren't on GitHub):
   ```bash
   ssh sofialoby@100.110.90.78 "mkdir -p ~/sofiabot/data/transfer ~/sofiabot/data/context"
   scp ~/sofiabot/data/transfer/schools.yaml sofialoby@100.110.90.78:~/sofiabot/data/transfer/
   scp ~/sofiabot/data/context/"TAMU Transfer Master.pdf" sofialoby@100.110.90.78:~/sofiabot/data/context/
   ```
5. On the Pi: `git pull`, `.venv/bin/pip install -r requirements.txt` (adds `pyyaml`), then `sudo systemctl restart sofiabot`.

After that, the Pi's `schools.yaml` is the real one: the bot changes it when you give updates in #transfer. Don't copy the Mac's version over it again or you'll lose those changes. To fix something by hand: `nano ~/sofiabot/data/transfer/schools.yaml` (no restart needed). If you break the YAML, `/schools` tells you what's wrong.

#transfer only reads context files with "transfer" in the name, so keep that word in the doc's file name.

### Adding context files (syllabi, study guides, ...)

Put `.md`, `.txt` or `.pdf` files in `data/context/` on the Pi. From the Mac:
```bash
ssh sofialoby@100.110.90.78 "mkdir -p ~/sofiabot/data/context"
scp ~/Downloads/chem-syllabus.pdf sofialoby@100.110.90.78:~/sofiabot/data/context/
```
Notes you save with "remember:" or `/remember` go into `data/context/notes.md`; check them with `/notes`, or fix one with `nano ~/sofiabot/data/context/notes.md`. They're read fresh each time, so no restart is needed. Scanned PDFs (pictures of pages) have no text; the log says so, and you can paste their text into a `.txt` file instead.

### Editing goals, quotes or .env on the Pi

Your goals and quotes now live on the Pi. Edit them there with `nano ~/sofiabot/data/goals.md`, `nano ~/sofiabot/data/quotes.md` (one quote per line, author after " - ") or `nano ~/sofiabot/data/updates.md` (to fix or delete an update) (save: Ctrl+O, Enter; quit: Ctrl+X). The bot reads them fresh each time, so no restart is needed. After editing `.env`, restart the bot.
