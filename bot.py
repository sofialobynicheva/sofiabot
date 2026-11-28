"""
bot.py: the Discord bot itself.

Run it with:  python bot.py

Right now it answers /ping and /plan. Later milestones add /add, the
check-off buttons and the 7:00 AM daily job here.
"""

import asyncio

import discord
from discord import app_commands

import config
import message

# "Intents" tell Discord which events the bot wants to receive.
# The defaults are enough for slash commands.
intents = discord.Intents.default()

# The client is the connection to Discord.
client = discord.Client(intents=intents)

# The command tree holds the slash commands (/ping, and later /plan and /add).
tree = app_commands.CommandTree(client)


@tree.command(name="ping", description="Check that SofiaBot is alive")
async def ping(interaction: discord.Interaction):
    # client.latency is the delay to Discord in seconds; show it in ms.
    ms = round(client.latency * 1000)
    await interaction.response.send_message(f"🏓 Pong! ({ms} ms)")


@tree.command(name="plan", description="Make and post today's plan now")
async def plan(interaction: discord.Interaction):
    # Building the plan takes a few seconds, but Discord expects a reply
    # within 3. defer() shows "SofiaBot is thinking..." to buy time.
    await interaction.response.defer(thinking=True)
    # build_morning_message() is slow, ordinary (not async) code. Running it
    # in a separate thread keeps the bot responsive while it works.
    try:
        text = await asyncio.to_thread(message.build_morning_message)
    except Exception as error:
        # Without this, a crash would leave Discord "thinking" forever.
        print(f"/plan failed: {error!r}")
        text = f"Sorry, making the plan failed: {error}"
    await interaction.followup.send(text)


@client.event
async def on_ready():
    """Runs once the bot has connected to Discord."""
    print(f"Logged in as {client.user}")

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
