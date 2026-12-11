import asyncio
import discord
from collections import defaultdict
from typing import Optional, Dict


class LogDispatcher:
    """Rate-limit-safe asynchronous log queue with per-channel batching."""

    def __init__(self, bot):
        self.bot = bot
        self.queues: Dict[int, asyncio.Queue] = defaultdict(lambda: asyncio.Queue(maxsize=500))
        self.workers: Dict[int, asyncio.Task] = {}

    async def send_log(
        self,
        guild: discord.Guild,
        category: str,
        embed: discord.Embed,
        file: Optional[discord.File] = None,
        ignore_channel_id: Optional[int] = None,
        member_role_ids: Optional[list[int]] = None,
    ):
        cfg = await self.bot.get_log_cfg(guild.id)

        if category not in ("security", "antinuke"):
            if ignore_channel_id and ignore_channel_id in cfg["ignored_channels"]:
                return
            if member_role_ids and any(r in cfg["ignored_roles"] for r in member_role_ids):
                return

        col_map = {
            "channel": "channel_logs_id",
            "role": "role_logs_id",
            "member": "member_logs_id",
            "message": "message_logs_id",
            "voice": "voice_logs_id",
            "server": "server_logs_id",
            "security": "security_logs_id",
            "antinuke": "security_logs_id",
        }
        target_ch_id = cfg.get(col_map.get(category, "")) or cfg.get("default_channel_id")
        if not target_ch_id:
            return

        if target_ch_id not in self.workers or self.workers[target_ch_id].done():
            self.workers[target_ch_id] = asyncio.create_task(self._channel_worker(target_ch_id))

        try:
            self.queues[target_ch_id].put_nowait((embed, file))
        except asyncio.QueueFull:
            pass

    async def _channel_worker(self, channel_id: int):
        queue = self.queues[channel_id]
        while True:
            try:
                first_embed, first_file = await asyncio.wait_for(queue.get(), timeout=300)
            except asyncio.TimeoutError:
                self.workers.pop(channel_id, None)
                return

            channel = self.bot.get_channel(channel_id)
            if not isinstance(channel, discord.TextChannel):
                continue

            if first_file:
                try:
                    await channel.send(embed=first_embed, file=first_file)
                except discord.HTTPException:
                    pass
                await asyncio.sleep(0.6)
                continue

            embeds = [first_embed]
            while len(embeds) < 5 and not queue.empty():
                nxt_embed, nxt_file = queue.get_nowait()
                if nxt_file:
                    await queue.put((nxt_embed, nxt_file))
                    break
                embeds.append(nxt_embed)

            try:
                await channel.send(embeds=embeds)
            except discord.HTTPException:
                pass
            await asyncio.sleep(0.8)
