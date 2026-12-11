import io
import discord
from discord import app_commands
from discord.ext import commands
from datetime import datetime, timezone
from typing import Optional

from core.checks import check_tier1
from core.utils import get_permission_diff, format_dt


class LoggingCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="logs", description="Configure server logging channels and filters.")
    @commands.guild_only()
    @check_tier1()
    async def logs_group(self, ctx: commands.Context):
        await self.logs_config(ctx)

    @logs_group.command(name="setup", description="Set a master log channel or specific category log channels.")
    @commands.guild_only()
    @check_tier1()
    @app_commands.describe(
        default_channel="Fallback channel for all logs",
        channel_logs="Channel & thread logs",
        role_logs="Role & permission logs",
        member_logs="Member & moderation logs",
        message_logs="Message edit/delete/purge logs",
        voice_logs="Voice state logs",
        server_logs="Server, invite, emoji, webhook logs",
        security_logs="High-priority Anti-Nuke & security logs",
    )
    async def logs_setup(
        self,
        ctx: commands.Context,
        default_channel: Optional[discord.TextChannel] = None,
        channel_logs: Optional[discord.TextChannel] = None,
        role_logs: Optional[discord.TextChannel] = None,
        member_logs: Optional[discord.TextChannel] = None,
        message_logs: Optional[discord.TextChannel] = None,
        voice_logs: Optional[discord.TextChannel] = None,
        server_logs: Optional[discord.TextChannel] = None,
        security_logs: Optional[discord.TextChannel] = None,
    ):
        updates = {}
        if default_channel:
            updates["default_channel_id"] = default_channel.id
        if channel_logs:
            updates["channel_logs_id"] = channel_logs.id
        if role_logs:
            updates["role_logs_id"] = role_logs.id
        if member_logs:
            updates["member_logs_id"] = member_logs.id
        if message_logs:
            updates["message_logs_id"] = message_logs.id
        if voice_logs:
            updates["voice_logs_id"] = voice_logs.id
        if server_logs:
            updates["server_logs_id"] = server_logs.id
        if security_logs:
            updates["security_logs_id"] = security_logs.id

        if not updates:
            return await ctx.send("Specify at least one channel parameter to configure.")

        await self.bot.db.update_log_config(ctx.guild.id, **updates)
        await self.bot.refresh_log_cfg(ctx.guild.id)
        await ctx.send("✅ Server logging channels updated.")

    @logs_group.command(name="config", description="View current logging routes and ignored channels/roles.")
    @commands.guild_only()
    @check_tier1()
    async def logs_config(self, ctx: commands.Context):
        cfg = await self.bot.get_log_cfg(ctx.guild.id)
        fmt = lambda cid: f"<#{cid}>" if cid else "*Not Set*"
        desc = (
            f"**Default Master:** {fmt(cfg['default_channel_id'])}\n"
            f"**Channel & Thread:** {fmt(cfg['channel_logs_id'])}\n"
            f"**Role & Permissions:** {fmt(cfg['role_logs_id'])}\n"
            f"**Member & Mod:** {fmt(cfg['member_logs_id'])}\n"
            f"**Message:** {fmt(cfg['message_logs_id'])}\n"
            f"**Voice:** {fmt(cfg['voice_logs_id'])}\n"
            f"**Server / Emoji / Webhook:** {fmt(cfg['server_logs_id'])}\n"
            f"**Security / Anti-Nuke:** {fmt(cfg['security_logs_id'])}\n"
            f"**Ignored Channels:** {len(cfg['ignored_channels'])} | **Ignored Roles:** {len(cfg['ignored_roles'])}"
        )
        await ctx.send(embed=discord.Embed(title="Logging Configuration", description=desc, color=discord.Color.blurple()))

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel):
        embed = discord.Embed(
            title="Channel Created",
            description=f"**Name:** {channel.mention} (`{channel.name}`)\n**Type:** `{channel.type.name}`\n**ID:** `{channel.id}`",
            color=discord.Color.green(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(channel.guild, "channel", embed)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        embed = discord.Embed(
            title="Channel Deleted",
            description=f"**Name:** `#{channel.name}`\n**Type:** `{channel.type.name}`\n**ID:** `{channel.id}`",
            color=discord.Color.red(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(channel.guild, "channel", embed)

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before: discord.abc.GuildChannel, after: discord.abc.GuildChannel):
        diffs = []
        if before.name != after.name:
            diffs.append(f"**Name:** `{before.name}` → `{after.name}`")
        if getattr(before, "topic", None) != getattr(after, "topic", None):
            diffs.append(f"**Topic:** `{before.topic or 'None'}` → `{after.topic or 'None'}`")
        if getattr(before, "slowmode_delay", 0) != getattr(after, "slowmode_delay", 0):
            diffs.append(f"**Slowmode:** `{before.slowmode_delay}s` → `{after.slowmode_delay}s`")
        if getattr(before, "nsfw", False) != getattr(after, "nsfw", False):
            diffs.append(f"**NSFW:** `{before.nsfw}` → `{after.nsfw}`")
        if getattr(before, "bitrate", None) != getattr(after, "bitrate", None):
            diffs.append(f"**Bitrate:** `{before.bitrate}` → `{after.bitrate}`")
        if getattr(before, "user_limit", None) != getattr(after, "user_limit", None):
            diffs.append(f"**User Limit:** `{before.user_limit}` → `{after.user_limit}`")

        all_targets = set(before.overwrites.keys()) | set(after.overwrites.keys())
        for target in all_targets:
            if before.overwrites.get(target) != after.overwrites.get(target):
                diffs.append(f"**Overwrites Modified:** {target.mention}")

        if diffs:
            embed = discord.Embed(
                title=f"Channel Updated — #{after.name}",
                description="\n".join(diffs[:15]),
                color=discord.Color.gold(),
                timestamp=datetime.now(timezone.utc),
            )
            await self.bot.logger.send_log(after.guild, "channel", embed)

    @commands.Cog.listener()
    async def on_thread_create(self, thread: discord.Thread):
        embed = discord.Embed(
            title="Thread Created",
            description=f"**Thread:** {thread.mention} (`{thread.name}`)\n**Parent:** {thread.parent.mention if thread.parent else 'Unknown'}",
            color=discord.Color.green(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(thread.guild, "channel", embed)

    @commands.Cog.listener()
    async def on_thread_delete(self, thread: discord.Thread):
        embed = discord.Embed(
            title="Thread Deleted",
            description=f"**Thread:** `{thread.name}` (`{thread.id}`)",
            color=discord.Color.red(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(thread.guild, "channel", embed)

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role):
        embed = discord.Embed(
            title="Role Created",
            description=f"**Role:** {role.mention} (`{role.name}`)\n**Color:** `{role.color}`\n**ID:** `{role.id}`",
            color=discord.Color.green(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(role.guild, "role", embed)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        embed = discord.Embed(
            title="Role Deleted",
            description=f"**Role:** `{role.name}` (`{role.id}`)\n**Color:** `{role.color}`",
            color=discord.Color.red(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(role.guild, "role", embed)

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role):
        diffs = []
        if before.name != after.name:
            diffs.append(f"**Name:** `{before.name}` → `{after.name}`")
        if before.color != after.color:
            diffs.append(f"**Color:** `{before.color}` → `{after.color}`")
        if before.hoist != after.hoist:
            diffs.append(f"**Hoisted:** `{before.hoist}` → `{after.hoist}`")
        if before.mentionable != after.mentionable:
            diffs.append(f"**Mentionable:** `{before.mentionable}` → `{after.mentionable}`")

        added_p, removed_p = get_permission_diff(before.permissions, after.permissions)
        if added_p:
            diffs.append(f"**Added Perms:** `+{', +'.join(added_p)}`")
        if removed_p:
            diffs.append(f"**Removed Perms:** `-{', -'.join(removed_p)}`")

        if diffs:
            embed = discord.Embed(
                title=f"Role Updated — {after.name}",
                description="\n".join(diffs),
                color=discord.Color.gold(),
                timestamp=datetime.now(timezone.utc),
            )
            await self.bot.logger.send_log(after.guild, "role", embed)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        age_days = (datetime.now(timezone.utc) - member.created_at).days
        embed = discord.Embed(
            title="Member Joined",
            description=(
                f"**User:** {member.mention} (`{member}` | `{member.id}`)\n"
                f"**Account Created:** {format_dt(member.created_at)} (`{age_days}` days old)"
            ),
            color=discord.Color.green(),
            timestamp=datetime.now(timezone.utc),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await self.bot.logger.send_log(member.guild, "member", embed)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        roles = [r.mention for r in member.roles if not r.is_default()]
        embed = discord.Embed(
            title="Member Left",
            description=(
                f"**User:** {member} (`{member.id}`)\n"
                f"**Roles Held:** {', '.join(roles) if roles else 'None'}"
            ),
            color=discord.Color.orange(),
            timestamp=datetime.now(timezone.utc),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await self.bot.logger.send_log(member.guild, "member", embed)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        diffs = []
        if before.nick != after.nick:
            diffs.append(f"**Nickname:** `{before.nick or before.name}` → `{after.nick or after.name}`")

        added_r = [r.mention for r in after.roles if r not in before.roles]
        removed_r = [r.mention for r in before.roles if r not in after.roles]
        if added_r:
            diffs.append(f"**Roles Added:** {', '.join(added_r)}")
        if removed_r:
            diffs.append(f"**Roles Removed:** {', '.join(removed_r)}")

        if before.timed_out_until != after.timed_out_until:
            if after.timed_out_until:
                diffs.append(f"**Timed Out Until:** {format_dt(after.timed_out_until)}")
            else:
                diffs.append("**Timeout Removed**")

        if diffs:
            embed = discord.Embed(
                title=f"Member Updated — {after}",
                description=f"**Member:** {after.mention} (`{after.id}`)\n" + "\n".join(diffs),
                color=discord.Color.blurple(),
                timestamp=datetime.now(timezone.utc),
            )
            await self.bot.logger.send_log(
                after.guild, "member", embed, member_role_ids=[r.id for r in after.roles]
            )

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        embed = discord.Embed(
            title="Member Banned",
            description=f"**User:** {user} (`{user.id}`)",
            color=discord.Color.dark_red(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(guild, "member", embed)

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        embed = discord.Embed(
            title="Member Unbanned",
            description=f"**User:** {user} (`{user.id}`)",
            color=discord.Color.green(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(guild, "member", embed)

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        content = message.content[:1500] if message.content else "*[No text content]*"
        attachments = "\n".join(a.proxy_url for a in message.attachments)
        desc = (
            f"**Author:** {message.author.mention} (`{message.author.id}`)\n"
            f"**Channel:** {message.channel.mention}\n"
            f"**Content:**\n{content}"
        )
        if attachments:
            desc += f"\n**Attachments:**\n{attachments}"

        embed = discord.Embed(
            title="Message Deleted",
            description=desc,
            color=discord.Color.red(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(
            message.guild,
            "message",
            embed,
            ignore_channel_id=message.channel.id,
            member_role_ids=[r.id for r in message.author.roles] if isinstance(message.author, discord.Member) else None,
        )

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: list[discord.Message]):
        if not messages or not messages[0].guild:
            return
        guild = messages[0].guild
        channel = messages[0].channel

        lines = [
            f"[{m.created_at.isoformat()}] {m.author} ({m.author.id}): {m.content}"
            for m in sorted(messages, key=lambda x: x.created_at)
        ]
        transcript_bytes = "\n".join(lines).encode("utf-8")
        file = discord.File(io.BytesIO(transcript_bytes), filename=f"bulk_delete_{channel.id}.txt")

        embed = discord.Embed(
            title="Bulk Message Delete",
            description=f"**Channel:** {channel.mention}\n**Messages Deleted:** `{len(messages)}`",
            color=discord.Color.dark_orange(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(guild, "message", embed, file=file, ignore_channel_id=channel.id)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if not after.guild or after.author.bot or before.content == after.content:
            return
        embed = discord.Embed(
            title="Message Edited",
            description=(
                f"**Author:** {after.author.mention} | **Channel:** {after.channel.mention} | [Jump]({after.jump_url})\n"
                f"**Before:**\n{(before.content or '*Empty*')[:900]}\n"
                f"**After:**\n{(after.content or '*Empty*')[:900]}"
            ),
            color=discord.Color.gold(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(
            after.guild,
            "message",
            embed,
            ignore_channel_id=after.channel.id,
            member_role_ids=[r.id for r in after.author.roles] if isinstance(after.author, discord.Member) else None,
        )

    @commands.Cog.listener()
    async def on_guild_channel_pins_update(self, channel: discord.abc.GuildChannel, last_pin: Optional[datetime]):
        embed = discord.Embed(
            title="Channel Pins Updated",
            description=f"**Channel:** {channel.mention}\n**Last Pin:** {format_dt(last_pin) if last_pin else 'Unpinned'}",
            color=discord.Color.blurple(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(channel.guild, "message", embed, ignore_channel_id=channel.id)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
    ):
        if member.bot:
            return
        events = []
        if not before.channel and after.channel:
            events.append(f"Joined voice channel **{after.channel.mention}**")
        elif before.channel and not after.channel:
            events.append(f"Left voice channel **{before.channel.mention}**")
        elif before.channel and after.channel and before.channel != after.channel:
            events.append(f"Moved from **{before.channel.mention}** → **{after.channel.mention}**")

        if before.mute != after.mute:
            events.append(f"Server Mute: `{before.mute}` → `{after.mute}`")
        if before.deaf != after.deaf:
            events.append(f"Server Deafen: `{before.deaf}` → `{after.deaf}`")

        if events:
            embed = discord.Embed(
                title="Voice Activity",
                description=f"**Member:** {member.mention} (`{member.id}`)\n" + "\n".join(events),
                color=discord.Color.teal(),
                timestamp=datetime.now(timezone.utc),
            )
            await self.bot.logger.send_log(
                member.guild, "voice", embed, member_role_ids=[r.id for r in member.roles]
            )

    @commands.Cog.listener()
    async def on_guild_update(self, before: discord.Guild, after: discord.Guild):
        diffs = []
        if before.name != after.name:
            diffs.append(f"**Name:** `{before.name}` → `{after.name}`")
        if before.icon != after.icon:
            diffs.append("**Server Icon:** Updated")
        if before.banner != after.banner:
            diffs.append("**Server Banner:** Updated")
        if before.vanity_url_code != after.vanity_url_code:
            diffs.append(f"**Vanity URL:** `{before.vanity_url_code}` → `{after.vanity_url_code}`")
        if before.verification_level != after.verification_level:
            diffs.append(f"**Verification Level:** `{before.verification_level}` → `{after.verification_level}`")

        if diffs:
            embed = discord.Embed(
                title="Server Settings Updated",
                description="\n".join(diffs),
                color=discord.Color.gold(),
                timestamp=datetime.now(timezone.utc),
            )
            await self.bot.logger.send_log(after, "server", embed)

    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite):
        if not invite.guild:
            return
        embed = discord.Embed(
            title="Invite Created",
            description=(
                f"**Code:** `{invite.code}`\n"
                f"**Channel:** {invite.channel.mention if invite.channel else 'Unknown'}\n"
                f"**Creator:** {invite.inviter.mention if invite.inviter else 'Unknown'}\n"
                f"**Max Uses:** `{invite.max_uses or 'Unlimited'}`"
            ),
            color=discord.Color.green(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(invite.guild, "server", embed)

    @commands.Cog.listener()
    async def on_invite_delete(self, invite: discord.Invite):
        if not invite.guild:
            return
        embed = discord.Embed(
            title="Invite Deleted",
            description=f"**Code:** `{invite.code}`",
            color=discord.Color.red(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(invite.guild, "server", embed)

    @commands.Cog.listener()
    async def on_guild_emojis_update(self, guild: discord.Guild, before, after):
        added = [e for e in after if e not in before]
        removed = [e for e in before if e not in after]
        if added or removed:
            desc = ""
            if added:
                desc += f"**Added:** {', '.join(str(e) for e in added)}\n"
            if removed:
                desc += f"**Removed:** {', '.join(e.name for e in removed)}"
            await self.bot.logger.send_log(
                guild,
                "server",
                discord.Embed(title="Emojis Updated", description=desc, color=discord.Color.blurple()),
            )

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel: discord.abc.GuildChannel):
        await self.bot.logger.send_log(
            channel.guild,
            "server",
            discord.Embed(
                title="Webhooks Updated",
                description=f"Webhook configuration modified in {channel.mention}.",
                color=discord.Color.orange(),
            ),
        )


async def setup(bot):
    await bot.add_cog(LoggingCog(bot))
