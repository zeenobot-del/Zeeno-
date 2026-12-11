import os
import asyncio
import logging
from pathlib import Path
from dotenv import load_dotenv
from core.bot import SentinelBot

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)


async def main():
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("DISCORD_TOKEN is missing from environment variables or .env file.")

    volume_mount = os.getenv("RAILWAY_VOLUME_MOUNT_PATH")
    default_db = os.path.join(volume_mount, "sentinel_security.db") if volume_mount else "sentinel_security.db"
    db_path = os.getenv("DB_PATH", default_db)

    parent_dir = Path(db_path).parent
    if str(parent_dir) not in ("", "."):
        parent_dir.mkdir(parents=True, exist_ok=True)

    bot = SentinelBot(db_path=db_path)
    async with bot:
        await bot.start(token)


if __name__ == "__main__":
    asyncio.run(main())
