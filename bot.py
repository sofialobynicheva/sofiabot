"""
bot.py: the Discord bot itself.

Run it with:  python bot.py

It answers /ping, /plan, /add, /quote, /remember and /notes, handles the check-off buttons
under each plan, posts the morning plan every day at PLAN_TIME (7:00),
and talks with you in the #chat channel.
"""

import asyncio
from datetime import datetime, time
from typing import Optional
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import tasks

import chat
import config
import context
import db
import message
import quotes

# "Intents" tell Discord which events the bot wants to receive.
# The defaults are enough for slash commands and buttons.
intents = discord.Intents.default()
# Reading normal messages (for #chat) needs the "Message Content" intent.
# It's only requested when a chat channel is set, because Discord refuses
# to connect a bot that asks for it before it's switched on in the
# Developer Portal.
intents.message_content = config.DISCORD_CHAT_CHANNEL_ID is not None

# The client is the connection to Discord.
client = discord.Client(intents=intents)

# The command tree holds the slash commands (/ping, /plan, /add, ...).

# Echoed text (saved notes, quotes) should never ping anyone, even if it
# contains @everyone or a mention.
NO_PINGS = discord.AllowedMentions.none()
tree = app_commands.CommandTree(client)


# --- Check-off buttons ---

class GoalButton(discord.ui.DynamicItem[discord.ui.Button], template=r"goal:(?P<item_id>\d+)"):
    """
    One numbered button per goal in "today's goals". Grey = not done,
    green = done. Clicking it toggles the goal.

    Why "DynamicItem": every button has an ID like "goal:42", where 42 is
    the goal's row in the database. After a restart, discord.py matches
    clicks on old messages against the pattern above and rebuilds the
    button from the database, so buttons keep working forever.
    """

    def __init__(self, item_id, number, done):
        super().__init__(
            discord.ui.Button(
                label=str(number),
                style=discord.ButtonStyle.success if done else discord.ButtonStyle.secondary,
                custom_id=f"goal:{item_id}",
            )
        )
        self.item_id = item_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        """Called by discord.py when a button is clicked: rebuild it from its ID."""
        item_id = int(match["item_id"])
        goal = db.get_item(item_id)
        if goal is None:
            return cls(item_id, 0, False)  # unknown goal; callback says so
        return cls(item_id, goal["number"], goal["done"])

    async def callback(self, interaction):
        """Runs when the button is clicked."""
        before = db.get_item(self.item_id)
        if before is None:
            await interaction.response.send_message(
                "can't find that goal anymore (was the database reset?)", ephemeral=True
            )
            return
        after = db.toggle_item(self.item_id)

        # Cross out (or un-cross) the goal's line in the message text.
        old_line = message.goal_line(before["number"], before["text"], before["is_min"], before["done"])
        new_line = message.goal_line(after["number"], after["text"], after["is_min"], after["done"])
        content = message.replace_goal_line(interaction.message.content, old_line, new_line)

        # Redraw all the buttons so the clicked one changes color.
        view = goal_buttons(db.get_plan_items(after["plan_id"]))
        await interaction.response.edit_message(content=content, view=view)


def goal_buttons(items):
    """Build the row(s) of buttons for a plan's goal items."""
    # timeout=None: the buttons never expire.
    view = discord.ui.View(timeout=None)
    for item in items:
        view.add_item(GoalButton(item["id"], item["number"], item["done"]))
    return view


# Tell discord.py to route clicks on any "goal:<id>" button to GoalButton,
# including buttons on messages sent before the bot restarted.
client.add_dynamic_items(GoalButton)


# --- Slash commands ---

@tree.command(name="ping", description="Check that SofiaBot is alive")
async def ping(interaction: discord.Interaction):
    # client.latency is the delay to Discord in seconds; show it in ms.
    ms = round(client.latency * 1000)
    await interaction.response.send_message(f"🏓 Pong! ({ms} ms)")


async def make_plan_post():
    """
    Make today's plan, save it, and return (message text, buttons).
    Used by both /plan and the 7:00 AM job.
    """
    # make_today() is slow, ordinary (not async) code. Running it in a
    # separate thread keeps the bot responsive while it works.
    data = await asyncio.to_thread(message.make_today)
    # Save the plan so the buttons, rollover and history work.
    items = db.save_plan(data["today"], data["plan"])
    text = message.format_message(
        data["plan"], data["events"], data["stock_quotes"], data["today"],
        config.DISCORD_USER_ID, data["daily_quote"],
    )
    return text, goal_buttons(items)


