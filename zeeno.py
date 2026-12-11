import asyncio
from collections import defaultdict, deque
import datetime
import json
import os
import random
import re
import string
import time
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from premium_features import PremiumCog

BOT_OWNER_ID = 1443810072265363518
DATA_FILE = os.getenv("DATA_FILE", "zeeno_data.json")
INVITE_REGEX = re.compile(r"(discord\.gg/|discord\.com/invite/|discordapp\.com/invite/)", re.IGNORECASE)


def get_prefix(bot: commands.Bot, message: discord.Message):
    if message.author.id == BOT_OWNER_ID:
        return ["", "!"]
    return "!"


# ==========================================
# Dropdown Choices (Actions & Categories)
# ==========================================
ACTION_CHOICES = [
    app_commands.Choice(name="Banning Members", value="ban"),
    app_commands.Choice(name="Kicking Members", value="kick"),
    app_commands.Choice(name="Deleting Roles", value="role_delete"),
    app_commands.Choice(name="Creating Roles", value="role_create"),
    app_commands.Choice(name="Deleting Channels", value="channel_delete"),
    app_commands.Choice(name="Creating Channels", value="channel_create"),
    app_commands.Choice(name="Adding Bots", value="bot_add"),
    app_commands.Choice(name="Giving Dangerous Permissions", value="dangerous_perms"),
    app_commands.Choice(name="Giving Administration Roles", value="admin_role"),
    app_commands.Choice(name="Pruning Members", value="prune"),
    app_commands.Choice(name="Sending invite links", value="invite_link"),
    app_commands.Choice(name="Pinging @everyone and/or @here", value="mention"),
    app_commands.Choice(name="Changing Vanity URL", value="vanity"),
    app_commands.Choice(name="Ghost pinging", value="ghost_ping"),
    app_commands.Choice(name="Creating Webhooks", value="webhook_create"),
    app_commands.Choice(name="Renaming Server", value="server_rename"),
    app_commands.Choice(name="Updating Server Icon", value="icon_update"),
    app_commands.Choice(name="Renaming Roles", value="role_rename"),
    app_commands.Choice(name="Renaming Channels", value="channel_rename"),
    app_commands.Choice(name="Deleting Emojis", value="emoji_delete"),
    app_commands.Choice(name="Renaming Emojis", value="emoji_rename"),
    app_commands.Choice(name="Deleting Invites", value="invite_delete"),
]

USER_CATEGORY_CHOICES = [
    app_commands.Choice(name="Users: All", value="all"),
    app_commands.Choice(name="Users: Ban", value="ban"),
    app_commands.Choice(name="Users: Kick", value="kick"),
    app_commands.Choice(name="Users: Bot-Add", value="bot_add"),
    app_commands.Choice(name="Users: Role-Update", value="dangerous_perms"),
    app_commands.Choice(name="Users: Role-Add", value="admin_role"),
    app_commands.Choice(name="Users: Channel-Create", value="channel_create"),
    app_commands.Choice(name="Users: Channel-Delete", value="channel_delete"),
    app_commands.Choice(name="Users: Role-Create", value="role_create"),
    app_commands.Choice(name="Users: Role-Delete", value="role_delete"),
    app_commands.Choice(name="Users: Invite-Link", value="invite_link"),
    app_commands.Choice(name="Users: Prune", value="prune"),
    app_commands.Choice(name="Users: Ghost-Ping", value="ghost_ping"),
    app_commands.Choice(name="Users: Mention", value="mention"),
    app_commands.Choice(name="Users: Webhook-Create", value="webhook_create"),
    app_commands.Choice(name="Users: Server-Rename", value="server_rename"),
    app_commands.Choice(name="Users: Icon-Update", value="icon_update"),
    app_commands.Choice(name="Users: Channel-Rename", value="channel_rename"),
    app_commands.Choice(name="Users: Role-Rename", value="role_rename"),
    app_commands.Choice(name="Users: Emoji-Delete", value="emoji_delete"),
    app_commands.Choice(name="Users: Emoji-Rename", value="emoji_rename"),
    app_commands.Choice(name="Users: Invite-Delete", value="invite_delete"),
    app_commands.Choice(name="Users: Vanity", value="vanity"),
]

ROLE_CATEGORY_CHOICES = [
    app_commands.Choice(name="Roles: All", value="all"),
    app_commands.Choice(name="Roles: Ban", value="ban"),
    app_commands.Choice(name="Roles: Kick", value="kick"),
    app_commands.Choice(name="Roles: Bot-Add", value="bot_add"),
    app_commands.Choice(name="Roles: Role-Update", value="dangerous_perms"),
    app_commands.Choice(name="Roles: Role-Add", value="admin_role"),
    app_commands.Choice(name="Roles: Channel-Create", value="channel_create"),
    app_commands.Choice(name="Roles: Channel-Delete", value="channel_delete"),
    app_commands.Choice(name="Roles: Role-Create", value="role_create"),
    app_commands.Choice(name="Roles: Role-Delete", value="role_delete"),
    app_commands.Choice(name="Roles: Invite-Link", value="invite_link"),
    app_commands.Choice(name="Roles: Prune", value="prune"),
    app_commands.Choice(name="Roles: Ghost-Ping", value="ghost_ping"),
    app_commands.Choice(name="Roles: Mention", value="mention"),
    app_commands.Choice(name="Roles: Webhook-Create", value="webhook_create"),
    app_commands.Choice(name="Roles: Server-Rename", value="server_rename"),
    app_commands.Choice(name="Roles: Icon-Update", value="icon_update"),
    app_commands.Choice(name="Roles: Channel-Rename", value="channel_rename"),
    app_commands.Choice(name="Roles: Role-Rename", value="role_rename"),
    app_commands.Choice(name="Roles: Emoji-Delete", value="emoji_delete"),
    app_commands.Choice(name="Roles: Emoji-Rename", value="emoji_rename"),
    app_commands.Choice(name="Roles: Invite-Delete", value="invite_delete"),
    app_commands.Choice(name="Roles: Vanity", value="vanity"),
]

CHANNEL_CATEGORY_CHOICES = [
    app_commands.Choice(name="Channels: All", value="all"),
    app_commands.Choice(name="Channels: Invite-Link", value="invite_link"),
    app_commands.Choice(name="Channels: Mention", value="mention"),
    app_commands.Choice(name="Channels: Ghost-Ping", value="ghost_ping"),
]

PUNISHMENT_CHOICES = [
    app_commands.Choice(name="Ban", value="ban"),
    app_commands.Choice(name="Kick", value="kick"),
    app_commands.Choice(name="Strip Roles", value="strip_roles"),
    app_commands.Choice(name="Timeout (1h)", value="timeout"),
]

ALL_ACTION_KEYS = [c.value for c in ACTION_CHOICES]


