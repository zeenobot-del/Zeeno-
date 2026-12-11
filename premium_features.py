import asyncio
from collections import defaultdict, deque
import datetime
import io
import random
import string
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFont

BOT_OWNER_ID = 1443810072265363518


def _render_captcha_sync(code: str, hex_color: str, lines: int) -> bytes:
    width, height = 320, 110
    img = Image.new("RGB", (width, height), color=(24, 26, 32))
    draw = ImageDraw.Draw(img)

    try:
        clean_hex = hex_color.lstrip("#")
        fg = tuple(int(clean_hex[i : i + 2], 16) for i in (0, 2, 4))
    except Exception:
        fg = (74, 144, 226)

    for _ in range(180):
        x, y = random.randint(0, width - 1), random.randint(0, height - 1)
        draw.point((x, y), fill=(random.randint(60, 140), random.randint(60, 140), random.randint(60, 140)))

    try:
        font = ImageFont.load_default(size=46)
    except TypeError:
        font = ImageFont.load_default()

    spacing = width // (len(code) + 1)
    for idx, ch in enumerate(code):
        x = spacing * (idx + 1) - 16 + random.randint(-4, 4)
        y = 28 + random.randint(-10, 10)
        draw.text((x, y), ch, fill=fg, font=font)

    for _ in range(lines):
        x1, y1 = random.randint(0, width), random.randint(0, height)
        x2, y2 = random.randint(0, width), random.randint(0, height)
        draw.line((x1, y1, x2, y2), fill=fg, width=2)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class CaptchaModal(discord.ui.Modal, title="Zeeno Captcha Verification"):
    code_input = discord.ui.TextInput(
        label="Enter the code shown in the image",
        placeholder="Type the characters here...",
        max_length=12,
    )

    def __init__(self, cog: "PremiumCog"):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        guild = interaction.guild
        member = interaction.user
        if not guild or not isinstance(member, discord.Member):
            return

        ver = self.cog.store.guild(guild.id)["verification"]
        cap = ver["captcha"]
        expected = self.cog.bot.pending_verifications.get(member.id)

        if not expected:
            return await interaction.response.send_message(
                "⏰ Captcha expired. Run `/captcha` again.", ephemeral=True
            )

        given = self.code_input.value.strip()
        if not cap["sensitive"]:
            given, expected = given.upper(), expected.upper()

        if given != expected:
            ver["stats"]["failed_count"] += 1
            self.cog.store.save()
            return await interaction.response.send_message("❌ Wrong code. Try again!", ephemeral=True)

        self.cog.bot.pending_verifications.pop(member.id, None)
        ur = guild.get_role(ver.get("unverified_role_id") or 0)
        vr = guild.get_role(ver.get("verified_role_id") or 0)
        if ur and ur in member.roles:
            await member.remove_roles(ur, reason="Zeeno image captcha passed")
        if vr and vr not in member.roles:
            await member.add_roles(vr, reason="Zeeno image captcha passed")

        ver["stats"]["verified_count"] += 1
        self.cog.store.save()
        await interaction.response.send_message("✅ Captcha verified! Welcome to the server.", ephemeral=True)


