"""
preview.py: prints today's morning message in the terminal, without
sending anything to Discord.

Run it with:  python preview.py

Handy for testing changes to the planner or the message format.
"""

import message

if __name__ == "__main__":
    print(message.build_morning_message())