# ==========================================
# Persistent Storage (Railway Volume Ready)
# ==========================================
class Store:
    def __init__(self, path: str = DATA_FILE):
        self.path = path
        parent = os.path.dirname(self.path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.data: dict = self._load()
        self._save_task: Optional[asyncio.Task] = None

    def _default_guild(self) -> dict:
        return {
            "logs": {"mod": None, "security": None, "verification": ["all"]},
            "mute_role": None,
            "locked_channels": [],
            "enabled_actions": {k: True for k in ALL_ACTION_KEYS},
            "limits": {
                k: 2 if "delete" in k or k in ("ban", "kick", "vanity", "bot_add", "admin_role") else 3
                for k in ALL_ACTION_KEYS
            } | {"window_seconds": 10},
            "punishments": {
                k: "ban" if k in ("ban", "bot_add", "admin_role", "vanity") else "strip_roles"
                for k in ALL_ACTION_KEYS
            } | {"honeypot": "ban"},
            "whitelist": {"user_categories": {}, "role_categories": {}, "channel_categories": {}},
            "cmd_perms": {},
            "honeypot": {
                "channels": [],
                "staff_roles": [],
                "dm_user": True,
                "create_invite": False,
                "warn_channel": True,
                "include_message": True,
                "delete_15_minutes": False,
                "warmer": False,
                "daily_rename": None,
                "custom_dm": None,
                "custom_warn": None,
            },
            "joinguard": {"enabled": False, "threshold": 10, "window": 10, "paused": False},
            "verification": {
                "enabled": False,
                "type": "button",
                "channel_id": None,
                "unverified_role_id": None,
                "verified_role_id": None,
                "adaptive_strictness": "medium",
                "allowlist": [],
                "passcodes": [],
                "captcha": {
                    "color": "#4A90E2",
                    "length": 6,
                    "lines": 4,
                    "numbers": True,
                    "sensitive": False,
                    "timeout": 120,
                },
                "webcheck": {"alts_action": "kick", "block_vpn": True},
                "stats": {"verified_count": 0, "failed_count": 0},
            },
        }

    def _load(self) -> dict:
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                pass
        return {"guilds": {}}

    def _write_sync(self) -> None:
        tmp = f"{self.path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
        os.replace(tmp, self.path)

    async def _debounced_save(self) -> None:
        await asyncio.sleep(0.5)
        await asyncio.to_thread(self._write_sync)

    def save(self) -> None:
        try:
            loop = asyncio.get_running_loop()
            if self._save_task and not self._save_task.done():
                self._save_task.cancel()
            self._save_task = loop.create_task(self._debounced_save())
        except RuntimeError:
            self._write_sync()

    def guild(self, guild_id: int) -> dict:
        gid = str(guild_id)
        if gid not in self.data["guilds"]:
            self.data["guilds"][gid] = self._default_guild()
            self.save()
        return self.data["guilds"][gid]


store = Store()


# ==========================================
# Bot Setup & Helpers
# ==========================================
intents = discord.Intents.default()
intents.members = True
intents.guilds = True
intents.moderation = True
intents.messages = True
intents.message_content = True


class ZeenoBot(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix=get_prefix,
            intents=intents,
            owner_id=BOT_OWNER_ID,
            case_insensitive=True,
            help_command=None,
        )
        self.action_tracker: dict[int, dict[int, dict[str, deque[float]]]] = defaultdict(
            lambda: defaultdict(lambda: defaultdict(deque))
        )
        self.join_tracker: dict[int, deque[float]] = defaultdict(deque)
        self.pending_verifications: dict[int, str] = {}

    async def setup_hook(self):
        await self.add_cog(PremiumCog(self, store))
        await self.tree.sync()
        print("Zeeno + all free Premium modules synced.")

    async def on_ready(self):
        print(f"Zeeno online as {self.user} ({self.user.id}) in {len(self.guilds)} servers.")


bot = ZeenoBot()


def is_admin_or_owner(interaction: discord.Interaction) -> bool:
    if interaction.user.id == BOT_OWNER_ID:
        return True
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        return False
    return interaction.user.id == interaction.guild.owner_id or interaction.user.guild_permissions.administrator


def has_command_perm(interaction: discord.Interaction, perm_name: str) -> bool:
    if is_admin_or_owner(interaction):
        return True
    if not interaction.guild:
        return False
    perms = store.guild(interaction.guild.id)["cmd_perms"].get(str(interaction.user.id), [])
    return perm_name in perms or "*" in perms


def is_whitelisted(
    guild: discord.Guild,
    member: Optional[discord.Member],
    action_key: str = "all",
    channel_id: Optional[int] = None,
) -> bool:
    if member is None:
        return False
    if member.id in (BOT_OWNER_ID, guild.owner_id, bot.user.id):
        return True
    wl = store.guild(guild.id)["whitelist"]
    if any(k in wl["user_categories"].get(str(member.id), []) for k in ("all", action_key)):
        return True
    for role in member.roles:
        if any(k in wl["role_categories"].get(str(role.id), []) for k in ("all", action_key)):
            return True
    if channel_id and any(k in wl["channel_categories"].get(str(channel_id), []) for k in ("all", action_key)):
        return True
    return False


async def send_log(guild: discord.Guild, category: str, embed: discord.Embed):
    gdata = store.guild(guild.id)
    if category == "verification":
        if "all" not in gdata["logs"]["verification"] and not gdata["logs"]["verification"]:
            return
        ch_id = gdata["logs"].get("security") or gdata["logs"].get("mod")
    else:
        ch_id = gdata["logs"].get(category)
    if ch_id:
        ch = guild.get_channel(ch_id)
        if isinstance(ch, discord.TextChannel):
            try:
                await ch.send(embed=embed)
            except discord.HTTPException:
                pass


async def apply_punishment(guild: discord.Guild, target: discord.Member, punishment: str, reason: str):
    if target.id in (BOT_OWNER_ID, guild.owner_id, bot.user.id):
        return
    if guild.me and target.top_role >= guild.me.top_role:
        return
    try:
        if punishment == "ban":
            await guild.ban(target, reason=reason)
        elif punishment == "kick":
            await guild.kick(target, reason=reason)
        elif punishment == "timeout":
            await target.timeout(datetime.timedelta(hours=1), reason=reason)
        elif punishment == "strip_roles":
            removable = [
                r for r in target.roles
                if r != guild.default_role and not r.managed and (not guild.me or r < guild.me.top_role)
            ]
            if removable:
                await target.remove_roles(*removable, reason=reason)
    except discord.HTTPException:
        pass


async def trigger_antinuke(
    guild: discord.Guild,
    action_key: str,
    actor: Optional[discord.Member] = None,
    audit_action: Optional[discord.AuditLogAction] = None,
    channel_id: Optional[int] = None,
):
    gdata = store.guild(guild.id)
    if not gdata["enabled_actions"].get(action_key, True):
        return

    if actor is None and audit_action is not None:
        try:
            async for entry in guild.audit_logs(limit=3, action=audit_action):
                if (discord.utils.utcnow() - entry.created_at).total_seconds() < 8 and entry.user:
                    actor = guild.get_member(entry.user.id)
                    break
        except discord.HTTPException:
            return

    if not actor or is_whitelisted(guild, actor, action_key, channel_id):
        return

    limit = gdata["limits"].get(action_key, 3)
    window = gdata["limits"].get("window_seconds", 10)
    punishment = gdata["punishments"].get(action_key, "strip_roles")

    now = time.monotonic()
    dq = bot.action_tracker[guild.id][actor.id][action_key]
    dq.append(now)
    while dq and now - dq[0] > window:
        dq.popleft()

    if len(dq) >= limit:
        dq.clear()
        reason = f"Zeeno Anti-Nuke: {action_key} ({limit}/{window}s)"
        await apply_punishment(guild, actor, punishment, reason)
        emb = discord.Embed(
            title="🚨 Zeeno Anti-Nuke Triggered",
            description=f"**Offender:** {actor.mention} (`{actor.id}`)\n**Action:** `{action_key}`\n**Punishment:** `{punishment}`",
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow(),
        )
        asyncio.create_task(send_log(guild, "security", emb))


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    msg = f"❌ Error: {error}"
    if isinstance(error, app_commands.MissingPermissions):
        msg = "❌ You don't have permission to use this command."
    elif isinstance(error, app_commands.BotMissingPermissions):
        msg = "❌ Zeeno is missing required server permissions."
    elif isinstance(error, app_commands.CommandInvokeError):
        msg = f"❌ Action failed: `{error.original}`"

    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


# ==========================================
# Anti-Nuke, Honeypot & JoinGuard Listeners
# ==========================================
@bot.event
async def on_guild_channel_delete(channel: discord.abc.GuildChannel):
    asyncio.create_task(trigger_antinuke(channel.guild, "channel_delete", audit_action=discord.AuditLogAction.channel_delete, channel_id=channel.id))


@bot.event
async def on_guild_channel_create(channel: discord.abc.GuildChannel):
    asyncio.create_task(trigger_antinuke(channel.guild, "channel_create", audit_action=discord.AuditLogAction.channel_create, channel_id=channel.id))


@bot.event
async def on_guild_channel_update(before: discord.abc.GuildChannel, after: discord.abc.GuildChannel):
    if before.name != after.name:
        asyncio.create_task(trigger_antinuke(after.guild, "channel_rename", audit_action=discord.AuditLogAction.channel_update, channel_id=after.id))


@bot.event
async def on_guild_role_delete(role: discord.Role):
    asyncio.create_task(trigger_antinuke(role.guild, "role_delete", audit_action=discord.AuditLogAction.role_delete))


@bot.event
async def on_guild_role_create(role: discord.Role):
    asyncio.create_task(trigger_antinuke(role.guild, "role_create", audit_action=discord.AuditLogAction.role_create))


@bot.event
async def on_guild_role_update(before: discord.Role, after: discord.Role):
    if before.name != after.name:
        asyncio.create_task(trigger_antinuke(after.guild, "role_rename", audit_action=discord.AuditLogAction.role_update))
    if not before.permissions.administrator and after.permissions.administrator:
        asyncio.create_task(trigger_antinuke(after.guild, "dangerous_perms", audit_action=discord.AuditLogAction.role_update))


@bot.event
async def on_member_ban(guild: discord.Guild, user: discord.User):
    asyncio.create_task(trigger_antinuke(guild, "ban", audit_action=discord.AuditLogAction.ban))


@bot.event
async def on_member_remove(member: discord.Member):
    async def _check_kick():
        try:
            async for entry in member.guild.audit_logs(limit=2, action=discord.AuditLogAction.kick):
                if entry.target and entry.target.id == member.id and (discord.utils.utcnow() - entry.created_at).total_seconds() < 6:
                    await trigger_antinuke(member.guild, "kick", actor=member.guild.get_member(entry.user.id))
                    break
        except discord.HTTPException:
            pass
    asyncio.create_task(_check_kick())


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member):
    added_roles = [r for r in after.roles if r not in before.roles]
    if any(r.permissions.administrator for r in added_roles):
        asyncio.create_task(trigger_antinuke(after.guild, "admin_role", audit_action=discord.AuditLogAction.member_role_update))


@bot.event
async def on_webhooks_update(channel: discord.abc.GuildChannel):
    asyncio.create_task(trigger_antinuke(channel.guild, "webhook_create", audit_action=discord.AuditLogAction.webhook_create, channel_id=channel.id))


@bot.event
async def on_guild_update(before: discord.Guild, after: discord.Guild):
    if before.name != after.name:
        asyncio.create_task(trigger_antinuke(after, "server_rename", audit_action=discord.AuditLogAction.guild_update))
    if before.icon != after.icon:
        asyncio.create_task(trigger_antinuke(after, "icon_update", audit_action=discord.AuditLogAction.guild_update))
    if before.vanity_url_code != after.vanity_url_code:
        asyncio.create_task(trigger_antinuke(after, "vanity", audit_action=discord.AuditLogAction.guild_update))


@bot.event
async def on_guild_emojis_update(guild: discord.Guild, before: tuple[discord.Emoji, ...], after: tuple[discord.Emoji, ...]):
    if len(after) < len(before):
        asyncio.create_task(trigger_antinuke(guild, "emoji_delete", audit_action=discord.AuditLogAction.emoji_delete))
    else:
        before_map = {e.id: e.name for e in before}
        if any(e.id in before_map and before_map[e.id] != e.name for e in after):
            asyncio.create_task(trigger_antinuke(guild, "emoji_rename", audit_action=discord.AuditLogAction.emoji_update))


@bot.event
async def on_invite_delete(invite: discord.Invite):
    if invite.guild:
        asyncio.create_task(trigger_antinuke(invite.guild, "invite_delete", audit_action=discord.AuditLogAction.invite_delete))


