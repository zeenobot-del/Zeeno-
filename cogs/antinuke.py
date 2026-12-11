import time
import discord
from discord import app_commands
from discord.ext import commands
from datetime import datetime, timezone
from typing import Optional

from core.checks import (
    is_tier1_or_above,
    is_whitelisted_for_module,
    check_tier1,
)
from core.database import DEFAULT_MODULES
from core.utils import parse_duration, has_dangerous_escalation, DANGEROUS_PERMS


class AntiNukeCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def capture_snapshot(self, guild: discord.Guild):
        guild_meta = {
            "name": guild.name,
            "verification_level": guild.verification_level.value,
        }
        roles = [
            {
                "id": r.id,
                "name": r.name,
                "color": r.color.value,
                "hoist": r.hoist,
                "mentionable": r.mentionable,
                "permissions": r.permissions.value,
                "position": r.position,
            }
            for r in guild.roles
            if not r.is_default() and not r.managed
        ]
        channels = []
        for ch in guild.channels:
            overwrites = {}
            for target, ow in ch.overwrites.items():
                allow, deny = ow.pair()
                overwrites[str(target.id)] = {
                    "type": "role" if isinstance(target, discord.Role) else "member",
                    "allow": allow.value,
                    "deny": deny.value,
                }
            channels.append(
                {
                    "id": ch.id,
                    "name": ch.name,
                    "type": ch.type.value,
                    "position": ch.position,
                    "category_id": ch.category_id,
                    "topic": getattr(ch, "topic", None),
                    "nsfw": getattr(ch, "nsfw", False),
                    "slowmode_delay": getattr(ch, "slowmode_delay", 0),
                    "overwrites": overwrites,
                }
            )
        await self.bot.db.save_snapshot(guild.id, guild_meta, roles, channels)

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild):
        await self.bot.get_guild_cfg(guild.id)
        await self.capture_snapshot(guild)

    async def record_and_evaluate(
        self,
        guild: discord.Guild,
        executor: Optional[discord.abc.User],
        module: str,
        context_detail: str,
    ) -> bool:
        if not executor or executor.id == self.bot.user.id or executor.id == guild.owner_id:
            return False

        cfg = await self.bot.get_guild_cfg(guild.id)
        if not cfg.get("antinuke_enabled", True):
            return False

        mod_cfg = cfg["modules"].get(module)
        if not mod_cfg or not mod_cfg.get("enabled", True):
            return False

        if await is_whitelisted_for_module(self.bot, guild, executor, module):
            return False

        now = time.monotonic()
        window = mod_cfg["window"]
        threshold = mod_cfg["threshold"]

        dq = self.bot.action_windows[(guild.id, executor.id, module)]
        dq.append(now)
        while dq and (now - dq[0]) > window:
            dq.popleft()

        if len(dq) >= threshold:
            dq.clear()
            await self.execute_punishment(guild, executor, module, mod_cfg["punishment"], context_detail)
            return True
        return False

    async def ensure_quarantine_role(self, guild: discord.Guild) -> discord.Role:
        cfg = await self.bot.get_guild_cfg(guild.id)
        role_id = cfg.get("quarantine_role_id")
        role = guild.get_role(role_id) if role_id else None
        if not role:
            role = discord.utils.get(guild.roles, name="Quarantined")
        if not role:
            role = await guild.create_role(
                name="Quarantined",
                color=discord.Color.dark_red(),
                permissions=discord.Permissions.none(),
                reason="Anti-Nuke Quarantine Containment Role",
            )
            await self.bot.db.update_guild_config(guild.id, quarantine_role_id=role.id)
            await self.bot.refresh_guild_cfg(guild.id)

        for ch in guild.channels:
            ow = ch.overwrites_for(role)
            if ow.send_messages is not False or ow.view_channel is not False:
                try:
                    await ch.set_permissions(role, view_channel=False, send_messages=False, connect=False)
                except discord.HTTPException:
                    pass
        return role

    async def execute_punishment(
        self,
        guild: discord.Guild,
        executor: discord.abc.User,
        module: str,
        punishment: str,
        context_detail: str,
    ):
        member = guild.get_member(executor.id)
        reason = f"[Anti-Nuke: {module}] {context_detail}"
        outcome = "Action Blocked / Logged"

        try:
            if member and guild.me.top_role <= member.top_role:
                outcome = "FAILED — Target's highest role is above or equal to bot's role!"
            else:
                if punishment == "ban":
                    await guild.ban(executor, reason=reason, delete_message_seconds=86400)
                    outcome = "Banned Executor"
                elif punishment == "kick" and member:
                    await member.kick(reason=reason)
                    outcome = "Kicked Executor"
                elif punishment == "strip" and member:
                    removable = [
                        r
                        for r in member.roles
                        if not r.is_default()
                        and not r.managed
                        and r < guild.me.top_role
                        and any(getattr(r.permissions, p, False) for p in DANGEROUS_PERMS)
                    ]
                    if removable:
                        await member.remove_roles(*removable, reason=reason)
                    outcome = f"Stripped {len(removable)} Dangerous Role(s)"
                elif punishment == "quarantine" and member:
                    q_role = await self.ensure_quarantine_role(guild)
                    saved_ids = [
                        r.id for r in member.roles if not r.is_default() and not r.managed and r != q_role
                    ]
                    await self.bot.db.save_quarantine(guild.id, member.id, saved_ids, reason)
                    managed = [r for r in member.roles if r.managed]
                    await member.edit(roles=[*managed, q_role], reason=reason)
                    outcome = f"Quarantined Executor (Saved {len(saved_ids)} roles)"
        except discord.HTTPException as e:
            outcome = f"HTTP Error during containment: {e}"

        alert = discord.Embed(
            title="🚨 ANTI-NUKE TRIGGERED",
            description=(
                f"**Vector:** `{module}`\n"
                f"**Executor:** {executor} (`{executor.id}`)\n"
                f"**Detail:** {context_detail}\n"
                f"**Containment:** **{outcome}**"
            ),
            color=discord.Color.brand_red(),
            timestamp=datetime.now(timezone.utc),
        )
        await self.bot.logger.send_log(guild, "antinuke", alert)

        if guild.owner:
            try:
                await guild.owner.send(
                    embed=alert.set_footer(text=f"Server: {guild.name} ({guild.id})")
                )
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_audit_log_entry_create(self, entry: discord.AuditLogEntry):
        guild = entry.guild
        executor = entry.user
        action = entry.action

        if action == discord.AuditLogAction.channel_create:
            breached = await self.record_and_evaluate(
                guild, executor, "channel_create", f"Created channel `{getattr(entry.target, 'name', entry.target.id)}`"
            )
            if breached and isinstance(entry.target, discord.abc.GuildChannel):
                try:
                    await entry.target.delete(reason="Anti-Nuke Auto-Revert: Unauthorized channel creation")
                except discord.HTTPException:
                    pass

        elif action == discord.AuditLogAction.channel_delete:
            ch_name = getattr(entry.before, "name", str(entry.target.id))
            breached = await self.record_and_evaluate(
                guild, executor, "channel_delete", f"Deleted channel `{ch_name}`"
            )
            if breached:
                await self._restore_deleted_channel(guild, entry.target.id)

        elif action == discord.AuditLogAction.role_create:
            breached = await self.record_and_evaluate(
                guild, executor, "role_create", f"Created role `{getattr(entry.target, 'name', entry.target.id)}`"
            )
            if breached and isinstance(entry.target, discord.Role):
                try:
                    await entry.target.delete(reason="Anti-Nuke Auto-Revert: Unauthorized role creation")
                except discord.HTTPException:
                    pass

        elif action == discord.AuditLogAction.role_delete:
            r_name = getattr(entry.before, "name", str(entry.target.id))
            breached = await self.record_and_evaluate(
                guild, executor, "role_delete", f"Deleted role `{r_name}`"
            )
            if breached:
                await self._restore_deleted_role(guild, entry.target.id)

        elif action == discord.AuditLogAction.role_update:
            before_perms = getattr(entry.before, "permissions", None)
            after_perms = getattr(entry.after, "permissions", None)
            if before_perms and after_perms:
                escalated = has_dangerous_escalation(before_perms, after_perms)
                if escalated:
                    breached = await self.record_and_evaluate(
                        guild,
                        executor,
                        "role_update",
                        f"Escalated `{', '.join(escalated)}` on role `{entry.target}`",
                    )
                    if breached and isinstance(entry.target, discord.Role):
                        try:
                            await entry.target.edit(
                                permissions=before_perms,
                                reason="Anti-Nuke Auto-Revert: Dangerous permission escalation",
                            )
                        except discord.HTTPException:
                            pass

        elif action == discord.AuditLogAction.member_role_update:
            added_roles = getattr(entry.after, "roles", []) or []
            if added_roles and executor and not await is_tier1_or_above(self.bot, guild, executor.id):
                wl_entries = await self.bot.get_whitelist(guild.id)
                wl_role_ids = {e["target_id"] for e in wl_entries if e["target_type"] == "role"}
                unauthorized_wl_roles = [r for r in added_roles if r.id in wl_role_ids]
                if unauthorized_wl_roles and isinstance(entry.target, discord.Member):
                    try:
                        await entry.target.remove_roles(
                            *unauthorized_wl_roles,
                            reason="Whitelist Guard: Non-owner assigned whitelisted role",
                        )
                    except discord.HTTPException:
                        pass
                    await self.bot.logger.send_log(
                        guild,
                        "security",
                        discord.Embed(
                            title="⚠️ Whitelist Role Guard Triggered",
                            description=(
                                f"**Actor:** {executor.mention} (`{executor.id}`)\n"
                                f"**Target:** {entry.target.mention}\n"
                                f"**Reverted Roles:** {', '.join(r.mention for r in unauthorized_wl_roles)}"
                            ),
                            color=discord.Color.orange(),
                        ),
                    )

        elif action == discord.AuditLogAction.ban:
            await self.record_and_evaluate(guild, executor, "member_ban", f"Banned `{entry.target}`")

        elif action == discord.AuditLogAction.kick:
            await self.record_and_evaluate(guild, executor, "member_kick", f"Kicked `{entry.target}`")

        elif action == discord.AuditLogAction.member_prune:
            await self.record_and_evaluate(guild, executor, "member_prune", "Executed Member Prune")

        elif action == discord.AuditLogAction.bot_add:
            bot_user = entry.target
            bot_whitelisted = await is_whitelisted_for_module(self.bot, guild, bot_user, "bot_add")
            inviter_whitelisted = await is_whitelisted_for_module(self.bot, guild, executor, "bot_add")

            if not (bot_whitelisted and inviter_whitelisted):
                try:
                    await guild.ban(bot_user, reason="Anti-Nuke: Unverified Bot Addition")
                except discord.HTTPException:
                    pass
                await self.record_and_evaluate(
                    guild, executor, "bot_add", f"Added unverified bot `{bot_user}` (`{bot_user.id}`)"
                )

        elif action == discord.AuditLogAction.webhook_create:
            breached = await self.record_and_evaluate(
                guild, executor, "webhook_create", f"Created webhook `{getattr(entry.target, 'name', 'Unknown')}`"
            )
            if breached and isinstance(entry.target, discord.Webhook):
                try:
                    await entry.target.delete(reason="Anti-Nuke Auto-Revert: Unauthorized webhook")
                except discord.HTTPException:
                    pass

        elif action == discord.AuditLogAction.guild_update:
            auth_until = self.bot.authorized_guild_updates.get(guild.id, 0)
            if time.monotonic() <= auth_until:
                return

            changed_fields = []
            revert_kwargs = {}
            if hasattr(entry.before, "name") and hasattr(entry.after, "name") and entry.before.name != entry.after.name:
                changed_fields.append(f"Name (`{entry.before.name}` → `{entry.after.name}`)")
                revert_kwargs["name"] = entry.before.name
            if hasattr(entry.before, "icon") and hasattr(entry.after, "icon") and entry.before.icon != entry.after.icon:
                changed_fields.append("Server Icon")
            if hasattr(entry.before, "banner") and hasattr(entry.after, "banner") and entry.before.banner != entry.after.banner:
                changed_fields.append("Server Banner")
            if hasattr(entry.before, "vanity_url_code") and hasattr(entry.after, "vanity_url_code"):
                if entry.before.vanity_url_code != entry.after.vanity_url_code:
                    changed_fields.append(
                        f"Vanity URL (`{entry.before.vanity_url_code}` → `{entry.after.vanity_url_code}`)"
                    )
                    if entry.before.vanity_url_code:
                        revert_kwargs["vanity_code"] = entry.before.vanity_url_code

            if changed_fields:
                breached = await self.record_and_evaluate(
                    guild, executor, "guild_update", f"Modified {', '.join(changed_fields)}"
                )
                if breached and revert_kwargs:
                    try:
                        await guild.edit(**revert_kwargs, reason="Anti-Nuke Auto-Revert: Server Defacement")
                    except discord.HTTPException:
                        pass

        elif action in (discord.AuditLogAction.emoji_delete, discord.AuditLogAction.sticker_delete):
            await self.record_and_evaluate(guild, executor, "emoji_delete", f"Deleted emoji/sticker `{entry.target.id}`")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        if message.mention_everyone:
            breached = await self.record_and_evaluate(
                message.guild,
                message.author,
                "mention_spam",
                f"Spammed `@everyone`/`@here` in {message.channel.mention}",
            )
            if breached:
                try:
                    await message.delete()
                except discord.HTTPException:
                    pass

    async def _restore_deleted_channel(self, guild: discord.Guild, channel_id: int):
        snap = await self.bot.db.get_snapshot(guild.id)
        if not snap:
            return
        ch_data = next((c for c in snap["channels"] if c["id"] == channel_id), None)
        if not ch_data:
            return
        category = guild.get_channel(ch_data["category_id"]) if ch_data.get("category_id") else None
        overwrites = {}
        for tid_str, ow_data in ch_data.get("overwrites", {}).items():
            tid = int(tid_str)
            target = guild.get_role(tid) if ow_data["type"] == "role" else guild.get_member(tid)
            if target:
                overwrites[target] = discord.PermissionOverwrite.from_pair(
                    discord.Permissions(ow_data["allow"]), discord.Permissions(ow_data["deny"])
                )
        try:
            if ch_data["type"] == discord.ChannelType.voice.value:
                await guild.create_voice_channel(
                    name=ch_data["name"],
                    category=category,
                    overwrites=overwrites,
                    position=ch_data["position"],
                    reason="Anti-Nuke Auto-Rollback",
                )
            elif ch_data["type"] == discord.ChannelType.category.value:
                await guild.create_category(
                    name=ch_data["name"],
                    overwrites=overwrites,
                    position=ch_data["position"],
                    reason="Anti-Nuke Auto-Rollback",
                )
            else:
                await guild.create_text_channel(
                    name=ch_data["name"],
                    category=category,
                    topic=ch_data.get("topic"),
                    nsfw=ch_data.get("nsfw", False),
                    slowmode_delay=ch_data.get("slowmode_delay", 0),
                    overwrites=overwrites,
                    position=ch_data["position"],
                    reason="Anti-Nuke Auto-Rollback",
                )
        except discord.HTTPException:
            pass

    async def _restore_deleted_role(self, guild: discord.Guild, role_id: int):
        snap = await self.bot.db.get_snapshot(guild.id)
        if not snap:
            return
        r_data = next((r for r in snap["roles"] if r["id"] == role_id), None)
        if not r_data:
            return
        try:
            await guild.create_role(
                name=r_data["name"],
                color=discord.Color(r_data["color"]),
                hoist=r_data["hoist"],
                mentionable=r_data["mentionable"],
                permissions=discord.Permissions(r_data["permissions"]),
                reason="Anti-Nuke Auto-Rollback",
            )
        except discord.HTTPException:
            pass

    @commands.hybrid_group(name="antinuke", description="Configure Anti-Nuke protection.")
    @commands.guild_only()
    @check_tier1()
    async def antinuke_group(self, ctx: commands.Context):
        await self.antinuke_config(ctx)

    @antinuke_group.command(name="setup", description="Enable Anti-Nuke, create Quarantine role, and snapshot server.")
    @commands.guild_only()
    @check_tier1()
    async def antinuke_setup(self, ctx: commands.Context):
        await ctx.defer()
        await self.bot.db.update_guild_config(ctx.guild.id, antinuke_enabled=True)
        await self.bot.refresh_guild_cfg(ctx.guild.id)
        q_role = await self.ensure_quarantine_role(ctx.guild)
        await self.capture_snapshot(ctx.guild)
        await ctx.send(
            embed=discord.Embed(
                title="🛡️ Anti-Nuke Protection Initialized",
                description=(
                    f"• **Status:** Enabled (All 9 vectors active)\n"
                    f"• **Quarantine Role:** {q_role.mention}\n"
                    f"• **Server Snapshot:** Captured ({len(ctx.guild.channels)} channels, {len(ctx.guild.roles)} roles)"
                ),
                color=discord.Color.green(),
            )
        )

    @antinuke_group.command(name="config", description="View or update a specific Anti-Nuke module.")
    @commands.guild_only()
    @check_tier1()
    @app_commands.describe(
        module="Module name (or leave blank to view all)",
        enabled="Enable or disable this vector",
        threshold="Trigger count",
        window="Time window in seconds",
        punishment="quarantine | strip | kick | ban",
    )
    async def antinuke_config(
        self,
        ctx: commands.Context,
        module: Optional[str] = None,
        enabled: Optional[bool] = None,
        threshold: Optional[int] = None,
        window: Optional[int] = None,
        punishment: Optional[str] = None,
    ):
        cfg = await self.bot.get_guild_cfg(ctx.guild.id)
        if not module:
            lines = []
            for mod, data in cfg["modules"].items():
                state = "✅" if data["enabled"] else "❌"
                lines.append(
                    f"{state} **`{mod}`** — `{data['threshold']}` in `{data['window']}s` → **{data['punishment'].upper()}**"
                )
            return await ctx.send(
                embed=discord.Embed(
                    title=f"Anti-Nuke Matrix — {ctx.guild.name}",
                    description="\n".join(lines),
                    color=discord.Color.blurple(),
                )
            )

        module = module.lower()
        if module not in DEFAULT_MODULES:
            return await ctx.send(f"Invalid module. Valid modules: `{', '.join(DEFAULT_MODULES.keys())}`")

        mod_data = cfg["modules"][module]
        if enabled is not None:
            mod_data["enabled"] = enabled
        if threshold is not None and threshold >= 1:
            mod_data["threshold"] = threshold
        if window is not None and window >= 1:
            mod_data["window"] = window
        if punishment and punishment.lower() in ("quarantine", "strip", "kick", "ban"):
            mod_data["punishment"] = punishment.lower()

        await self.bot.db.update_guild_config(ctx.guild.id, modules=cfg["modules"])
        await self.bot.refresh_guild_cfg(ctx.guild.id)
        await ctx.send(f"Updated **`{module}`**: `{mod_data}`")

    @commands.hybrid_group(name="whitelist", aliases=["wl"], description="Manage User & Role Anti-Nuke Whitelists.")
    @commands.guild_only()
    @check_tier1()
    async def whitelist_group(self, ctx: commands.Context):
        await self.whitelist_list(ctx)

    @whitelist_group.command(name="add", description="Whitelist a User/Bot or Role for all (*) or specific modules.")
    @commands.guild_only()
    @check_tier1()
    @app_commands.describe(
        user="Target User or Bot",
        role="Target Role",
        modules="Comma-separated modules or '*' for all",
        duration="Optional expiry (e.g., 1h, 24h, 7d)",
    )
    async def whitelist_add(
        self,
        ctx: commands.Context,
        user: Optional[discord.User] = None,
        role: Optional[discord.Role] = None,
        modules: str = "*",
        duration: Optional[str] = None,
    ):
        if not user and not role:
            return await ctx.send("Specify either a `user` or a `role` to whitelist.")

        target_type = "user" if user else "role"
        target_id = user.id if user else role.id
        target_label = user.mention if user else role.mention

        mod_list = ["*"] if modules.strip() == "*" else [m.strip().lower() for m in modules.split(",") if m.strip()]
        expires_at = None
        if duration:
            td = parse_duration(duration)
            if not td:
                return await ctx.send("Invalid duration format. Examples: `1h`, `24h`, `7d`.")
            expires_at = (datetime.now(timezone.utc) + td).isoformat()

        await self.bot.db.upsert_whitelist(
            ctx.guild.id, target_type, target_id, mod_list, ctx.author.id, expires_at
        )
        await self.bot.refresh_whitelist(ctx.guild.id)

        exp_text = f" (Expires: <t:{int(datetime.fromisoformat(expires_at).timestamp())}:R>)" if expires_at else " (Permanent)"
        embed = discord.Embed(
            title="Whitelist Entry Added",
            description=f"**Target:** {target_label} (`{target_type}`)\n**Modules:** `{', '.join(mod_list)}`{exp_text}",
            color=discord.Color.green(),
        )
        await ctx.send(embed=embed)
        await self.bot.logger.send_log(ctx.guild, "security", embed)

    @whitelist_group.command(name="remove", description="Remove a User or Role from the whitelist.")
    @commands.guild_only()
    @check_tier1()
    async def whitelist_remove(
        self, ctx: commands.Context, user: Optional[discord.User] = None, role: Optional[discord.Role] = None
    ):
        if not user and not role:
            return await ctx.send("Specify either a `user` or a `role` to remove.")
        target_type = "user" if user else "role"
        target_id = user.id if user else role.id
        await self.bot.db.remove_whitelist(ctx.guild.id, target_type, target_id)
        await self.bot.refresh_whitelist(ctx.guild.id)
        await ctx.send(f"Removed `{target_type}` `{target_id}` from the whitelist.")

    @whitelist_group.command(name="list", description="View active whitelist entries.")
    @commands.guild_only()
    @check_tier1()
    async def whitelist_list(self, ctx: commands.Context):
        entries = await self.bot.get_whitelist(ctx.guild.id)
        if not entries:
            return await ctx.send("No whitelist entries configured for this server.")
        lines = []
        for e in entries:
            mention = f"<@{e['target_id']}>" if e["target_type"] == "user" else f"<@&{e['target_id']}>"
            exp = f" | Exp: <t:{int(datetime.fromisoformat(e['expires_at']).timestamp())}:R>" if e["expires_at"] else ""
            lines.append(f"• **{e['target_type'].upper()}** {mention} — `{', '.join(e['allowed_modules'])}`{exp}")
        await ctx.send(
            embed=discord.Embed(title="Active Whitelist Entries", description="\n".join(lines), color=discord.Color.blurple())
        )

    @whitelist_group.command(name="clear", description="Clear all whitelist entries (Server Owner only).")
    @commands.guild_only()
    async def whitelist_clear(self, ctx: commands.Context):
        if ctx.author.id != ctx.guild.owner_id:
            return await ctx.send("Only the **Server Owner** can clear the entire whitelist.")
        await self.bot.db.clear_whitelist(ctx.guild.id)
        await self.bot.refresh_whitelist(ctx.guild.id)
        await ctx.send("Cleared all whitelist entries.")

    @commands.hybrid_group(name="quarantine", description="Manage quarantined members.")
    @commands.guild_only()
    @check_tier1()
    async def quarantine_group(self, ctx: commands.Context):
        await self.quarantine_list(ctx)

    @quarantine_group.command(name="list", description="List currently quarantined users.")
    @commands.guild_only()
    @check_tier1()
    async def quarantine_list(self, ctx: commands.Context):
        rows = await self.bot.db.list_quarantined(ctx.guild.id)
        desc = "\n".join(f"• <@{r['user_id']}> (`{r['user_id']}`) — {r['reason']}" for r in rows) or "No quarantined users."
        await ctx.send(embed=discord.Embed(title="Quarantined Members", description=desc, color=discord.Color.red()))

    @quarantine_group.command(name="restore", description="Release a user from quarantine and restore their saved roles.")
    @commands.guild_only()
    @check_tier1()
    async def quarantine_restore(self, ctx: commands.Context, member: discord.Member):
        data = await self.bot.db.pop_quarantine(ctx.guild.id, member.id)
        if not data:
            return await ctx.send("That member has no active quarantine record.")

        cfg = await self.bot.get_guild_cfg(ctx.guild.id)
        q_role = ctx.guild.get_role(cfg.get("quarantine_role_id")) if cfg.get("quarantine_role_id") else None
        roles_to_restore = [
            ctx.guild.get_role(rid)
            for rid in data["saved_roles"]
            if ctx.guild.get_role(rid) and ctx.guild.get_role(rid) < ctx.guild.me.top_role
        ]
        current_roles = [r for r in member.roles if r != q_role and not r.is_default()]
        final_roles = list({*current_roles, *roles_to_restore})
        await member.edit(roles=final_roles, reason=f"Quarantine lifted by {ctx.author}")
        await ctx.send(f"Restored **{member.mention}** and re-applied `{len(roles_to_restore)}` saved role(s).")

    @commands.hybrid_group(name="panic", description="Toggle server-wide Panic / Lockdown Mode.")
    @commands.guild_only()
    @check_tier1()
    async def panic_group(self, ctx: commands.Context):
        cfg = await self.bot.get_guild_cfg(ctx.guild.id)
        await ctx.send(f"Panic Mode is currently **{'ENABLED' if cfg['panic_mode'] else 'DISABLED'}**.")

    @panic_group.command(name="enable", description="Lock all channels and strip dangerous permissions from unwhitelisted roles.")
    @commands.guild_only()
    @check_tier1()
    async def panic_enable(self, ctx: commands.Context):
        await ctx.defer()
        await self.bot.db.update_guild_config(ctx.guild.id, panic_mode=True)
        await self.bot.refresh_guild_cfg(ctx.guild.id)

        everyone = ctx.guild.default_role
        perms = everyone.permissions
        perms.update(send_messages=False, connect=False, create_instant_invite=False)
        try:
            await everyone.edit(permissions=perms, reason="PANIC MODE ACTIVATED")
        except discord.HTTPException:
            pass

        wl_entries = await self.bot.get_whitelist(ctx.guild.id)
        wl_roles = {e["target_id"] for e in wl_entries if e["target_type"] == "role"}
        stripped_count = 0

        for role in ctx.guild.roles:
            if role.is_default() or role.managed or role >= ctx.guild.me.top_role or role.id in wl_roles:
                continue
            r_perms = role.permissions
            changed = False
            for p in DANGEROUS_PERMS:
                if getattr(r_perms, p, False):
                    setattr(r_perms, p, False)
                    changed = True
            if changed:
                try:
                    await role.edit(permissions=r_perms, reason="PANIC MODE: Stripped dangerous permissions")
                    stripped_count += 1
                except discord.HTTPException:
                    pass

        embed = discord.Embed(
            title="🚨 PANIC / BEAST MODE ACTIVATED",
            description=(
                f"**Triggered By:** {ctx.author.mention}\n"
                f"• Locked `@everyone` messaging & invites\n"
                f"• Stripped dangerous permissions from **{stripped_count}** unwhitelisted role(s)"
            ),
            color=discord.Color.brand_red(),
        )
        await ctx.send(embed=embed)
        await self.bot.logger.send_log(ctx.guild, "antinuke", embed)

    @panic_group.command(name="disable", description="Disable Panic Mode and re-enable @everyone messaging.")
    @commands.guild_only()
    @check_tier1()
    async def panic_disable(self, ctx: commands.Context):
        await self.bot.db.update_guild_config(ctx.guild.id, panic_mode=False)
        await self.bot.refresh_guild_cfg(ctx.guild.id)
        everyone = ctx.guild.default_role
        perms = everyone.permissions
        perms.update(send_messages=True, connect=True)
        try:
            await everyone.edit(permissions=perms, reason="Panic Mode Disabled")
        except discord.HTTPException:
            pass
        await ctx.send("✅ **Panic Mode Disabled.** `@everyone` messaging restored.")

    @commands.hybrid_group(name="backup", description="Manage server structure snapshots.")
    @commands.guild_only()
    @check_tier1()
    async def backup_group(self, ctx: commands.Context):
        await self.backup_create(ctx)

    @backup_group.command(name="create", description="Save an immediate snapshot of roles and channels.")
    @commands.guild_only()
    @check_tier1()
    async def backup_create(self, ctx: commands.Context):
        await self.capture_snapshot(ctx.guild)
        await ctx.send("✅ Server structure snapshot saved.")

    @backup_group.command(name="load", description="Recreate missing channels/roles from the latest snapshot.")
    @commands.guild_only()
    @check_tier1()
    async def backup_load(self, ctx: commands.Context):
        await ctx.defer()
        snap = await self.bot.db.get_snapshot(ctx.guild.id)
        if not snap:
            return await ctx.send("No snapshot exists for this server yet.")

        existing_role_names = {r.name for r in ctx.guild.roles}
        created_roles = 0
        for r in snap["roles"]:
            if r["name"] not in existing_role_names:
                try:
                    await ctx.guild.create_role(
                        name=r["name"],
                        color=discord.Color(r["color"]),
                        hoist=r["hoist"],
                        mentionable=r["mentionable"],
                        permissions=discord.Permissions(r["permissions"]),
                        reason="Snapshot Recovery",
                    )
                    created_roles += 1
                except discord.HTTPException:
                    pass

        existing_ch_names = {c.name for c in ctx.guild.channels}
        created_chs = 0
        for c in snap["channels"]:
            if c["name"] not in existing_ch_names and c["type"] != discord.ChannelType.category.value:
                try:
                    await ctx.guild.create_text_channel(name=c["name"], reason="Snapshot Recovery")
                    created_chs += 1
                except discord.HTTPException:
                    pass

        await ctx.send(f"✅ Snapshot restore complete: recreated **{created_roles}** role(s) and **{created_chs}** channel(s).")

    @commands.hybrid_group(name="security", description="Security diagnostics.")
    @commands.guild_only()
    @check_tier1()
    async def security_group(self, ctx: commands.Context):
        await self.security_scan(ctx)

    @security_group.command(name="scan", description="Audit bot hierarchy, 2FA, and dangerous role exposure.")
    @commands.guild_only()
    @check_tier1()
    async def security_scan(self, ctx: commands.Context):
        guild = ctx.guild
        issues = []

        top_pos = guild.me.top_role.position
        total_roles = len(guild.roles)
        if top_pos < total_roles - 2:
            issues.append(f"⚠️ Bot role `{guild.me.top_role.name}` is at position `{top_pos}/{total_roles}`. Move it near the top!")

        ev_danger = [p for p in DANGEROUS_PERMS if getattr(guild.default_role.permissions, p, False)]
        if ev_danger:
            issues.append(f"🚨 `@everyone` has dangerous permissions: `{', '.join(ev_danger)}`")

        admin_roles = [r.mention for r in guild.roles if r.permissions.administrator and not r.managed]
        if len(admin_roles) > 3:
            issues.append(f"⚠️ `{len(admin_roles)}` human roles possess `Administrator`: {', '.join(admin_roles[:6])}")

        wl = await self.bot.get_whitelist(guild.id)
        wl_users = {e["target_id"] for e in wl if e["target_type"] == "user"}
        unwl_bots = [m.mention for m in guild.members if m.bot and m.id != self.bot.user.id and m.id not in wl_users]
        if unwl_bots:
            issues.append(f"ℹ️ `{len(unwl_bots)}` bot(s) are not explicitly whitelisted.")

        embed = discord.Embed(
            title=f"🔍 Security Audit — {guild.name}",
            description="\n".join(issues) if issues else "✅ **No critical configuration vulnerabilities detected.**",
            color=discord.Color.orange() if issues else discord.Color.green(),
        )
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(AntiNukeCog(bot))
