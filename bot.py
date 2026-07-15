import os

import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")

intents = discord.Intents.default()


class BackupBot(commands.Bot):
    async def setup_hook(self):
        await self.load_extension("backup.cogs.backup")
        synced = await self.tree.sync()
        print(f"synced {len(synced)} commands")


bot = BackupBot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    print(f"logged in as {bot.user} ({bot.user.id})")


def main():
    if not TOKEN:
        raise SystemExit("DISCORD_TOKEN manquant dans .env")
    bot.run(TOKEN)


if __name__ == "__main__":
    main()