@bot.event
async def on_member_join(member: discord.Member):
    guild = member.guild
    gdata = store.guild(guild.id)

    if member.bot:
        asyncio.create_task(trigger_antinuke(guild, "bot_add", audit_action=discord.AuditLogAction.bot_add))

    jg = gdata["joinguard"]
    if jg["enabled"]:
        now = time.monotonic()
        dq = bot.join_tracker[guild.id]
        dq.append(now)
        while dq and now - dq[0] > jg["window"]:
            dq.popleft()
        if len(dq) >= jg["threshold"] and not jg["paused"]:
            jg["paused"] = True
            store.save()
            try:
                for inv in await guild.invites():
                    await inv.delete(reason="Zeeno JoinGuard: join surge detected")
            except discord.HTTPException:
                pass
            emb = discord.Embed(
                title="🛡️ Zeeno JoinGuard Activated",
                description=f"Detected **{len(dq)}** joins in **{jg['window']}s**. Invites cleared.",
                color=discord.Color.orange(),
                timestamp=discord.utils.utcnow(),
            )
            asyncio.create_task(send_log(guild, "security", emb))

    ver = gdata["verification"]
    if ver["enabled"] and ver["unverified_role_id"] and not member.bot:
        role = guild.get_role(ver["unverified_role_id"])
        if role:
            try:
                await member.add_roles(role, reason="Zeeno verification required")
            except discord.HTTPException:
                pass


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    # Respond with prefix when someone directly tags @Zeeno
    if bot.user and message.content.strip() in (f"<@{bot.user.id}>", f"<@!{bot.user.id}>"):
        emb = discord.Embed(
            title="🛡️ Zeeno Security",
            description=(
                f"Hey {message.author.mention}! Here is how to use **Zeeno**:\n\n"
                f"• **Prefix:** `!`\n"
                f"• **Slash Commands:** `/` (Recommended)\n"
                f"• **Help Menu:** Type `/help` or `!help` to view all commands & functions."
            ),
            color=discord.Color.blurple(),
        )
        if message.author.id == BOT_OWNER_ID:
            emb.set_footer(text="Bot Owner detected: No-Prefix mode is active for you.")
        await message.reply(embed=emb, mention_author=False)
        return

    if message.guild and isinstance(message.author, discord.Member):
        member = message.author
        guild = message.guild
        gdata = store.guild(guild.id)

        hp = gdata["honeypot"]
        if message.channel.id in hp["channels"]:
            if not is_whitelisted(guild, member, "all", message.channel.id) and not any(r.id in hp["staff_roles"] for r in member.roles):
                try:
                    await message.delete()
                except discord.HTTPException:
                    pass
                if hp["dm_user"]:
                    try:
                        await member.send(hp["custom_dm"] or f"You triggered a honeypot channel in **{guild.name}**.")
                    except discord.HTTPException:
                        pass
                if hp["warn_channel"]:
                    try:
                        await message.channel.send(hp["custom_warn"] or f"⚠️ {member.mention} triggered a honeypot trap.", delete_after=8)
                    except discord.HTTPException:
                        pass
                await apply_punishment(guild, member, gdata["punishments"].get("honeypot", "ban"), "Triggered Zeeno honeypot")
                if hp.get("include_message", True):
                    emb = discord.Embed(
                        title="🍯 Honeypot Triggered",
                        description=f"**User:** {member.mention} (`{member.id}`)\n**Channel:** {message.channel.mention}\n**Content:** `{message.content[:200]}`",
                        color=discord.Color.dark_red(),
                        timestamp=discord.utils.utcnow(),
                    )
                    asyncio.create_task(send_log(guild, "security", emb))
                return

        if INVITE_REGEX.search(message.content) and not is_whitelisted(guild, member, "invite_link", message.channel.id):
            if gdata["enabled_actions"].get("invite_link", True):
                try:
                    await message.delete()
                except discord.HTTPException:
                    pass
                asyncio.create_task(trigger_antinuke(guild, "invite_link", actor=member, channel_id=message.channel.id))

        if message.mention_everyone and not is_whitelisted(guild, member, "mention", message.channel.id):
            if gdata["enabled_actions"].get("mention", True):
                try:
                    await message.delete()
                except discord.HTTPException:
                    pass
                asyncio.create_task(trigger_antinuke(guild, "mention", actor=member, channel_id=message.channel.id))

    await bot.process_commands(message)


@bot.event
async def on_message_delete(message: discord.Message):
    if not message.guild or message.author.bot or not isinstance(message.author, discord.Member):
        return
    if (message.mentions or message.role_mentions) and (discord.utils.utcnow() - message.created_at).total_seconds() < 15:
        asyncio.create_task(trigger_antinuke(message.guild, "ghost_ping", actor=message.author, channel_id=message.channel.id))


# ==========================================
# Interactive Embed Help Menu
# ==========================================
HELP_PAGES: dict[str, tuple[str, str]] = {
    "antinuke": (
        "🛡️ Anti-Nuke & Server Protection",
        "\n".join([
            "`/setup` — One-click setup (logs, mute role, JoinGuard)",
            "`/enable <action>` — Turn on an anti-nuke protection",
            "`/disable <action>` — Turn off an anti-nuke protection",
            "`/setlimit <action> <limit>` — Set max actions allowed in window",
            "`/setpunishment <action> <punishment>` — Set punishment (ban/kick/strip/timeout)",
            "`/settings` — View current anti-nuke limits & punishments",
            "`/scan` — Check what is unprotected in this server",
            "`/server` — Server overview & active protections",
            "`/joinguard` — Auto-pause invites when joins surge",
            "`/setpfp <image>` — Change the server icon (PFP)",
            "`/setbanner <image>` — Change the server banner (Boost Lv2+)",
            "`/invite` — Get Zeeno's invite link",
            "`/premium` — View unlocked premium features",
        ]),
    ),
    "moderation": (
        "🔨 Moderation & Channel Control",
        "\n".join([
            "`/ban <user> [time] [reason] [delete_days]` — Ban or temp-ban a user",
            "`/unban <user_id>` — Unban a user by ID",
            "`/softban <member>` — Ban & unban to purge recent messages",
            "`/kick <member> [reason]` — Kick a member",
            "`/mute <member> [minutes]` — Time out a member",
            "`/unmute <member>` — Remove a member's timeout",
            "`/setmuterole [role]` — Create or pick the Muted role",
            "`/clear <amount>` — Bulk delete 1–100 messages",
            "`/lock [channel]` — Lock a text channel",
            "`/unlock [channel]` — Unlock a text channel",
            "`/lockall` — Lock every text channel in the server",
            "`/unlockall` — Unlock every channel Zeeno locked",
            "`/user [member]` — View user info, roles & permissions",
            "`/logs mod|security|verification` — Configure log channels",
        ]),
    ),
    "honeypot": (
        "🍯 Honeypot Trap System",
        "\n".join([
            "`/honeypot setup [channel]` — Create `#honeypot` or pick a channel",
            "`/honeypot add <channel>` — Add another honeypot channel",
            "`/honeypot remove <channel>` — Stop watching a honeypot channel",
            "`/honeypot off` — Disable all honeypot channels",
            "`/honeypot action <punishment>` — Set punishment for posting there",
            "`/honeypot options` — Configure staff roles, DM, invite, warning & logs",
            "`/honeypot extras` — Configure daily warmer message & daily rename",
            "`/honeypot text` — Set custom DM and channel warning text",
            "`/honeypot status` — Show current honeypot settings",
        ]),
    ),
    "verification": (
        "✅ Verification & Captcha",
        "\n".join([
            "`/verify [answer]` — Verify yourself",
            "`/captcha` — Get an image captcha challenge with modal",
            "`/verification enable|disable|reset` — Toggle or reset verification",
            "`/verification type <mode>` — Choose Button, Captcha, Passcode, Allowlist, or Webcheck",
            "`/verification setup_channel` — Create `#verify` channel with button",
            "`/verification setup_role` — Create the Unverified role",
            "`/verification set_verified <role>` — Set role given after verifying",
            "`/verification update_role` — Sync unverified permissions across channels",
            "`/verification verify <member>` — Manually verify a member",
            "`/verification verify_all` — Verify all unverified members",
            "`/verification verify_existing` — Mark all existing members as verified",
            "`/verification stats` — View verified & failed counts",
            "`/verification captcha ...` — Customize color, length, lines, numbers, case, timeout",
            "`/verification allowlist|passcode|webcheck|adaptive ...` — Advanced verification rules",
        ]),
    ),
    "whitelist": (
        "📜 Whitelist & Command Permissions",
        "\n".join([
            "`/whitelist add_user <user> <category>` — Whitelist a user for an action",
            "`/whitelist remove_user <user> <category>` — Remove user from whitelist",
            "`/whitelist view_users <category>` — View whitelisted users",
            "`/whitelist add_role <role> <category>` — Whitelist a role for an action",
            "`/whitelist remove_role <role> <category>` — Remove role from whitelist",
            "`/whitelist view_roles <category>` — View whitelisted roles",
            "`/whitelist add_channel <channel> <category>` — Whitelist a channel",
            "`/whitelist remove_channel <channel> <category>` — Remove channel from whitelist",
            "`/whitelist view_channels <category>` — View whitelisted channels",
            "`/permission add|remove <member> <cmd>` — Grant or revoke a mod command",
            "`/permission reset|reset_id` — Clear all command permissions for a user",
            "`/permission view_permission|view_user` — Inspect command permissions",
        ]),
    ),
    "emergency": (
        "🚨 Emergency, Backups & Auto-Mod",
        "\n".join([
            "`/emergency lockdown` — Lock all channels, clear invites & strip risky roles",
            "`/emergency restore` — Undo lockdown and restore saved role permissions",
            "`/emergency autorecover <bool>` — Auto-recreate deleted channels & roles",
            "`/emergency leave` — Make Zeeno leave the server (owner only)",
            "`/backup create|list|load` — Snapshot & restore server roles/channels",
            "`/antialt setup` — Block new accounts or default avatars on join",
            "`/automod setup` — Real-time anti-spam and mass-mention protection",
            "`/branding color <hex>` — Customize Zeeno's embed color",
        ]),
    ),
    "owner": (
        "👑 Bot Owner No-Prefix Commands",
        "\n".join([
            "`ping` — Check Zeeno latency",
            "`sync` — Sync all slash commands globally",
            "`ban <user> [reason]` / `unban <id>` — Ban or unban without prefix",
            "`kick <member>` / `mute <member> [mins]` / `unmute <member>` — Quick mod actions",
            "`clear [amount]` — Purge messages quickly",
            "`lock [channel]` / `unlock [channel]` — Lock or unlock a channel",
            "`wl <member> [category]` / `unwl <member> [category]` — Quick user whitelist",
        ]),
    ),
}


def build_help_embed(category_key: Optional[str] = None) -> discord.Embed:
    if category_key and category_key in HELP_PAGES:
        title, desc = HELP_PAGES[category_key]
        emb = discord.Embed(title=title, description=desc, color=discord.Color.blurple())
        emb.set_footer(text="Zeeno Security • Prefix: ! | Slash: /")
        return emb

    emb = discord.Embed(
        title="🛡️ Zeeno — Help & Command Directory",
        description=(
            "**Prefix:** `!` • **Slash Commands:** `/` • **Owner:** No-Prefix\n"
            "Select a category from the dropdown below to view every command and its function."
        ),
        color=discord.Color.blurple(),
    )
    for key, (title, _) in HELP_PAGES.items():
        emb.add_field(name=title, value=f"Select **{title.split(' ', 1)[1]}** below", inline=True)
    emb.set_footer(text="Tag @Zeeno anytime to check the prefix.")
    return emb


class HelpCategorySelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Overview", value="home", emoji="🏠", description="Return to main help menu"),
            discord.SelectOption(label="Anti-Nuke & Server", value="antinuke", emoji="🛡️", description="Protection, limits, JoinGuard, PFP/Banner"),
            discord.SelectOption(label="Moderation", value="moderation", emoji="🔨", description="Ban, kick, mute, lock, clear, logs"),
            discord.SelectOption(label="Honeypot", value="honeypot", emoji="🍯", description="Trap channels & auto-punishments"),
            discord.SelectOption(label="Verification", value="verification", emoji="✅", description="Button, image captcha, passcodes, allowlist"),
            discord.SelectOption(label="Whitelist & Perms", value="whitelist", emoji="📜", description="User/role/channel whitelists & mod perms"),
            discord.SelectOption(label="Emergency & Auto-Mod", value="emergency", emoji="🚨", description="Lockdown, backups, anti-alt, auto-mod"),
            discord.SelectOption(label="Owner No-Prefix", value="owner", emoji="👑", description="Bot Owner quick commands"),
        ]
        super().__init__(placeholder="Choose a command category...", options=options)

    async def callback(self, interaction: discord.Interaction):
        val = None if self.values[0] == "home" else self.values[0]
        await interaction.response.edit_message(embed=build_help_embed(val), view=self.view)