@tree.command(name="plan", description="Make and post today's plan now")
async def plan(interaction: discord.Interaction):
    # Building the plan takes a few seconds, but Discord expects a reply
    # within 3. defer() shows "SofiaBot is thinking..." to buy time.
    await interaction.response.defer(thinking=True)
    try:
        text, view = await make_plan_post()
        await interaction.followup.send(text, view=view)
    except Exception as error:
        # Without this, a crash would leave Discord "thinking" forever.
        print(f"/plan failed: {error!r}")
        await interaction.followup.send(f"sorry, making the plan failed: {error}")


@tree.command(name="add", description="Add a one-off task for the planner")
@app_commands.describe(
    task="what to do, e.g. email prof about the lab",
    due="when it's due, e.g. fri or dec 3 (optional)",
)
async def add(interaction: discord.Interaction, task: str, due: Optional[str] = None):
    today = datetime.now(ZoneInfo(config.TIMEZONE)).date()
    due = (due or "").strip()
    db.add_task(task.strip(), due, today)
    due_text = f" (due {due})" if due else ""
    await interaction.response.send_message(f"added: {task.strip()}{due_text}")


@tree.command(name="quote", description="Save a quote to your list")
@app_commands.describe(text="the quote", author="who said it (optional)")
async def quote(interaction: discord.Interaction, text: str, author: Optional[str] = None):
    line = quotes.add_quote(text, author or "")
    await interaction.response.send_message(f"saved: {line}")


def today_local():
    """Today's date in your timezone."""
    return datetime.now(ZoneInfo(config.TIMEZONE)).date()


def note_confirmation(text):
    """What the bot says after saving a note: the date plus the exact text."""
    quoted = "\n".join(f"> {line}" if line else ">" for line in text.split("\n"))
    return f"saved to notes ({today_local().isoformat()}):\n{quoted}"


@tree.command(name="remember", description="Save something permanently to your notes, word for word")
@app_commands.describe(text="what to remember")
async def remember(interaction: discord.Interaction, text: str):
    if not text.strip():
        await interaction.response.send_message("nothing to save", ephemeral=True)
        return
    saved = context.add_note(text, today_local())
    chunks = split_for_discord(note_confirmation(saved))
    await interaction.response.send_message(chunks[0], allowed_mentions=NO_PINGS)
    for chunk in chunks[1:]:
        await interaction.followup.send(chunk, allowed_mentions=NO_PINGS)


@tree.command(name="notes", description="Show everything in your notes")
async def notes(interaction: discord.Interaction):
    text = context.read_notes()
    if not text:
        await interaction.response.send_message(
            'no notes yet. start a message in #chat with "remember:" or use /remember'
        )
    elif len(text) <= 1900:
        await interaction.response.send_message(text, allowed_mentions=NO_PINGS)
    else:
        # Too long for one message: send the file itself.
        await interaction.response.send_message(
            "your notes are long, so here's the file:",
            file=discord.File(config.NOTES_FILE, filename="notes.md"),
        )


# --- #chat ---

def split_for_discord(text, limit=2000):
    """Discord messages max out at 2000 characters; split longer replies at line breaks."""
    chunks = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut <= 0:
            cut = limit  # one huge line: cut it anywhere
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    chunks.append(text)
    return chunks


@client.event
async def on_message(msg: discord.Message):
    """Runs for every message the bot can see. Only #chat messages from you get answered."""
    if config.DISCORD_CHAT_CHANNEL_ID is None or msg.channel.id != config.DISCORD_CHAT_CHANNEL_ID:
        return
    if msg.author.bot:
        return  # never answer bots, including itself
    if config.DISCORD_USER_ID and str(msg.author.id) != config.DISCORD_USER_ID:
        return  # only you can use chat (each answer costs a Claude call)
    text = msg.content.strip()
    if not text:
        return

    # "remember: ..." saves the rest word for word to notes.md instead of chatting.
    if text.lower().startswith("remember:"):
        note = text[len("remember:"):]
        if note.strip():
            saved = context.add_note(note, today_local())
            for chunk in split_for_discord(note_confirmation(saved)):
                await msg.channel.send(chunk, allowed_mentions=NO_PINGS)
        else:
            await msg.channel.send("put what to remember after the colon, like: remember: i want to take calc 3 in the summer")
        return

    # "add quote: stay hungry - steve jobs" saves a quote instead of chatting.
    if text.lower().startswith("add quote:"):
        quote_text, author = quotes.parse_quote(text[len("add quote:"):])
        if quote_text:
            line = quotes.add_quote(quote_text, author)
            await msg.channel.send(f"saved: {line}")
        else:
            await msg.channel.send("put the quote after the colon, like: add quote: done is better than perfect")
        return

    # Show "SofiaBot is typing..." while Claude thinks.
    async with msg.channel.typing():
        try:
            # chat.reply() is slow, ordinary code, so it runs in a separate thread.
            answer, saved = await asyncio.to_thread(chat.reply, text)
            if saved:
                # Show exactly what went into data/updates.md.
                answer += f"\n-# saved update: {saved.lstrip('- ')}"
        except Exception as error:
            print(f"Chat failed: {error!r}")
            answer = f"sorry, couldn't answer that: {error}"
    for chunk in split_for_discord(answer):
        await msg.channel.send(chunk)


