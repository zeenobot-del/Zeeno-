import asyncio
import discord
from discord.ext import commands
from datetime import datetime, timezone
from typing import Optional

from core.checks import can_act_on_target, is_tier1_or_above
from core.utils import parse_duration


class ModerationCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _log_case(
        self,
        ctx: commands.Context,
        target: discord.abc.User,
        action: str,
        reason: str,
        duration: Optional[str] = None,
    ) -> int:
        case_id = await self.bot.db.create_mod_case(
            ctx.guild.id, target.id, ctx.author.id, action, reason, duration
        )
        embed = discord.Embed(
            title=f"Case #{case_id} | {action.upper()}",
            description=(
                f"**Target:** {target} (`{target.id}`)\n"
                f"**Moderator:** {ctx.author.mention} (`{ctx.author.id}`)\n"
                f"**Reason:** {reason}"
                + (f"\n**Duration:** `{duration}`" if duration else "")
            ),
            color=discord.Color.orange(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(ctx.guild, "member", embed)
        return case_id

    async def _notify_user(self, guild: discord.Guild, user: discord.abc.User, action: str, reason: str):
        try:
            await user.send(
                embed=discord.Embed(
                    title=f"Moderation Notice — {guild.name}",
                    description=f"**Action:** {action}\n**Reason:** {reason}",
                    color=discord.Color.red(),
                )
            )
        except discord.HTTPException:
            pass

    @commands.hybrid_command(name="ban", description="Permanently ban a member from the server.")
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    async def ban(self, ctx: commands.Context, member: discord.Member, *, reason: str = "No reason provided"):
        ok, err = can_act_on_target(ctx.guild, ctx.author, member)
        if not ok:
            return await ctx.send(err, ephemeral=True)

        await self._notify_user(ctx.guild, member, "Banned", reason)
        await member.ban(reason=f"[{ctx.author}] {reason}", delete_message_seconds=86400)
        case_id = await self._log_case(ctx, member, "Ban", reason)
        await ctx.send(f"🔨 Banned **{member}** (`{member.id}`) — Case `#{case_id}` | Reason: {reason}")

    @commands.hybrid_command(name="softban", description="Ban and immediately unban a user to clear their recent messages.")
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    async def softban(self, ctx: commands.Context, member: discord.Member, *, reason: str = "Softban message purge"):
        ok, err = can_act_on_target(ctx.guild, ctx.author, member)
        if not ok:
            return await ctx.send(err, ephemeral=True)

        await self._notify_user(ctx.guild, member, "Softbanned", reason)
        await member.ban(reason=f"[Softban by {ctx.author}] {reason}", delete_message_seconds=604800)
        await ctx.guild.unban(member, reason="Softban release")
        case_id = await self._log_case(ctx, member, "Softban", reason)
        await ctx.send(f"🧹 Softbanned **{member}** — Case `#{case_id}`")

    @commands.hybrid_command(name="tempban", description="Temporarily ban a member for a specified duration (e.g., 1d, 12h).")
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    async def tempban(
        self, ctx: commands.Context, member: discord.Member, duration: str, *, reason: str = "No reason provided"
    ):
        td = parse_duration(duration)
        if not td:
            return await ctx.send("Invalid duration. Use formats like `30m`, `12h`, `7d`.", ephemeral=True)
        ok, err = can_act_on_target(ctx.guild, ctx.author, member)
        if not ok:
            return await ctx.send(err, ephemeral=True)

        await self._notify_user(ctx.guild, member, f"Tempbanned ({duration})", reason)
        await member.ban(reason=f"[Tempban {duration} by {ctx.author}] {reason}")
        case_id = await self._log_case(ctx, member, "Tempban", reason, duration)
        await ctx.send(f"⏳ Tempbanned **{member}** for `{duration}` — Case `#{case_id}`")

        async def _unban_later():
            await asyncio.sleep(td.total_seconds())
            try:
                await ctx.guild.unban(member, reason="Tempban duration expired")
            except discord.HTTPException:
                pass

        asyncio.create_task(_unban_later())

    @commands.hybrid_command(name="unban", description="Unban a user by ID.")
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    async def unban(self, ctx: commands.Context, user: discord.User, *, reason: str = "No reason provided"):
        try:
            await ctx.guild.unban(user, reason=f"[{ctx.author}] {reason}")
        except discord.NotFound:
            return await ctx.send("That user is not currently banned.", ephemeral=True)
        case_id = await self._log_case(ctx, user, "Unban", reason)
        await ctx.send(f"✅ Unbanned **{user}** (`{user.id}`) — Case `#{case_id}`")

    @commands.hybrid_command(name="kick", description="Kick a member from the server.")
    @commands.guild_only()
    @commands.has_permissions(kick_members=True)
    async def kick(self, ctx: commands.Context, member: discord.Member, *, reason: str = "No reason provided"):
        ok, err = can_act_on_target(ctx.guild, ctx.author, member)
        if not ok:
            return await ctx.send(err, ephemeral=True)

        await self._notify_user(ctx.guild, member, "Kicked", reason)
        await member.kick(reason=f"[{ctx.author}] {reason}")
        case_id = await self._log_case(ctx, member, "Kick", reason)
        await ctx.send(f"👢 Kicked **{member}** — Case `#{case_id}` | Reason: {reason}")

    @commands.hybrid_command(name="timeout", aliases=["mute"], description="Timeout a member (e.g., 10m, 2h, 7d).")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def timeout(
        self, ctx: commands.Context, member: discord.Member, duration: str = "10m", *, reason: str = "No reason provided"
    ):
        td = parse_duration(duration)
        if not td or td.total_seconds() > 2419200:
            return await ctx.send("Duration must be valid and up to `28d` max.", ephemeral=True)
        ok, err = can_act_on_target(ctx.guild, ctx.author, member)
        if not ok:
            return await ctx.send(err, ephemeral=True)

        await member.timeout(td, reason=f"[{ctx.author}] {reason}")
        await self._notify_user(ctx.guild, member, f"Timed Out ({duration})", reason)
        case_id = await self._log_case(ctx, member, "Timeout", reason, duration)
        await ctx.send(f"🔇 Timed out **{member.mention}** for `{duration}` — Case `#{case_id}`")

    @commands.hybrid_command(name="untimeout", aliases=["unmute"], description="Remove timeout from a member.")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def untimeout(self, ctx: commands.Context, member: discord.Member, *, reason: str = "Timeout lifted"):
        ok, err = can_act_on_target(ctx.guild, ctx.author, member)
        if not ok:
            return await ctx.send(err, ephemeral=True)
        await member.timeout(None, reason=f"[{ctx.author}] {reason}")
        case_id = await self._log_case(ctx, member, "Untimeout", reason)
        await ctx.send(f"🔊 Removed timeout from **{member.mention}** — Case `#{case_id}`")

    @commands.hybrid_command(name="warn", description="Issue a formal warning to a member.")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def warn(self, ctx: commands.Context, member: discord.Member, *, reason: str = "No reason provided"):
        ok, err = can_act_on_target(ctx.guild, ctx.author, member)
        if not ok:
            return await ctx.send(err, ephemeral=True)

        warn_id = await self.bot.db.add_warning(ctx.guild.id, member.id, ctx.author.id, reason)
        warns = await self.bot.db.get_warnings(ctx.guild.id, member.id)
        await self._notify_user(ctx.guild, member, f"Warning #{warn_id}", reason)
        case_id = await self._log_case(ctx, member, "Warn", reason)

        cfg = await self.bot.get_guild_cfg(ctx.guild.id)
        escalation_msg = ""
        if len(warns) >= cfg.get("warn_threshold", 3):
            td = parse_duration("1h")
            try:
                await member.timeout(td, reason=f"Auto-escalation: Reached {len(warns)} warnings")
                escalation_msg = f"\n⚡ **Auto-Escalation:** Member timed out for `1h` (`{len(warns)}` warnings)."
            except discord.HTTPException:
                pass

        await ctx.send(
            f"⚠️ Warned **{member.mention}** (Warn ID: `#{warn_id}` | Total: `{len(warns)}` | Case: `#{case_id}`){escalation_msg}"
        )

    @commands.hybrid_command(name="warnings", description="View warnings for a member.")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def warnings(self, ctx: commands.Context, member: discord.Member):
        warns = await self.bot.db.get_warnings(ctx.guild.id, member.id)
        if not warns:
            return await ctx.send(f"**{member}** has 0 warnings.")
        lines = [
            f"• **ID `#{w['warn_id']}`** — {w['reason']} *(by <@{w['moderator_id']}>)*"
            for w in warns
        ]
        await ctx.send(
            embed=discord.Embed(title=f"Warnings — {member}", description="\n".join(lines), color=discord.Color.gold())
        )

    @commands.hybrid_command(name="removewarn", description="Delete a specific warning by ID.")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def removewarn(self, ctx: commands.Context, warn_id: int):
        removed = await self.bot.db.remove_warning(ctx.guild.id, warn_id)
        if not removed:
            return await ctx.send(f"Warning `#{warn_id}` not found.", ephemeral=True)
        await ctx.send(f"✅ Removed warning `#{warn_id}`.")

    @commands.hybrid_command(name="clearwarns", description="Clear all warnings for a member.")
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    async def clearwarns(self, ctx: commands.Context, member: discord.Member):
        count = await self.bot.db.clear_warnings(ctx.guild.id, member.id)
        await ctx.send(f"✅ Cleared `{count}` warning(s) for **{member.mention}**.")

    @commands.hybrid_command(name="purge", aliases=["clear"], description="Bulk delete messages with optional filters.")
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def purge(
        self,
        ctx: commands.Context,
        amount: int,
        user: Optional[discord.User] = None,
        bots_only: bool = False,
        contains: Optional[str] = None,
    ):
        if not (1 <= amount <= 200):
            return await ctx.send("Amount must be between `1` and `200`.", ephemeral=True)

        def check(m: discord.Message):
            if user and m.author.id != user.id:
                return False
            if bots_only and not m.author.bot:
                return False
            if contains and contains.lower() not in (m.content or "").lower():
                return False
            return True

        if ctx.interaction:
            await ctx.defer(ephemeral=True)
        else:
            try:
                await ctx.message.delete()
            except discord.HTTPException:
                pass

        deleted = await ctx.channel.purge(limit=amount, check=check)
        msg = f"🧹 Deleted `{len(deleted)}` message(s)."
        if ctx.interaction:
            await ctx.followup.send(msg, ephemeral=True)
        else:
            await ctx.send(msg, delete_after=4)

    @commands.hybrid_command(name="lock", description="Lock a channel so @everyone cannot send messages.")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def lock(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
        channel = channel or ctx.channel
        ow = channel.overwrites_for(ctx.guild.default_role)
        ow.send_messages = False
        await channel.set_permissions(ctx.guild.default_role, overwrite=ow, reason=f"Locked by {ctx.author}")
        await ctx.send(f"🔒 Locked {channel.mention}.")

    @commands.hybrid_command(name="unlock", description="Unlock a channel for @everyone.")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def unlock(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
        channel = channel or ctx.channel
        ow = channel.overwrites_for(ctx.guild.default_role)
        ow.send_messages = None
        await channel.set_permissions(ctx.guild.default_role, overwrite=ow, reason=f"Unlocked by {ctx.author}")
        await ctx.send(f"🔓 Unlocked {channel.mention}.")

    @commands.hybrid_command(name="slowmode", description="Set channel slowmode in seconds (0 to disable).")
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def slowmode(self, ctx: commands.Context, seconds: int):
        if not (0 <= seconds <= 21600):
            return await ctx.send("Slowmode must be between `0` and `21600` seconds.", ephemeral=True)
        await ctx.channel.edit(slowmode_delay=seconds, reason=f"Slowmode set by {ctx.author}")
        await ctx.send(f"⏱️ Slowmode set to `{seconds}s` in {ctx.channel.mention}.")

    @commands.hybrid_command(name="nick", description="Change or reset a member's nickname.")
    @commands.guild_only()
    @commands.has_permissions(manage_nicknames=True)
    async def nick(self, ctx: commands.Context, member: discord.Member, *, nickname: Optional[str] = None):
        ok, err = can_act_on_target(ctx.guild, ctx.author, member)
        if not ok:
            return await ctx.send(err, ephemeral=True)
        await member.edit(nick=nickname, reason=f"Nickname updated by {ctx.author}")
        await ctx.send(f"✅ Updated **{member}**'s nickname to `{nickname or member.name}`.")

    @commands.hybrid_group(name="role", description="Add or remove roles on a member.")
    @commands.guild_only()
    @commands.has_permissions(manage_roles=True)
    async def role_group(self, ctx: commands.Context):
        await ctx.send("Usage: `role add <member> <role>` or `role remove <member> <role>`")

    @role_group.command(name="add", description="Assign a role to a member.")
    @commands.guild_only()
    @commands.has_permissions(manage_roles=True)
    async def role_add(self, ctx: commands.Context, member: discord.Member, role: discord.Role):
        if role >= ctx.guild.me.top_role:
            return await ctx.send("That role is higher than or equal to my highest role.", ephemeral=True)
        if ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role:
            return await ctx.send("You cannot assign a role higher than or equal to your own.", ephemeral=True)

        wl_entries = await self.bot.get_whitelist(ctx.guild.id)
        if any(e["target_type"] == "role" and e["target_id"] == role.id for e in wl_entries):
            if not await is_tier1_or_above(self.bot, ctx.guild, ctx.author.id):
                return await ctx.send("Only the **Server Owner** or **Extra Owners** can assign whitelisted roles.", ephemeral=True)

        await member.add_roles(role, reason=f"Assigned by {ctx.author}")
        await ctx.send(f"✅ Added {role.mention} to **{member.mention}**.")

    @role_group.command(name="remove", description="Remove a role from a member.")
    @commands.guild_only()
    @commands.has_permissions(manage_roles=True)
    async def role_remove(self, ctx: commands.Context, member: discord.Member, role: discord.Role):
        if role >= ctx.guild.me.top_role:
            return await ctx.send("That role is higher than or equal to my highest role.", ephemeral=True)
        if ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role:
            return await ctx.send("You cannot remove a role higher than or equal to your own.", ephemeral=True)
        await member.remove_roles(role, reason=f"Removed by {ctx.author}")
        await ctx.send(f"✅ Removed {role.mention} from **{member.mention}**.")


async def setup(bot):
    await bot.add_cog(ModerationCog(bot))