class HelpView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=180)
        self.add_item(HelpCategorySelect())


# ==========================================
# Verification View & Logic
# ==========================================
class VerifyButtonView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Verify", style=discord.ButtonStyle.success, emoji="✅", custom_id="zeeno_verify_btn")
    async def verify_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await complete_member_verification(interaction, answer=None)


async def complete_member_verification(interaction: discord.Interaction, answer: Optional[str]):
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        return
    ver = store.guild(interaction.guild.id)["verification"]
    member = interaction.user
    mode = ver["type"]

    if mode == "allowlist" and member.id not in ver["allowlist"]:
        ver["stats"]["failed_count"] += 1
        store.save()
        return await interaction.response.send_message("❌ You are not on the verification allowlist.", ephemeral=True)

    if mode == "passcode":
        if not answer or answer not in ver["passcodes"]:
            ver["stats"]["failed_count"] += 1
            store.save()
            return await interaction.response.send_message("❌ Invalid or missing passcode. Use `/verify answer:<code>`.", ephemeral=True)

    if mode == "captcha":
        cap = ver["captcha"]
        expected = bot.pending_verifications.get(member.id)
        if not expected:
            pool = string.ascii_uppercase + (string.digits if cap["numbers"] else "")
            code = "".join(random.choice(pool) for _ in range(cap["length"]))
            bot.pending_verifications[member.id] = code
            await interaction.response.send_message(
                f"🧩 Your captcha code is: **`{code}`**\nRun `/verify answer:{code}` (or use `/captcha` for an image) within `{cap['timeout']}s`.",
                ephemeral=True,
            )

            async def _expire():
                await asyncio.sleep(cap["timeout"])
                bot.pending_verifications.pop(member.id, None)

            asyncio.create_task(_expire())
            return

        given = answer or ""
        if not cap["sensitive"]:
            given, expected = given.upper(), expected.upper()
        if given != expected:
            ver["stats"]["failed_count"] += 1
            store.save()
            return await interaction.response.send_message("❌ Captcha mismatch. Try again.", ephemeral=True)
        bot.pending_verifications.pop(member.id, None)

    unver_role = interaction.guild.get_role(ver.get("unverified_role_id") or 0)
    ver_role = interaction.guild.get_role(ver.get("verified_role_id") or 0)
    if unver_role and unver_role in member.roles:
        await member.remove_roles(unver_role, reason="Zeeno verification passed")
    if ver_role and ver_role not in member.roles:
        await member.add_roles(ver_role, reason="Zeeno verification passed")

    ver["stats"]["verified_count"] += 1
    store.save()
    emb = discord.Embed(title="✅ Member Verified", description=f"{member.mention} (`{member.id}`) verified via `{mode}`.", color=discord.Color.green())
    asyncio.create_task(send_log(interaction.guild, "verification", emb))
    await interaction.response.send_message("✅ You are now verified!", ephemeral=True)


# ==========================================
# Slash Command Groups
# ==========================================
honeypot_group = app_commands.Group(name="honeypot", description="Honeypot trap configuration", guild_only=True)
logs_group = app_commands.Group(name="logs", description="Moderation, security, and verification logs", guild_only=True)
permission_group = app_commands.Group(name="permission", description="Manage per-user command permissions", guild_only=True)
whitelist_group = app_commands.Group(name="whitelist", description="Manage whitelisted users, roles, and channels", guild_only=True)

verification_group = app_commands.Group(name="verification", description="Member verification settings", guild_only=True)
ver_adaptive = app_commands.Group(name="adaptive", description="Adaptive verification settings", parent=verification_group)
ver_allowlist = app_commands.Group(name="allowlist", description="Verification allowlist", parent=verification_group)
ver_captcha = app_commands.Group(name="captcha", description="Captcha verification settings", parent=verification_group)
ver_passcode = app_commands.Group(name="passcode", description="Passcode verification settings", parent=verification_group)
ver_webcheck = app_commands.Group(name="webcheck", description="Webcheck anti-alt and VPN settings", parent=verification_group)


# ------------------------------------------
# Top-Level Commands
# ------------------------------------------
@bot.tree.command(name="help", description="Show all Zeeno commands and their functions")
@app_commands.choices(category=[
    app_commands.Choice(name="Anti-Nuke & Server", value="antinuke"),
    app_commands.Choice(name="Moderation", value="moderation"),
    app_commands.Choice(name="Honeypot", value="honeypot"),
    app_commands.Choice(name="Verification", value="verification"),
    app_commands.Choice(name="Whitelist & Permissions", value="whitelist"),
    app_commands.Choice(name="Emergency & Auto-Mod", value="emergency"),
    app_commands.Choice(name="Owner No-Prefix", value="owner"),
])
async def help_cmd(interaction: discord.Interaction, category: Optional[app_commands.Choice[str]] = None):
    cat_key = category.value if category else None
    await interaction.response.send_message(embed=build_help_embed(cat_key), view=HelpView())


@bot.command(name="help")
async def prefix_help_cmd(ctx: commands.Context, category: Optional[str] = None):
    cat_key = category.lower().strip() if category and category.lower().strip() in HELP_PAGES else None
    await ctx.reply(embed=build_help_embed(cat_key), view=HelpView(), mention_author=False)


@bot.tree.command(name="enable", description="Turn on one anti-nuke protection in Zeeno")
@app_commands.guild_only()
@app_commands.choices(action=ACTION_CHOICES)
async def enable_cmd(interaction: discord.Interaction, action: app_commands.Choice[str]):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    store.guild(interaction.guild.id)["enabled_actions"][action.value] = True
    store.save()
    await interaction.response.send_message(f"✅ **Zeeno** enabled **{action.name}**.", ephemeral=True)


@bot.tree.command(name="disable", description="Turn off one anti-nuke protection in Zeeno")
@app_commands.guild_only()
@app_commands.choices(action=ACTION_CHOICES)
async def disable_cmd(interaction: discord.Interaction, action: app_commands.Choice[str]):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    store.guild(interaction.guild.id)["enabled_actions"][action.value] = False
    store.save()
    await interaction.response.send_message(f"⏸️ **Zeeno** disabled **{action.name}**.", ephemeral=True)


@bot.tree.command(name="setlimit", description="Change how many actions are allowed")
@app_commands.guild_only()
@app_commands.choices(action=ACTION_CHOICES)
async def setlimit_cmd(interaction: discord.Interaction, action: app_commands.Choice[str], limit: int, window_seconds: int = 10):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    gdata = store.guild(interaction.guild.id)
    gdata["limits"][action.value] = max(1, limit)
    gdata["limits"]["window_seconds"] = max(2, window_seconds)
    store.save()
    await interaction.response.send_message(f"✅ Set **{action.name}** limit to **{max(1, limit)}** per **{max(2, window_seconds)}s**.", ephemeral=True)


@bot.tree.command(name="setpunishment", description="Choose the punishment for one protection")
@app_commands.guild_only()
@app_commands.choices(action=ACTION_CHOICES, punishment=PUNISHMENT_CHOICES)
async def setpunishment_cmd(interaction: discord.Interaction, action: app_commands.Choice[str], punishment: app_commands.Choice[str]):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    store.guild(interaction.guild.id)["punishments"][action.value] = punishment.value
    store.save()
    await interaction.response.send_message(f"✅ Punishment for **{action.name}** set to **{punishment.name}**.", ephemeral=True)


@bot.tree.command(name="settings", description="See this server's protection settings")
@app_commands.guild_only()
async def settings_cmd(interaction: discord.Interaction):
    gdata = store.guild(interaction.guild.id)
    lines = [
        f"{'🟢' if gdata['enabled_actions'].get(k, True) else '🔴'} `{k}` — Limit: **{gdata['limits'].get(k, 3)}** | Punish: `{gdata['punishments'].get(k, 'strip_roles')}`"
        for k in ALL_ACTION_KEYS[:14]
    ]
    emb = discord.Embed(title="⚙️ Zeeno Protection Settings", description="\n".join(lines), color=discord.Color.teal())
    emb.set_footer(text=f"Window: {gdata['limits'].get('window_seconds', 10)}s")
    await interaction.response.send_message(embed=emb, ephemeral=True)


@bot.tree.command(name="setup", description="Finish setting up Security in one click")
@app_commands.guild_only()
async def setup_cmd(interaction: discord.Interaction):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    guild = interaction.guild
    gdata = store.guild(guild.id)
    if not gdata["logs"]["security"]:
        gdata["logs"]["security"] = (await guild.create_text_channel("zeeno-security-logs")).id
    if not gdata["logs"]["mod"]:
        gdata["logs"]["mod"] = (await guild.create_text_channel("zeeno-mod-logs")).id
    if not gdata["mute_role"]:
        gdata["mute_role"] = (await guild.create_role(name="Muted")).id
    gdata["joinguard"]["enabled"] = True
    store.save()
    await interaction.followup.send("✅ **Zeeno** one-click setup complete (logs, mute role, JoinGuard).", ephemeral=True)


@bot.tree.command(name="scan", description="Check what is unprotected in this server")
@app_commands.guild_only()
async def scan_cmd(interaction: discord.Interaction):
    gdata = store.guild(interaction.guild.id)
    issues = []
    if not gdata["logs"]["security"]:
        issues.append("No security log channel (`/logs security`).")
    if not gdata["logs"]["mod"]:
        issues.append("No moderation log channel (`/logs mod`).")
    if not gdata["honeypot"]["channels"]:
        issues.append("No honeypot channel (`/honeypot setup`).")
    if not gdata["joinguard"]["enabled"]:
        issues.append("JoinGuard is OFF (`/joinguard`).")
    if not gdata["verification"]["enabled"]:
        issues.append("Verification is OFF (`/verification enable`).")
    emb = discord.Embed(
        title="🔍 Zeeno Security Scan",
        description="\n".join(f"• {i}" for i in issues) if issues else "✅ All core protections are active!",
        color=discord.Color.yellow() if issues else discord.Color.green(),
    )
    await interaction.response.send_message(embed=emb, ephemeral=True)


