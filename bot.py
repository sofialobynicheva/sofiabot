"""
bot.py: the Discord bot itself.

Run it with:  python bot.py

Right now it only logs in and answers /ping. Later milestones add /plan,
/add, the check-off buttons and the 7:00 AM daily job here.
"""

import discord
from discord import app_commands

import config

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