# --- The 7:00 AM job ---

def time_of_day(text):
    """Turn "07:00" into a time of day in your timezone."""
    hour, minute = text.split(":")
    return time(int(hour), int(minute), tzinfo=ZoneInfo(config.TIMEZONE))


@tasks.loop(time=time_of_day(config.PLAN_TIME))
async def morning_plan():
    """
    discord.py runs this every day at PLAN_TIME, inside the bot itself,
    so there's no cron. Because the time has a timezone, it stays at
    7:00 Chicago time through daylight saving changes.
    """
    print("Posting the morning plan")
    channel = client.get_channel(config.DISCORD_CHANNEL_ID)
    if channel is None:
        print("Can't find DISCORD_CHANNEL_ID, so no morning plan today.")
        return
    # Catch every error: an uncaught error would stop this loop for good,
    # and there'd be no plan tomorrow either.
    try:
        text, view = await make_plan_post()
        await channel.send(text, view=view)
    except Exception as error:
        print(f"Morning plan failed: {error!r}")
        try:
            await channel.send(f"sorry, the morning plan failed: {error}. try /plan")
        except Exception:
            pass  # e.g. Discord is unreachable; the error is already printed


# --- The Sunday check-in ---

@tasks.loop(time=time_of_day(config.CHECKIN_TIME))
async def sunday_checkin():
    """
    Runs every day at CHECKIN_TIME but only does something on Sundays:
    posts a short check-in in #chat asking for new grades, upcoming exams
    and anything that changed. Your answers become updates for the planner.
    """
    if datetime.now(ZoneInfo(config.TIMEZONE)).weekday() != 6:  # 6 = Sunday
        return
    if config.DISCORD_CHAT_CHANNEL_ID is None:
        print("Skipping the Sunday check-in: chat is off")
        return
    channel = client.get_channel(config.DISCORD_CHAT_CHANNEL_ID)
    if channel is None:
        print("Can't find DISCORD_CHAT_CHANNEL_ID, so no check-in this week.")
        return
    print("Posting the Sunday check-in")
    # Same as the morning job: an uncaught error would stop this loop for good.
    try:
        text = await asyncio.to_thread(chat.weekly_checkin)
        mention = f"<@{config.DISCORD_USER_ID}> " if config.DISCORD_USER_ID else ""
        for chunk in split_for_discord(mention + text):
            await channel.send(chunk)
    except Exception as error:
        print(f"Sunday check-in failed: {error!r}")


# --- Startup ---

@client.event
async def on_ready():
    """Runs once the bot has connected to Discord (and again after reconnects)."""
    print(f"Logged in as {client.user}")

    # Start the daily job. on_ready can run more than once (after a
    # reconnect), so only start it if it isn't running yet.
    if not morning_plan.is_running():
        morning_plan.start()
        print(f"Morning plan scheduled daily at {config.PLAN_TIME} ({config.TIMEZONE})")
    if not sunday_checkin.is_running():
        sunday_checkin.start()
        print(f"Sunday check-in scheduled at {config.CHECKIN_TIME}")
    if config.DISCORD_CHAT_CHANNEL_ID:
        print(f"Chat is on in channel {config.DISCORD_CHAT_CHANNEL_ID}")
    else:
        print("Chat is off (no DISCORD_CHAT_CHANNEL_ID in .env)")

    # Find your server through the channel ID in .env.
    channel = client.get_channel(config.DISCORD_CHANNEL_ID)
    if channel is None:
        print("Can't find DISCORD_CHANNEL_ID. Is the bot in that server?")
        return

    # Register the slash commands with your server. Registering with one
    # server shows them right away; registering globally can take up to an hour.
    guild = channel.guild
    tree.copy_global_to(guild=guild)
    synced = await tree.sync(guild=guild)
    print(f"Synced {len(synced)} slash command(s) to server: {guild.name}")


# Start the bot. This keeps running until you press Ctrl+C.
client.run(config.DISCORD_TOKEN)