@bot.tree.command(name="server", description="This server at a glance, and what I protect")
@app_commands.guild_only()
async def server_cmd(interaction: discord.Interaction):
    g = interaction.guild
    gdata = store.guild(g.id)
    emb = discord.Embed(title=f"🛡️ {g.name} — Zeeno Status", color=discord.Color.blue())
    emb.add_field(name="Members", value=str(g.member_count), inline=True)
    emb.add_field(name="JoinGuard", value="ON" if gdata["joinguard"]["enabled"] else "OFF", inline=True)
    emb.add_field(name="Verification", value="ON" if gdata["verification"]["enabled"] else "OFF", inline=True)
    emb.add_field(name="Honeypots", value=str(len(gdata["honeypot"]["channels"])), inline=True)
    emb.add_field(name="Whitelisted Users", value=str(len(gdata["whitelist"]["user_categories"])), inline=True)
    await interaction.response.send_message(embed=emb, ephemeral=True)


@bot.tree.command(name="setpfp", description="Change the server icon (PFP)")
@app_commands.guild_only()
@app_commands.describe(image="Upload the new server icon (PNG, JPG, or GIF)")
async def setpfp_cmd(interaction: discord.Interaction, image: discord.Attachment):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    if not image.content_type or not image.content_type.startswith("image/"):
        return await interaction.response.send_message("❌ Please upload a valid image file.", ephemeral=True)

    await interaction.response.defer(ephemeral=True)
    try:
        img_bytes = await image.read()
        await interaction.guild.edit(icon=img_bytes, reason=f"Server PFP changed by {interaction.user}")
        await interaction.followup.send("✅ Server PFP (icon) updated!", ephemeral=True)
    except discord.Forbidden:
        await interaction.followup.send("❌ Zeeno needs the **Manage Server** permission.", ephemeral=True)
    except discord.HTTPException as e:
        await interaction.followup.send(f"❌ Failed to update server PFP: `{e}`", ephemeral=True)


@bot.tree.command(name="setbanner", description="Change the server banner (Requires Boost Level 2+)")
@app_commands.guild_only()
@app_commands.describe(image="Upload the new server banner (PNG, JPG, or GIF)")
async def setbanner_cmd(interaction: discord.Interaction, image: discord.Attachment):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    if not image.content_type or not image.content_type.startswith("image/"):
        return await interaction.response.send_message("❌ Please upload a valid image file.", ephemeral=True)

    await interaction.response.defer(ephemeral=True)
    try:
        img_bytes = await image.read()
        await interaction.guild.edit(banner=img_bytes, reason=f"Server banner changed by {interaction.user}")
        await interaction.followup.send("✅ Server banner updated!", ephemeral=True)
    except discord.Forbidden:
        await interaction.followup.send("❌ Zeeno needs the **Manage Server** permission.", ephemeral=True)
    except discord.HTTPException as e:
        await interaction.followup.send(
            f"❌ Failed to update server banner (make sure the server is Boost Level 2+): `{e}`",
            ephemeral=True,
        )


@bot.tree.command(name="invite", description="Add Security to another server")
async def invite_cmd(interaction: discord.Interaction):
    url = discord.utils.oauth_url(bot.user.id, permissions=discord.Permissions(administrator=True), scopes=("bot", "applications.commands"))
    await interaction.response.send_message(f"🔗 Invite **Zeeno**: {url}", ephemeral=True)


@bot.tree.command(name="premium", description="What Premium adds")
async def premium_cmd(interaction: discord.Interaction):
    emb = discord.Embed(
        title="✨ Zeeno — All Premium Features Unlocked",
        description="Image captchas, emergency lockdown/restore, auto-recovery, server backups, anti-alt, auto-mod, and custom branding are active for everyone.",
        color=discord.Color.gold(),
    )
    await interaction.response.send_message(embed=emb, ephemeral=True)


@bot.tree.command(name="joinguard", description="Pause invites automatically when joins surge")
@app_commands.guild_only()
async def joinguard_cmd(interaction: discord.Interaction, enabled: Optional[bool] = None, threshold: Optional[int] = None, window: Optional[int] = None, unpause: bool = False):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    jg = store.guild(interaction.guild.id)["joinguard"]
    if enabled is not None:
        jg["enabled"] = enabled
    if threshold is not None:
        jg["threshold"] = max(2, threshold)
    if window is not None:
        jg["window"] = max(3, window)
    if unpause:
        jg["paused"] = False
    store.save()
    await interaction.response.send_message(f"🛡️ JoinGuard: **{'ON' if jg['enabled'] else 'OFF'}** | **{jg['threshold']}** joins / **{jg['window']}s** | Paused: **{jg['paused']}**", ephemeral=True)


@bot.tree.command(name="ban", description="Ban a member")
@app_commands.guild_only()
async def ban_cmd(
    interaction: discord.Interaction,
    user: discord.User,
    time: Optional[str] = None,
    reason: str = "No reason provided",
    delete_days: app_commands.Range[int, 0, 7] = 0,
):
    if not has_command_perm(interaction, "ban"):
        return await interaction.response.send_message("❌ Missing `ban` permission.", ephemeral=True)
    await interaction.guild.ban(user, delete_message_days=delete_days, reason=reason)
    await interaction.response.send_message(f"🔨 Banned **{user}** (`{reason}`).")
    if time:
        unit_map = {"m": 60, "h": 3600, "d": 86400}
        unit = time[-1].lower()
        if unit in unit_map and time[:-1].isdigit():
            seconds = int(time[:-1]) * unit_map[unit]

            async def _temp_unban():
                await asyncio.sleep(seconds)
                try:
                    await interaction.guild.unban(discord.Object(id=user.id), reason="Temp ban expired")
                except discord.HTTPException:
                    pass

            asyncio.create_task(_temp_unban())