class CaptchaAnswerView(discord.ui.View):
    def __init__(self, cog: "PremiumCog"):
        super().__init__(timeout=180)
        self.cog = cog

    @discord.ui.button(label="Submit Answer", style=discord.ButtonStyle.primary, emoji="⌨️")
    async def open_modal(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(CaptchaModal(self.cog))


class PremiumCog(commands.Cog):
    def __init__(self, bot: commands.Bot, store):
        self.bot = bot
        self.store = store
        self.spam_tracker: dict[int, dict[int, deque[float]]] = defaultdict(lambda: defaultdict(deque))

    def _p(self, guild_id: int) -> dict:
        g = self.store.guild(guild_id)
        if "premium_config" not in g:
            g["premium_config"] = {
                "embed_color": "#5865F2",
                "auto_recover": True,
                "saved_role_perms": {},
                "backups": {},
                "antialt": {
                    "enabled": False,
                    "min_age_days": 7,
                    "action": "kick",
                    "block_default_avatar": False,
                },
                "automod": {
                    "enabled": False,
                    "spam_limit": 5,
                    "spam_window": 5,
                    "max_mentions": 5,
                    "punishment": "timeout",
                },
            }
            self.store.save()
        return g["premium_config"]

    def _embed_color(self, guild_id: int) -> discord.Color:
        hex_str = self._p(guild_id).get("embed_color", "#5865F2").lstrip("#")
        try:
            return discord.Color(int(hex_str, 16))
        except ValueError:
            return discord.Color.blurple()

    def _is_admin(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == BOT_OWNER_ID:
            return True
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return False
        return interaction.user.id == interaction.guild.owner_id or interaction.user.guild_permissions.administrator

    emergency_group = app_commands.Group(name="emergency", description="Emergency lockdown, restore & auto-recovery", guild_only=True)
    backup_group = app_commands.Group(name="backup", description="Server structure snapshots and restore", guild_only=True)
    antialt_group = app_commands.Group(name="antialt", description="Account age & alt-account protection", guild_only=True)
    automod_group = app_commands.Group(name="automod", description="Anti-spam and mass-mention protection", guild_only=True)
    branding_group = app_commands.Group(name="branding", description="Customize Zeeno's appearance for this server", guild_only=True)

    @app_commands.command(name="captcha", description="Get an image captcha challenge to verify yourself")
    @app_commands.guild_only()
    async def captcha_cmd(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        ver = self.store.guild(interaction.guild.id)["verification"]
        cap = ver["captcha"]

        pool = string.ascii_uppercase + (string.digits if cap["numbers"] else "")
        code = "".join(random.choice(pool) for _ in range(cap["length"]))
        self.bot.pending_verifications[interaction.user.id] = code

        img_bytes = await asyncio.to_thread(_render_captcha_sync, code, cap["color"], cap["lines"])
        file = discord.File(io.BytesIO(img_bytes), filename="zeeno_captcha.png")
        emb = discord.Embed(
            title="🧩 Zeeno Image Captcha",
            description=f"Click **Submit Answer** below within `{cap['timeout']}s`.",
            color=self._embed_color(interaction.guild.id),
        )
        emb.set_image(url="attachment://zeeno_captcha.png")
        await interaction.followup.send(embed=emb, file=file, view=CaptchaAnswerView(self), ephemeral=True)

        async def _expire():
            await asyncio.sleep(cap["timeout"])
            self.bot.pending_verifications.pop(interaction.user.id, None)

        asyncio.create_task(_expire())

    @emergency_group.command(name="lockdown", description="Lock all channels, clear invites & strip dangerous role permissions")
    async def emergency_lockdown(self, interaction: discord.Interaction):
        if not self._is_admin(interaction):
            return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)

        guild = interaction.guild
        gdata = self.store.guild(guild.id)
        pconf = self._p(guild.id)
        wl_roles = gdata["whitelist"]["role_categories"]

        locked = gdata["locked_channels"]
        locked_count = 0
        for ch in guild.text_channels:
            try:
                ow = ch.overwrites_for(guild.default_role)
                if ow.send_messages is not False:
                    ow.send_messages = False
                    await ch.set_permissions(guild.default_role, overwrite=ow, reason="Zeeno Emergency Lockdown")
                    if ch.id not in locked:
                        locked.append(ch.id)
                    locked_count += 1
            except discord.HTTPException:
                pass

        stripped_roles = 0
        for role in guild.roles:
            if role.is_default() or role.managed or (guild.me and role >= guild.me.top_role):
                continue
            if "all" in wl_roles.get(str(role.id), []):
                continue
            perms = role.permissions
            if any([perms.administrator, perms.ban_members, perms.kick_members, perms.manage_channels, perms.manage_roles, perms.manage_guild, perms.manage_webhooks]):
                pconf["saved_role_perms"][str(role.id)] = perms.value
                new_perms = discord.Permissions(perms.value)
                new_perms.update(
                    administrator=False,
                    ban_members=False,
                    kick_members=False,
                    manage_channels=False,
                    manage_roles=False,
                    manage_guild=False,
                    manage_webhooks=False,
                )
                try:
                    await role.edit(permissions=new_perms, reason="Zeeno Emergency Lockdown")
                    stripped_roles += 1
                except discord.HTTPException:
                    pass

        try:
            for inv in await guild.invites():
                await inv.delete(reason="Zeeno Emergency Lockdown")
        except discord.HTTPException:
            pass

        gdata["joinguard"]["paused"] = True
        self.store.save()
        await interaction.followup.send(
            f"🚨 **Emergency Lockdown Active!**\n• Channels locked: **{locked_count}**\n• Roles neutralized: **{stripped_roles}**\n• Invites cleared & JoinGuard paused.",
            ephemeral=True,
        )

    @emergency_group.command(name="restore", description="Undo Emergency Lockdown and restore saved role permissions")
    async def emergency_restore(self, interaction: discord.Interaction):
        if not self._is_admin(interaction):
            return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)

        guild = interaction.guild
        gdata = self.store.guild(guild.id)
        pconf = self._p(guild.id)

        restored_ch = 0
        for cid in list(gdata["locked_channels"]):
            ch = guild.get_channel(cid)
            if isinstance(ch, discord.TextChannel):
                try:
                    ow = ch.overwrites_for(guild.default_role)
                    ow.send_messages = None
                    await ch.set_permissions(guild.default_role, overwrite=ow, reason="Zeeno Emergency Restore")
                    restored_ch += 1
                except discord.HTTPException:
                    pass
            gdata["locked_channels"].remove(cid)

        restored_roles = 0
        for rid, perm_val in list(pconf["saved_role_perms"].items()):
            role = guild.get_role(int(rid))
            if role and (not guild.me or role < guild.me.top_role):
                try:
                    await role.edit(permissions=discord.Permissions(perm_val), reason="Zeeno Emergency Restore")
                    restored_roles += 1
                except discord.HTTPException:
                    pass
            pconf["saved_role_perms"].pop(rid, None)

        gdata["joinguard"]["paused"] = False
        self.store.save()
        await interaction.followup.send(
            f"✅ **Emergency Restore Complete!**\n• Channels unlocked: **{restored_ch}**\n• Roles restored: **{restored_roles}**",
            ephemeral=True,
        )

    @emergency_group.command(name="leave", description="Make me leave this server (lost owner account)")
    async def emergency_leave(self, interaction: discord.Interaction):
        if interaction.user.id not in (interaction.guild.owner_id, BOT_OWNER_ID):
            return await interaction.response.send_message("❌ Only the server owner can trigger `/emergency leave`.", ephemeral=True)
        await interaction.response.send_message("👋 Leaving this server now.", ephemeral=True)
        await interaction.guild.leave()

    @emergency_group.command(name="autorecover", description="Auto-recreate deleted channels & roles during a nuke")
    async def emergency_autorecover(self, interaction: discord.Interaction, enabled: bool):
        if not self._is_admin(interaction):
            return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
        self._p(interaction.guild.id)["auto_recover"] = enabled
        self.store.save()
        await interaction.response.send_message(f"✅ Auto-Recovery set to **{'ON' if enabled else 'OFF'}**.", ephemeral=True)

    @backup_group.command(name="create", description="Save a snapshot of this server's roles & channels")
    async def backup_create(self, interaction: discord.Interaction, name: str = "default"):
        if not self._is_admin(interaction):
            return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        snap = {
            "created_at": datetime.datetime.utcnow().isoformat(),
            "roles": [
                {"name": r.name, "color": r.color.value, "permissions": r.permissions.value, "hoist": r.hoist}
                for r in guild.roles
                if not r.is_default() and not r.managed
            ],
            "categories": [c.name for c in guild.categories],
            "text_channels": [{"name": c.name, "category": c.category.name if c.category else None, "topic": c.topic} for c in guild.text_channels],
            "voice_channels": [{"name": c.name, "category": c.category.name if c.category else None} for c in guild.voice_channels],
        }
        self._p(guild.id)["backups"][name.lower()] = snap
        self.store.save()
        await interaction.followup.send(
            f"💾 Backup **`{name.lower()}`** saved ({len(snap['roles'])} roles, {len(snap['text_channels'])} text, {len(snap['voice_channels'])} voice).",
            ephemeral=True,
        )

    @backup_group.command(name="list", description="List all saved server backups")
    async def backup_list(self, interaction: discord.Interaction):
        backups = self._p(interaction.guild.id)["backups"]
        if not backups:
            return await interaction.response.send_message("No backups saved yet. Use `/backup create`.", ephemeral=True)
        lines = [f"• **`{k}`** — {len(v['roles'])} roles, {len(v['text_channels'])} text, {len(v['voice_channels'])} voice (`{v['created_at'][:16]}`)" for k, v in backups.items()]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @backup_group.command(name="load", description="Restore missing roles and channels from a saved backup")
    async def backup_load(self, interaction: discord.Interaction, name: str = "default"):
        if not self._is_admin(interaction):
            return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
        snap = self._p(interaction.guild.id)["backups"].get(name.lower())
        if not snap:
            return await interaction.response.send_message(f"❌ Backup `{name}` not found.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)

        guild = interaction.guild
        existing_roles = {r.name for r in guild.roles}
        existing_cats = {c.name: c for c in guild.categories}
        existing_text = {c.name for c in guild.text_channels}
        existing_voice = {c.name for c in guild.voice_channels}

        r_created = c_created = 0
        for r in snap["roles"]:
            if r["name"] not in existing_roles:
                try:
                    await guild.create_role(name=r["name"], color=discord.Color(r["color"]), permissions=discord.Permissions(r["permissions"]), hoist=r["hoist"])
                    r_created += 1
                except discord.HTTPException:
                    pass

        for cat_name in snap["categories"]:
            if cat_name not in existing_cats:
                try:
                    existing_cats[cat_name] = await guild.create_category(cat_name)
                except discord.HTTPException:
                    pass

        for ch in snap["text_channels"]:
            if ch["name"] not in existing_text:
                try:
                    await guild.create_text_channel(ch["name"], category=existing_cats.get(ch["category"]), topic=ch["topic"])
                    c_created += 1
                except discord.HTTPException:
                    pass

        for ch in snap["voice_channels"]:
            if ch["name"] not in existing_voice:
                try:
                    await guild.create_voice_channel(ch["name"], category=existing_cats.get(ch["category"]))
                    c_created += 1
                except discord.HTTPException:
                    pass

        await interaction.followup.send(f"✅ Loaded backup **`{name}`**: restored **{r_created}** roles and **{c_created}** channels.", ephemeral=True)

    @antialt_group.command(name="setup", description="Configure minimum account age and anti-alt action")
    @app_commands.choices(action=[
        app_commands.Choice(name="Kick", value="kick"),
        app_commands.Choice(name="Ban", value="ban"),
        app_commands.Choice(name="Log / Flag Only", value="flag"),
    ])
    async def antialt_setup(
        self,
        interaction: discord.Interaction,
        enabled: bool,
        min_age_days: int = 7,
        action: Optional[app_commands.Choice[str]] = None,
        block_default_avatar: bool = False,
    ):
        if not self._is_admin(interaction):
            return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
        aa = self._p(interaction.guild.id)["antialt"]
        aa["enabled"] = enabled
        aa["min_age_days"] = max(1, min_age_days)
        if action:
            aa["action"] = action.value
        aa["block_default_avatar"] = block_default_avatar
        self.store.save()
        await interaction.response.send_message(
            f"🛡️ Anti-Alt: **{'ON' if enabled else 'OFF'}** | Min Age: **{aa['min_age_days']}d** | Action: `{aa['action']}` | Block Default Avatar: `{block_default_avatar}`",
            ephemeral=True,
        )

    @automod_group.command(name="setup", description="Configure real-time anti-spam and mass-mention protection")
    @app_commands.choices(punishment=[
        app_commands.Choice(name="Delete Only", value="delete"),
        app_commands.Choice(name="Timeout (10m)", value="timeout"),
        app_commands.Choice(name="Kick", value="kick"),
    ])
    async def automod_setup(
        self,
        interaction: discord.Interaction,
        enabled: bool,
        spam_limit: int = 5,
        spam_window: int = 5,
        max_mentions: int = 5,
        punishment: Optional[app_commands.Choice[str]] = None,
    ):
        if not self._is_admin(interaction):
            return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
        am = self._p(interaction.guild.id)["automod"]
        am["enabled"] = enabled
        am["spam_limit"] = max(2, spam_limit)
        am["spam_window"] = max(2, spam_window)
        am["max_mentions"] = max(2, max_mentions)
        if punishment:
            am["punishment"] = punishment.value
        self.store.save()
        await interaction.response.send_message(
            f"🤖 Auto-Mod: **{'ON' if enabled else 'OFF'}** | Spam: **{am['spam_limit']}/{am['spam_window']}s** | Max Mentions: **{am['max_mentions']}** | Action: `{am['punishment']}`",
            ephemeral=True,
        )

    @branding_group.command(name="color", description="Set Zeeno's custom hex embed color for this server")
    async def branding_color(self, interaction: discord.Interaction, hex_color: str):
        if not self._is_admin(interaction):
            return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
        self._p(interaction.guild.id)["embed_color"] = hex_color.strip()
        self.store.save()
        emb = discord.Embed(title="🎨 Zeeno Branding Updated", description=f"Embed color set to `{hex_color}`.", color=self._embed_color(interaction.guild.id))
        await interaction.response.send_message(embed=emb, ephemeral=True)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        if not self._p(channel.guild.id).get("auto_recover", True):
            return
        try:
            async for entry in channel.guild.audit_logs(limit=2, action=discord.AuditLogAction.channel_delete):
                if (discord.utils.utcnow() - entry.created_at).total_seconds() < 6 and entry.user:
                    if entry.user.id in (BOT_OWNER_ID, channel.guild.owner_id, self.bot.user.id):
                        return
                    wl = self.store.guild(channel.guild.id)["whitelist"]["user_categories"].get(str(entry.user.id), [])
                    if "all" in wl or "channel_delete" in wl:
                        return
                    if isinstance(channel, discord.TextChannel):
                        await channel.guild.create_text_channel(
                            name=channel.name,
                            category=channel.category,
                            topic=channel.topic,
                            overwrites=channel.overwrites,
                            reason="Zeeno Auto-Recovery",
                        )
                    break
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        if not self._p(role.guild.id).get("auto_recover", True) or role.managed:
            return
        try:
            async for entry in role.guild.audit_logs(limit=2, action=discord.AuditLogAction.role_delete):
                if (discord.utils.utcnow() - entry.created_at).total_seconds() < 6 and entry.user:
                    if entry.user.id in (BOT_OWNER_ID, role.guild.owner_id, self.bot.user.id):
                        return
                    wl = self.store.guild(role.guild.id)["whitelist"]["user_categories"].get(str(entry.user.id), [])
                    if "all" in wl or "role_delete" in wl:
                        return
                    await role.guild.create_role(
                        name=role.name,
                        color=role.color,
                        permissions=role.permissions,
                        hoist=role.hoist,
                        mentionable=role.mentionable,
                        reason="Zeeno Auto-Recovery",
                    )
                    break
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.bot:
            return
        aa = self._p(member.guild.id)["antialt"]
        if not aa["enabled"]:
            return

        age_days = (discord.utils.utcnow() - member.created_at).days
        flagged = age_days < aa["min_age_days"] or (aa["block_default_avatar"] and member.avatar is None)
        if not flagged:
            return

        reason = f"Zeeno Anti-Alt: account age {age_days}d (min {aa['min_age_days']}d)"
        try:
            if aa["action"] == "kick":
                await member.kick(reason=reason)
            elif aa["action"] == "ban":
                await member.ban(reason=reason)
        except discord.HTTPException:
            pass

        sec_id = self.store.guild(member.guild.id)["logs"].get("security")
        if sec_id and (ch := member.guild.get_channel(sec_id)):
            emb = discord.Embed(
                title="🕵️ Zeeno Anti-Alt Triggered",
                description=f"**User:** {member.mention} (`{member.id}`)\n**Account Age:** `{age_days}` days\n**Action:** `{aa['action']}`",
                color=discord.Color.orange(),
                timestamp=discord.utils.utcnow(),
            )
            try:
                await ch.send(embed=emb)
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild or not isinstance(message.author, discord.Member):
            return
        member = message.author
        if member.id in (BOT_OWNER_ID, message.guild.owner_id) or member.guild_permissions.administrator:
            return

        am = self._p(message.guild.id)["automod"]
        if not am["enabled"]:
            return

        triggered_reason = None
        if len(message.mentions) + len(message.role_mentions) >= am["max_mentions"]:
            triggered_reason = f"Mass mention ({len(message.mentions) + len(message.role_mentions)} mentions)"

        now = time.monotonic()
        dq = self.spam_tracker[message.guild.id][member.id]
        dq.append(now)
        while dq and now - dq[0] > am["spam_window"]:
            dq.popleft()
        if len(dq) >= am["spam_limit"]:
            dq.clear()
            triggered_reason = f"Spam ({am['spam_limit']} msgs / {am['spam_window']}s)"

        if not triggered_reason:
            return

        try:
            await message.delete()
        except discord.HTTPException:
            pass

        try:
            if am["punishment"] == "timeout":
                await member.timeout(discord.utils.utcnow() + datetime.timedelta(minutes=10), reason=f"Zeeno Auto-Mod: {triggered_reason}")
            elif am["punishment"] == "kick":
                await member.kick(reason=f"Zeeno Auto-Mod: {triggered_reason}")
        except discord.HTTPException:
            pass
