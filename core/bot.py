import discord
from discord.ext import commands, tasks
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Dict, List, Set, Any

from core.database import Database
from core.log_queue import LogDispatcher
from core.checks import BOT_OWNER_ID


class SentinelBot(commands.Bot):
    def __init__(self, db_path: str):
        intents = discord.Intents.default()
        intents.guilds = True
        intents.members = True
        intents.moderation = True
        intents.emojis_and_stickers = True
        intents.webhooks = True
        intents.invites = True
        intents.voice_states = True
        intents.messages = True
        intents.message_content = True
        intents.presences = True

        super().__init__(
            command_prefix=self._dynamic_prefix_resolver,
            intents=intents,
            help_command=None,
            case_insensitive=True,
        )
        self.db = Database(db_path)
        self.logger = LogDispatcher(self)

        self.noprefix_cache: Set[int] = {BOT_OWNER_ID}
        self.guild_config_cache: Dict[int, Dict[str, Any]] = {}
        self.extra_owners_cache: Dict[int, Set[int]] = {}
        self.whitelist_cache: Dict[int, List[Dict[str, Any]]] = {}
        self.log_config_cache: Dict[int, Dict[str, Any]] = {}

        self.action_windows: Dict[tuple, deque] = defaultdict(deque)
        self.authorized_guild_updates: Dict[int, float] = {}

    async def setup_hook(self):
        await self.db.connect()
        db_np = await self.db.get_all_noprefix_users()
        self.noprefix_cache = {BOT_OWNER_ID, *db_np}

        extensions = [
            "cogs.admin",
            "cogs.antinuke",
            "cogs.logging_cog",
            "cogs.moderation",
            "cogs.verification",
        ]
        for ext in extensions:
            await self.load_extension(ext)

        self.cleanup_expired_whitelists.start()
        await self.tree.sync()

    async def close(self):
        self.cleanup_expired_whitelists.cancel()
        await self.db.close()
        await super().close()

    async def get_guild_cfg(self, guild_id: int) -> Dict[str, Any]:
        if guild_id not in self.guild_config_cache:
            self.guild_config_cache[guild_id] = await self.db.get_guild_config(guild_id)
        return self.guild_config_cache[guild_id]

    async def refresh_guild_cfg(self, guild_id: int):
        self.guild_config_cache[guild_id] = await self.db.get_guild_config(guild_id)

    async def get_extra_owners(self, guild_id: int) -> Set[int]:
        if guild_id not in self.extra_owners_cache:
            self.extra_owners_cache[guild_id] = set(await self.db.get_extra_owners(guild_id))
        return self.extra_owners_cache[guild_id]

    async def refresh_extra_owners(self, guild_id: int):
        self.extra_owners_cache[guild_id] = set(await self.db.get_extra_owners(guild_id))

    async def get_whitelist(self, guild_id: int) -> List[Dict[str, Any]]:
        if guild_id not in self.whitelist_cache:
            self.whitelist_cache[guild_id] = await self.db.get_whitelist_entries(guild_id)
        return self.whitelist_cache[guild_id]

    async def refresh_whitelist(self, guild_id: int):
        self.whitelist_cache[guild_id] = await self.db.get_whitelist_entries(guild_id)

    async def get_log_cfg(self, guild_id: int) -> Dict[str, Any]:
        if guild_id not in self.log_config_cache:
            self.log_config_cache[guild_id] = await self.db.get_log_config(guild_id)
        return self.log_config_cache[guild_id]

    async def refresh_log_cfg(self, guild_id: int):
        self.log_config_cache[guild_id] = await self.db.get_log_config(guild_id)

    async def _dynamic_prefix_resolver(self, bot: "SentinelBot", message: discord.Message) -> List[str]:
        if not message.guild:
            return ["!", ""] if message.author.id in self.noprefix_cache else ["!"]

        cfg = await self.get_guild_cfg(message.guild.id)
        guild_prefix = cfg.get("prefix", "!")
        prefixes = [guild_prefix, f"<@{self.user.id}> ", f"<@!{self.user.id}> "]

        if message.author.id in self.noprefix_cache:
            first_word = message.content.strip().split(" ", 1)[0].lower() if message.content.strip() else ""
            if first_word and self.get_command(first_word) is not None:
                prefixes.append("")

        return prefixes

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        await self.process_commands(message)

    @tasks.loop(minutes=2)
    async def cleanup_expired_whitelists(self):
        now = datetime.now(timezone.utc)
        for guild_id, entries in list(self.whitelist_cache.items()):
            expired = [
                e for e in entries if e.get("expires_at") and datetime.fromisoformat(e["expires_at"]) <= now
            ]
            if expired:
                for e in expired:
                    await self.db.remove_whitelist(guild_id, e["target_type"], e["target_id"])
                await self.refresh_whitelist(guild_id)