@bot.tree.command(name="kick", description="Kick a member")
@app_commands.guild_only()
async def kick_cmd(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided"):
    if not has_command_perm(interaction, "kick"):
        return await interaction.response.send_message("❌ Missing `kick` permission.", ephemeral=True)
    await member.kick(reason=reason)
    await interaction.response.send_message(f"👢 Kicked {member.mention} (`{reason}`).")


@bot.tree.command(name="mute", description="Time out a member")
@app_commands.guild_only()
async def mute_cmd(interaction: discord.Interaction, member: discord.Member, minutes: int = 10, reason: str = "Muted"):
    if not has_command_perm(interaction, "mute"):
        return await interaction.response.send_message("❌ Missing `mute` permission.", ephemeral=True)
    await member.timeout(discord.utils.utcnow() + datetime.timedelta(minutes=minutes), reason=reason)
    mute_role_id = store.guild(interaction.guild.id).get("mute_role")
    if mute_role_id and (r := interaction.guild.get_role(mute_role_id)):
        await member.add_roles(r, reason=reason)
    await interaction.response.send_message(f"🔇 Timed out {member.mention} for **{minutes}m**.")


@bot.tree.command(name="unmute", description="Remove a member's timeout")
@app_commands.guild_only()
async def unmute_cmd(interaction: discord.Interaction, member: discord.Member):
    if not has_command_perm(interaction, "unmute"):
        return await interaction.response.send_message("❌ Missing `unmute` permission.", ephemeral=True)
    await member.timeout(None, reason="Unmuted")
    mute_role_id = store.guild(interaction.guild.id).get("mute_role")
    if mute_role_id and (r := interaction.guild.get_role(mute_role_id)) and r in member.roles:
        await member.remove_roles(r, reason="Unmuted")
    await interaction.response.send_message(f"🔊 Unmuted {member.mention}.")


@bot.tree.command(name="softban", description="Ban and unban someone to delete their messages")
@app_commands.guild_only()
async def softban_cmd(interaction: discord.Interaction, member: discord.Member, reason: str = "Softban"):
    if not has_command_perm(interaction, "softban"):
        return await interaction.response.send_message("❌ Missing `softban` permission.", ephemeral=True)
    await interaction.guild.ban(member, delete_message_days=1, reason=reason)
    await interaction.guild.unban(member, reason="Softban complete")
    await interaction.response.send_message(f"🧹 Softbanned {member.mention}.")


@bot.tree.command(name="unban", description="Unban a user")
@app_commands.guild_only()
async def unban_cmd(interaction: discord.Interaction, user_id: str, reason: str = "Unbanned"):
    if not has_command_perm(interaction, "unban"):
        return await interaction.response.send_message("❌ Missing `unban` permission.", ephemeral=True)
    await interaction.guild.unban(discord.Object(id=int(user_id.strip())), reason=reason)
    await interaction.response.send_message(f"🔓 Unbanned `{user_id}`.")


@bot.tree.command(name="clear", description="Delete recent messages in this channel")
@app_commands.guild_only()
async def clear_cmd(interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100]):
    if not has_command_perm(interaction, "clear"):
        return await interaction.response.send_message("❌ Missing `clear` permission.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=amount)
    await interaction.followup.send(f"🧹 Deleted **{len(deleted)}** messages.", ephemeral=True)


@bot.tree.command(name="setmuterole", description="Create a mute role or pick one")
@app_commands.guild_only()
async def setmuterole_cmd(interaction: discord.Interaction, role: Optional[discord.Role] = None):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    target = role or await interaction.guild.create_role(name="Muted")
    store.guild(interaction.guild.id)["mute_role"] = target.id
    store.save()
    await interaction.response.send_message(f"✅ Mute role set to {target.mention}.", ephemeral=True)


@bot.tree.command(name="lock", description="Lock this or another channel")
@app_commands.guild_only()
async def lock_cmd(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
    if not has_command_perm(interaction, "lock"):
        return await interaction.response.send_message("❌ Missing `lock` permission.", ephemeral=True)
    target = channel or interaction.channel
    ow = target.overwrites_for(interaction.guild.default_role)
    ow.send_messages = False
    await target.set_permissions(interaction.guild.default_role, overwrite=ow)
    locked = store.guild(interaction.guild.id)["locked_channels"]
    if target.id not in locked:
        locked.append(target.id)
        store.save()
    await interaction.response.send_message(f"🔒 Locked {target.mention}.")


@bot.tree.command(name="unlock", description="Unlock this or another channel")
@app_commands.guild_only()
async def unlock_cmd(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
    if not has_command_perm(interaction, "unlock"):
        return await interaction.response.send_message("❌ Missing `unlock` permission.", ephemeral=True)
    target = channel or interaction.channel
    ow = target.overwrites_for(interaction.guild.default_role)
    ow.send_messages = None
    await target.set_permissions(interaction.guild.default_role, overwrite=ow)
    locked = store.guild(interaction.guild.id)["locked_channels"]
    if target.id in locked:
        locked.remove(target.id)
        store.save()
    await interaction.response.send_message(f"🔓 Unlocked {target.mention}.")


@bot.tree.command(name="lockall", description="Lock every text channel")
@app_commands.guild_only()
async def lockall_cmd(interaction: discord.Interaction):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    locked = store.guild(interaction.guild.id)["locked_channels"]
    count = 0
    for ch in interaction.guild.text_channels:
        ow = ch.overwrites_for(interaction.guild.default_role)
        if ow.send_messages is not False:
            ow.send_messages = False
            await ch.set_permissions(interaction.guild.default_role, overwrite=ow)
            if ch.id not in locked:
                locked.append(ch.id)
            count += 1
    store.save()
    await interaction.followup.send(f"🔒 Locked **{count}** channels.", ephemeral=True)


@bot.tree.command(name="unlockall", description="Unlock every channel I locked")
@app_commands.guild_only()
async def unlockall_cmd(interaction: discord.Interaction):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    locked = store.guild(interaction.guild.id)["locked_channels"]
    count = 0
    for cid in list(locked):
        ch = interaction.guild.get_channel(cid)
        if isinstance(ch, discord.TextChannel):
            ow = ch.overwrites_for(interaction.guild.default_role)
            ow.send_messages = None
            await ch.set_permissions(interaction.guild.default_role, overwrite=ow)
            count += 1
        locked.remove(cid)
    store.save()
    await interaction.followup.send(f"🔓 Unlocked **{count}** channels.", ephemeral=True)


@bot.tree.command(name="user", description="Who someone is, and what they can do here")
@app_commands.guild_only()
async def user_cmd(interaction: discord.Interaction, member: Optional[discord.Member] = None):
    m = member or interaction.user
    perms = [p for p, ok in m.guild_permissions if ok]
    emb = discord.Embed(title=f"👤 {m}", color=discord.Color.blurple())
    emb.add_field(name="ID", value=str(m.id), inline=True)
    emb.add_field(name="Whitelisted (All)", value=str(is_whitelisted(interaction.guild, m, "all")), inline=True)
    emb.add_field(name="Top Role", value=m.top_role.mention, inline=True)
    emb.add_field(name="Permissions", value=", ".join(perms[:12]) or "None", inline=False)
    await interaction.response.send_message(embed=emb, ephemeral=True)


# ------------------------------------------
# Honeypot Group
# ------------------------------------------
@honeypot_group.command(name="setup", description="Create #honeypot, or use a channel you pick")
async def hp_setup(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    target = channel or await interaction.guild.create_text_channel("honeypot")
    hp = store.guild(interaction.guild.id)["honeypot"]
    if target.id not in hp["channels"]:
        hp["channels"].append(target.id)
        store.save()
    await interaction.response.send_message(f"🍯 Honeypot active in {target.mention}.", ephemeral=True)


@honeypot_group.command(name="add", description="Add another honeypot channel")
async def hp_add(interaction: discord.Interaction, channel: discord.TextChannel):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    hp = store.guild(interaction.guild.id)["honeypot"]
    if channel.id not in hp["channels"]:
        hp["channels"].append(channel.id)
        store.save()
    await interaction.response.send_message(f"🍯 Added {channel.mention} to honeypot.", ephemeral=True)


@honeypot_group.command(name="remove", description="Stop using a channel as a honeypot")
async def hp_remove(interaction: discord.Interaction, channel: discord.TextChannel):
    hp = store.guild(interaction.guild.id)["honeypot"]
    if channel.id in hp["channels"]:
        hp["channels"].remove(channel.id)
        store.save()
    await interaction.response.send_message(f"✅ Removed {channel.mention} from honeypot.", ephemeral=True)


@honeypot_group.command(name="off", description="Stop watching every honeypot channel")
async def hp_off(interaction: discord.Interaction):
    store.guild(interaction.guild.id)["honeypot"]["channels"].clear()
    store.save()
    await interaction.response.send_message("✅ All honeypots disabled.", ephemeral=True)


@honeypot_group.command(name="action", description="Pick what happens to someone who posts there")
@app_commands.choices(punishment=PUNISHMENT_CHOICES)
async def hp_action(interaction: discord.Interaction, punishment: app_commands.Choice[str]):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    store.guild(interaction.guild.id)["punishments"]["honeypot"] = punishment.value
    store.save()
    await interaction.response.send_message(f"🍯 Honeypot action set to **{punishment.name}**.", ephemeral=True)


@honeypot_group.command(name="extras", description="Daily rename and daily message")
async def hp_extras(interaction: discord.Interaction, warmer: Optional[bool] = None, rename: Optional[str] = None):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    hp = store.guild(interaction.guild.id)["honeypot"]
    if warmer is not None:
        hp["warmer"] = warmer
    if rename is not None:
        hp["daily_rename"] = rename
    store.save()
    await interaction.response.send_message("✅ Updated honeypot extras.", ephemeral=True)


@honeypot_group.command(name="options", description="Staff roles, DM, invite, warning and log options")
async def hp_options(
    interaction: discord.Interaction,
    staff_role: Optional[discord.Role] = None,
    remove_staff_role: Optional[discord.Role] = None,
    dm: Optional[bool] = None,
    invite: Optional[bool] = None,
    warning: Optional[bool] = None,
    include_message: Optional[bool] = None,
    delete_15_minutes: Optional[bool] = None,
):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    hp = store.guild(interaction.guild.id)["honeypot"]
    if staff_role and staff_role.id not in hp["staff_roles"]:
        hp["staff_roles"].append(staff_role.id)
    if remove_staff_role and remove_staff_role.id in hp["staff_roles"]:
        hp["staff_roles"].remove(remove_staff_role.id)
    if dm is not None:
        hp["dm_user"] = dm
    if invite is not None:
        hp["create_invite"] = invite
    if warning is not None:
        hp["warn_channel"] = warning
    if include_message is not None:
        hp["include_message"] = include_message
    if delete_15_minutes is not None:
        hp["delete_15_minutes"] = delete_15_minutes
    store.save()
    await interaction.response.send_message("✅ Honeypot options updated.", ephemeral=True)


@honeypot_group.command(name="status", description="Show the honeypot settings")
async def hp_status(interaction: discord.Interaction):
    hp = store.guild(interaction.guild.id)["honeypot"]
    chs = ", ".join(f"<#{c}>" for c in hp["channels"]) or "None"
    await interaction.response.send_message(f"🍯 Channels: {chs} | DM: `{hp['dm_user']}` | Warn: `{hp['warn_channel']}`", ephemeral=True)


@honeypot_group.command(name="text", description="Your own DM and warning text (Premium)")
async def hp_text(interaction: discord.Interaction, dm_text: Optional[str] = None, warn_text: Optional[str] = None):
    hp = store.guild(interaction.guild.id)["honeypot"]
    if dm_text is not None:
        hp["custom_dm"] = dm_text
    if warn_text is not None:
        hp["custom_warn"] = warn_text
    store.save()
    await interaction.response.send_message("✅ Custom honeypot text saved.", ephemeral=True)


# ------------------------------------------
# Logs & Permission Groups
# ------------------------------------------
@logs_group.command(name="mod", description="Pick or create the moderation log channel")
async def logs_mod(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
    ch = channel or await interaction.guild.create_text_channel("mod-logs")
    store.guild(interaction.guild.id)["logs"]["mod"] = ch.id
    store.save()
    await interaction.response.send_message(f"✅ Mod logs: {ch.mention}", ephemeral=True)


@logs_group.command(name="security", description="Pick or create the security log channel")
async def logs_sec(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
    ch = channel or await interaction.guild.create_text_channel("security-logs")
    store.guild(interaction.guild.id)["logs"]["security"] = ch.id
    store.save()
    await interaction.response.send_message(f"✅ Security logs: {ch.mention}", ephemeral=True)


@logs_group.command(name="verification", description="Choose which verification events are logged")
async def logs_ver(interaction: discord.Interaction, events: str = "all"):
    store.guild(interaction.guild.id)["logs"]["verification"] = [e.strip().lower() for e in events.split(",") if e.strip()]
    store.save()
    await interaction.response.send_message(f"✅ Verification logs set to `{events}`.", ephemeral=True)


@permission_group.command(name="add", description="Let a member use one moderation command")
async def perm_add(interaction: discord.Interaction, member: discord.Member, command: str):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    perms = store.guild(interaction.guild.id)["cmd_perms"].setdefault(str(member.id), [])
    c = command.lower().strip()
    if c not in perms:
        perms.append(c)
        store.save()
    await interaction.response.send_message(f"✅ Granted `{c}` to {member.mention}.", ephemeral=True)


@permission_group.command(name="remove", description="Take one command back from a member")
async def perm_remove(interaction: discord.Interaction, member: discord.Member, command: str):
    perms = store.guild(interaction.guild.id)["cmd_perms"].get(str(member.id), [])
    c = command.lower().strip()
    if c in perms:
        perms.remove(c)
        store.save()
    await interaction.response.send_message(f"✅ Removed `{c}` from {member.mention}.", ephemeral=True)


@permission_group.command(name="reset", description="Remove every command permission from a member")
async def perm_reset(interaction: discord.Interaction, member: discord.Member):
    store.guild(interaction.guild.id)["cmd_perms"].pop(str(member.id), None)
    store.save()
    await interaction.response.send_message(f"✅ Reset permissions for {member.mention}.", ephemeral=True)


@permission_group.command(name="reset_id", description="Remove every command permission, by user ID")
async def perm_reset_id(interaction: discord.Interaction, user_id: str):
    store.guild(interaction.guild.id)["cmd_perms"].pop(user_id.strip(), None)
    store.save()
    await interaction.response.send_message(f"✅ Reset permissions for `{user_id}`.", ephemeral=True)


@permission_group.command(name="view_permission", description="See who has one command permission")
async def perm_view_perm(interaction: discord.Interaction, command: str):
    c = command.lower().strip()
    holders = [f"<@{uid}>" for uid, cmds in store.guild(interaction.guild.id)["cmd_perms"].items() if c in cmds or "*" in cmds]
    await interaction.response.send_message(f"Members with `{c}`: " + (", ".join(holders) or "None"), ephemeral=True)


@permission_group.command(name="view_user", description="See a member's command permissions")
async def perm_view_user(interaction: discord.Interaction, member: discord.Member):
    cmds = store.guild(interaction.guild.id)["cmd_perms"].get(str(member.id), [])
    await interaction.response.send_message(f"{member.mention}: " + (", ".join(f"`{c}`" for c in cmds) or "None"), ephemeral=True)


# ------------------------------------------
# Verification Commands & Subgroups
# ------------------------------------------
@ver_adaptive.command(name="strictness", description="How quickly Adaptive Verification asks for a check")
async def v_adapt(interaction: discord.Interaction, level: str):
    store.guild(interaction.guild.id)["verification"]["adaptive_strictness"] = level.lower()
    store.save()
    await interaction.response.send_message(f"✅ Adaptive strictness: `{level}`.", ephemeral=True)


@ver_allowlist.command(name="add", description="Let a user into the server on Allowlist verification")
async def v_al_add(interaction: discord.Interaction, user_id: str):
    al = store.guild(interaction.guild.id)["verification"]["allowlist"]
    uid = int(user_id.strip())
    if uid not in al:
        al.append(uid)
        store.save()
    await interaction.response.send_message(f"✅ Added `{uid}` to allowlist.", ephemeral=True)


@ver_allowlist.command(name="list", description="Show who is on the allowlist")
async def v_al_list(interaction: discord.Interaction):
    al = store.guild(interaction.guild.id)["verification"]["allowlist"]
    await interaction.response.send_message(", ".join(f"<@{u}>" for u in al) or "Allowlist is empty.", ephemeral=True)


@ver_allowlist.command(name="remove", description="Take a user off the allowlist")
async def v_al_rem(interaction: discord.Interaction, user_id: str):
    al = store.guild(interaction.guild.id)["verification"]["allowlist"]
    uid = int(user_id.strip())
    if uid in al:
        al.remove(uid)
        store.save()
    await interaction.response.send_message(f"✅ Removed `{uid}` from allowlist.", ephemeral=True)


@ver_captcha.command(name="color", description="Change the captcha color")
async def v_cap_col(interaction: discord.Interaction, hex_color: str):
    store.guild(interaction.guild.id)["verification"]["captcha"]["color"] = hex_color
    store.save()
    await interaction.response.send_message(f"✅ Captcha color: `{hex_color}`.", ephemeral=True)


@ver_captcha.command(name="length", description="Change how many characters the captcha has")
async def v_cap_len(interaction: discord.Interaction, length: int):
    store.guild(interaction.guild.id)["verification"]["captcha"]["length"] = max(4, min(10, length))
    store.save()
    await interaction.response.send_message(f"✅ Captcha length: `{length}`.", ephemeral=True)


@ver_captcha.command(name="lines", description="Change how many lines cross the captcha")
async def v_cap_lines(interaction: discord.Interaction, lines: int):
    store.guild(interaction.guild.id)["verification"]["captcha"]["lines"] = max(0, min(12, lines))
    store.save()
    await interaction.response.send_message(f"✅ Captcha lines: `{lines}`.", ephemeral=True)


@ver_captcha.command(name="numbers", description="Include numbers in the captcha or not")
async def v_cap_num(interaction: discord.Interaction, include_numbers: bool):
    store.guild(interaction.guild.id)["verification"]["captcha"]["numbers"] = include_numbers
    store.save()
    await interaction.response.send_message(f"✅ Captcha numbers: `{include_numbers}`.", ephemeral=True)


@ver_captcha.command(name="sensitive", description="Make the captcha case sensitive or not")
async def v_cap_sens(interaction: discord.Interaction, case_sensitive: bool):
    store.guild(interaction.guild.id)["verification"]["captcha"]["sensitive"] = case_sensitive
    store.save()
    await interaction.response.send_message(f"✅ Captcha case sensitive: `{case_sensitive}`.", ephemeral=True)


@ver_captcha.command(name="timeout", description="How long a captcha stays valid")
async def v_cap_to(interaction: discord.Interaction, seconds: int):
    store.guild(interaction.guild.id)["verification"]["captcha"]["timeout"] = max(15, seconds)
    store.save()
    await interaction.response.send_message(f"✅ Captcha timeout: `{seconds}s`.", ephemeral=True)


@ver_passcode.command(name="add", description="Add a passcode")
async def v_pc_add(interaction: discord.Interaction, code: str):
    codes = store.guild(interaction.guild.id)["verification"]["passcodes"]
    if code not in codes:
        codes.append(code)
        store.save()
    await interaction.response.send_message("✅ Passcode added.", ephemeral=True)


@ver_passcode.command(name="list", description="See the passcodes")
async def v_pc_list(interaction: discord.Interaction):
    codes = store.guild(interaction.guild.id)["verification"]["passcodes"]
    await interaction.response.send_message(", ".join(f"`{c}`" for c in codes) or "No passcodes.", ephemeral=True)


@ver_passcode.command(name="remove", description="Remove a passcode")
async def v_pc_rem(interaction: discord.Interaction, code: str):
    codes = store.guild(interaction.guild.id)["verification"]["passcodes"]
    if code in codes:
        codes.remove(code)
        store.save()
    await interaction.response.send_message("✅ Passcode removed.", ephemeral=True)


@ver_webcheck.command(name="alts", description="What to do when a device already verified another account")
async def v_wc_alts(interaction: discord.Interaction, action: str):
    store.guild(interaction.guild.id)["verification"]["webcheck"]["alts_action"] = action.lower()
    store.save()
    await interaction.response.send_message(f"✅ Webcheck alts action: `{action}`.", ephemeral=True)


@ver_webcheck.command(name="vpn", description="Block VPNs, proxies, Tor and hosting IPs in the web check")
async def v_wc_vpn(interaction: discord.Interaction, block: bool):
    store.guild(interaction.guild.id)["verification"]["webcheck"]["block_vpn"] = block
    store.save()
    await interaction.response.send_message(f"✅ Webcheck VPN block: `{block}`.", ephemeral=True)


@verification_group.command(name="enable", description="Turn verification on")
async def v_enable(interaction: discord.Interaction):
    store.guild(interaction.guild.id)["verification"]["enabled"] = True
    store.save()
    await interaction.response.send_message("✅ Verification enabled.", ephemeral=True)


@verification_group.command(name="disable", description="Turn verification off (keeps the role and channel)")
async def v_disable(interaction: discord.Interaction):
    store.guild(interaction.guild.id)["verification"]["enabled"] = False
    store.save()
    await interaction.response.send_message("✅ Verification disabled.", ephemeral=True)


@verification_group.command(name="reset", description="Turn verification off and delete its role and channel")
async def v_reset(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    ver = store.guild(interaction.guild.id)["verification"]
    ver["enabled"] = False
    if ver["channel_id"] and (ch := interaction.guild.get_channel(ver["channel_id"])):
        await ch.delete()
    if ver["unverified_role_id"] and (r := interaction.guild.get_role(ver["unverified_role_id"])):
        await r.delete()
    ver["channel_id"] = None
    ver["unverified_role_id"] = None
    store.save()
    await interaction.followup.send("✅ Verification reset.", ephemeral=True)


@verification_group.command(name="set_verified", description="Give members a role after they verify")
async def v_set_ver(interaction: discord.Interaction, role: discord.Role):
    store.guild(interaction.guild.id)["verification"]["verified_role_id"] = role.id
    store.save()
    await interaction.response.send_message(f"✅ Verified role: {role.mention}.", ephemeral=True)


@verification_group.command(name="setup_channel", description="Create the verification channel")
async def v_setup_ch(interaction: discord.Interaction):
    ch = await interaction.guild.create_text_channel("verify")
    store.guild(interaction.guild.id)["verification"]["channel_id"] = ch.id
    store.save()
    emb = discord.Embed(title="🛡️ Server Verification", description="Click **Verify** below, run `/verify`, or run `/captcha` to verify.", color=discord.Color.green())
    await ch.send(embed=emb, view=VerifyButtonView())
    await interaction.response.send_message(f"✅ Verification channel ready: {ch.mention}.", ephemeral=True)


@verification_group.command(name="setup_role", description="Create the unverified role")
async def v_setup_role(interaction: discord.Interaction):
    role = await interaction.guild.create_role(name="Unverified")
    store.guild(interaction.guild.id)["verification"]["unverified_role_id"] = role.id
    store.save()
    await interaction.response.send_message(f"✅ Unverified role created: {role.mention}.", ephemeral=True)


@verification_group.command(name="type", description="Choose how members verify")
@app_commands.choices(mode=[
    app_commands.Choice(name="Button", value="button"),
    app_commands.Choice(name="Captcha", value="captcha"),
    app_commands.Choice(name="Passcode", value="passcode"),
    app_commands.Choice(name="Allowlist", value="allowlist"),
    app_commands.Choice(name="Webcheck", value="webcheck"),
])
async def v_type(interaction: discord.Interaction, mode: app_commands.Choice[str]):
    store.guild(interaction.guild.id)["verification"]["type"] = mode.value
    store.save()
    await interaction.response.send_message(f"✅ Verification mode: **{mode.name}**.", ephemeral=True)


@verification_group.command(name="stats", description="Verification stats for this server")
async def v_stats(interaction: discord.Interaction):
    ver = store.guild(interaction.guild.id)["verification"]
    await interaction.response.send_message(f"📊 Mode: `{ver['type']}` | Verified: **{ver['stats']['verified_count']}** | Failed: **{ver['stats']['failed_count']}**", ephemeral=True)


@verification_group.command(name="update_role", description="Re-apply the unverified role's permissions to every channel")
async def v_upd_role(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    ver = store.guild(interaction.guild.id)["verification"]
    role = interaction.guild.get_role(ver.get("unverified_role_id") or 0)
    if not role:
        return await interaction.followup.send("❌ Unverified role not found.", ephemeral=True)
    for ch in interaction.guild.channels:
        try:
            await ch.set_permissions(role, send_messages=False, view_channel=(ch.id == ver.get("channel_id")))
        except discord.HTTPException:
            pass
    await interaction.followup.send(f"✅ Updated channel permissions for {role.mention}.", ephemeral=True)


@verification_group.command(name="verify", description="Verify a member by hand")
async def v_manual(interaction: discord.Interaction, member: discord.Member):
    ver = store.guild(interaction.guild.id)["verification"]
    if (ur := interaction.guild.get_role(ver.get("unverified_role_id") or 0)) and ur in member.roles:
        await member.remove_roles(ur)
    if vr := interaction.guild.get_role(ver.get("verified_role_id") or 0):
        await member.add_roles(vr)
    ver["stats"]["verified_count"] += 1
    store.save()
    await interaction.response.send_message(f"✅ Manually verified {member.mention}.", ephemeral=True)


@verification_group.command(name="verify_all", description="Verify everyone who isn't verified yet")
async def v_all(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    ver = store.guild(interaction.guild.id)["verification"]
    ur = interaction.guild.get_role(ver.get("unverified_role_id") or 0)
    vr = interaction.guild.get_role(ver.get("verified_role_id") or 0)
    count = 0
    for m in interaction.guild.members:
        if not m.bot and ur and ur in m.roles:
            await m.remove_roles(ur)
            if vr:
                await m.add_roles(vr)
            count += 1
    ver["stats"]["verified_count"] += count
    store.save()
    await interaction.followup.send(f"✅ Verified **{count}** members.", ephemeral=True)


@verification_group.command(name="verify_existing", description="Mark everyone already here as verified")
async def v_existing(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    ver = store.guild(interaction.guild.id)["verification"]
    vr = interaction.guild.get_role(ver.get("verified_role_id") or 0)
    count = 0
    if vr:
        for m in interaction.guild.members:
            if not m.bot and vr not in m.roles:
                await m.add_roles(vr)
                count += 1
    ver["stats"]["verified_count"] += count
    store.save()
    await interaction.followup.send(f"✅ Marked **{count}** existing members as verified.", ephemeral=True)


@bot.tree.command(name="verify", description="Verify yourself")
@app_commands.guild_only()
async def verify_self_cmd(interaction: discord.Interaction, answer: Optional[str] = None):
    await complete_member_verification(interaction, answer)


# ------------------------------------------
# Whitelist Group
# ------------------------------------------
@whitelist_group.command(name="add_user", description="Whitelist a member")
@app_commands.choices(category=USER_CATEGORY_CHOICES)
async def wl_add_user(interaction: discord.Interaction, user: discord.Member, category: app_commands.Choice[str]):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    cats = store.guild(interaction.guild.id)["whitelist"]["user_categories"].setdefault(str(user.id), [])
    if category.value not in cats:
        cats.append(category.value)
        store.save()
    await interaction.response.send_message(f"✅ Whitelisted {user.mention} under **{category.name}**.", ephemeral=True)


@whitelist_group.command(name="remove_user", description="Remove a member from the whitelist")
@app_commands.choices(category=USER_CATEGORY_CHOICES)
async def wl_rem_user(interaction: discord.Interaction, user: discord.Member, category: app_commands.Choice[str]):
    cats = store.guild(interaction.guild.id)["whitelist"]["user_categories"].get(str(user.id), [])
    if category.value in cats:
        cats.remove(category.value)
        store.save()
    await interaction.response.send_message(f"✅ Removed {user.mention} from **{category.name}**.", ephemeral=True)


@whitelist_group.command(name="view_users", description="See whitelisted members")
@app_commands.choices(category=USER_CATEGORY_CHOICES)
async def wl_view_users(interaction: discord.Interaction, category: app_commands.Choice[str]):
    umap = store.guild(interaction.guild.id)["whitelist"]["user_categories"]
    matched = [f"<@{uid}>" for uid, cats in umap.items() if category.value in cats or "all" in cats]
    await interaction.response.send_message(f"**{category.name}:** " + (", ".join(matched) or "None"), ephemeral=True)


@whitelist_group.command(name="add_role", description="Whitelist a role")
@app_commands.choices(category=ROLE_CATEGORY_CHOICES)
async def wl_add_role(interaction: discord.Interaction, role: discord.Role, category: app_commands.Choice[str]):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    cats = store.guild(interaction.guild.id)["whitelist"]["role_categories"].setdefault(str(role.id), [])
    if category.value not in cats:
        cats.append(category.value)
        store.save()
    await interaction.response.send_message(f"✅ Whitelisted {role.mention} under **{category.name}**.", ephemeral=True)


@whitelist_group.command(name="remove_role", description="Remove a role from the whitelist")
@app_commands.choices(category=ROLE_CATEGORY_CHOICES)
async def wl_rem_role(interaction: discord.Interaction, role: discord.Role, category: app_commands.Choice[str]):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    cats = store.guild(interaction.guild.id)["whitelist"]["role_categories"].get(str(role.id), [])
    if category.value in cats:
        cats.remove(category.value)
        store.save()
    await interaction.response.send_message(f"✅ Removed {role.mention} from **{category.name}**.", ephemeral=True)


@whitelist_group.command(name="view_roles", description="See whitelisted roles")
@app_commands.choices(category=ROLE_CATEGORY_CHOICES)
async def wl_view_roles(interaction: discord.Interaction, category: app_commands.Choice[str]):
    rmap = store.guild(interaction.guild.id)["whitelist"]["role_categories"]
    matched = [f"<@&{rid}>" for rid, cats in rmap.items() if category.value in cats or "all" in cats]
    await interaction.response.send_message(f"**{category.name}:** " + (", ".join(matched) or "None"), ephemeral=True)


@whitelist_group.command(name="add_channel", description="Whitelist a channel")
@app_commands.choices(category=CHANNEL_CATEGORY_CHOICES)
async def wl_add_ch(interaction: discord.Interaction, channel: discord.abc.GuildChannel, category: app_commands.Choice[str]):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    cats = store.guild(interaction.guild.id)["whitelist"]["channel_categories"].setdefault(str(channel.id), [])
    if category.value not in cats:
        cats.append(category.value)
        store.save()
    await interaction.response.send_message(f"✅ Whitelisted {channel.mention} under **{category.name}**.", ephemeral=True)


@whitelist_group.command(name="remove_channel", description="Remove a channel from the whitelist")
@app_commands.choices(category=CHANNEL_CATEGORY_CHOICES)
async def wl_rem_ch(interaction: discord.Interaction, channel: discord.abc.GuildChannel, category: app_commands.Choice[str]):
    if not is_admin_or_owner(interaction):
        return await interaction.response.send_message("❌ Admin only.", ephemeral=True)
    cats = store.guild(interaction.guild.id)["whitelist"]["channel_categories"].get(str(channel.id), [])
    if category.value in cats:
        cats.remove(category.value)
        store.save()
    await interaction.response.send_message(f"✅ Removed {channel.mention} from **{category.name}**.", ephemeral=True)


@whitelist_group.command(name="view_channels", description="See whitelisted channels")
@app_commands.choices(category=CHANNEL_CATEGORY_CHOICES)
async def wl_view_ch(interaction: discord.Interaction, category: app_commands.Choice[str]):
    cmap = store.guild(interaction.guild.id)["whitelist"]["channel_categories"]
    matched = [f"<#{cid}>" for cid, cats in cmap.items() if category.value in cats or "all" in cats]
    await interaction.response.send_message(f"**{category.name}:** " + (", ".join(matched) or "None"), ephemeral=True)


# ==========================================
# No-Prefix Commands for Bot Owner (1443810072265363518)
# ==========================================
def is_bot_owner():
    async def predicate(ctx: commands.Context) -> bool:
        return ctx.author.id == BOT_OWNER_ID
    return commands.check(predicate)


@bot.command(name="ping")
@is_bot_owner()
async def np_ping(ctx: commands.Context):
    await ctx.reply(f"⚡ Zeeno latency: **{round(bot.latency * 1000)}ms**")


@bot.command(name="sync")
@is_bot_owner()
async def np_sync(ctx: commands.Context):
    synced = await bot.tree.sync()
    await ctx.reply(f"✅ Synced **{len(synced)}** slash commands.")


@bot.command(name="ban")
@is_bot_owner()
async def np_ban(ctx: commands.Context, member: discord.User, *, reason: str = "Banned by Bot Owner"):
    await ctx.guild.ban(member, reason=reason)
    await ctx.reply(f"🔨 Banned **{member}** (`{reason}`).")


@bot.command(name="unban")
@is_bot_owner()
async def np_unban(ctx: commands.Context, user_id: int):
    await ctx.guild.unban(discord.Object(id=user_id), reason="Unbanned by Bot Owner")
    await ctx.reply(f"🔓 Unbanned `{user_id}`.")


@bot.command(name="kick")
@is_bot_owner()
async def np_kick(ctx: commands.Context, member: discord.Member, *, reason: str = "Kicked by Bot Owner"):
    await member.kick(reason=reason)
    await ctx.reply(f"👢 Kicked {member.mention} (`{reason}`).")


@bot.command(name="mute")
@is_bot_owner()
async def np_mute(ctx: commands.Context, member: discord.Member, minutes: int = 10, *, reason: str = "Muted by Bot Owner"):
    await member.timeout(discord.utils.utcnow() + datetime.timedelta(minutes=minutes), reason=reason)
    await ctx.reply(f"🔇 Timed out {member.mention} for **{minutes}m**.")


@bot.command(name="unmute")
@is_bot_owner()
async def np_unmute(ctx: commands.Context, member: discord.Member):
    await member.timeout(None, reason="Unmuted by Bot Owner")
    await ctx.reply(f"🔊 Unmuted {member.mention}.")


@bot.command(name="clear", aliases=["purge"])
@is_bot_owner()
async def np_clear(ctx: commands.Context, amount: int = 10):
    deleted = await ctx.channel.purge(limit=min(amount, 100) + 1)
    await ctx.send(f"🧹 Cleared **{len(deleted) - 1}** messages.", delete_after=4)


@bot.command(name="lock")
@is_bot_owner()
async def np_lock(ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
    target = channel or ctx.channel
    ow = target.overwrites_for(ctx.guild.default_role)
    ow.send_messages = False
    await target.set_permissions(ctx.guild.default_role, overwrite=ow)
    await ctx.reply(f"🔒 Locked {target.mention}.")


@bot.command(name="unlock")
@is_bot_owner()
async def np_unlock(ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
    target = channel or ctx.channel
    ow = target.overwrites_for(ctx.guild.default_role)
    ow.send_messages = None
    await target.set_permissions(ctx.guild.default_role, overwrite=ow)
    await ctx.reply(f"🔓 Unlocked {target.mention}.")


@bot.command(name="wl")
@is_bot_owner()
async def np_whitelist(ctx: commands.Context, member: discord.Member, category: str = "all"):
    cats = store.guild(ctx.guild.id)["whitelist"]["user_categories"].setdefault(str(member.id), [])
    if category not in cats:
        cats.append(category)
        store.save()
    await ctx.reply(f"✅ Whitelisted {member.mention} under `{category}`.")


@bot.command(name="unwl")
@is_bot_owner()
async def np_unwhitelist(ctx: commands.Context, member: discord.Member, category: str = "all"):
    cats = store.guild(ctx.guild.id)["whitelist"]["user_categories"].get(str(member.id), [])
    if category in cats:
        cats.remove(category)
        store.save()
    await ctx.reply(f"✅ Removed {member.mention} from `{category}` whitelist.")


bot.tree.add_command(honeypot_group)
bot.tree.add_command(logs_group)
bot.tree.add_command(permission_group)
bot.tree.add_command(verification_group)
bot.tree.add_command(whitelist_group)


async def main():
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("Set the DISCORD_TOKEN environment variable before running Zeeno.")
    async with bot:
        bot.add_view(VerifyButtonView())
        await bot.start(token)


if __name__ == "__main__":
    asyncio.run(main())
