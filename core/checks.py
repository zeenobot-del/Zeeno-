import discord
from discord.ext import commands
from datetime import datetime, timezone

BOT_OWNER_ID = 1443810072265363518


def is_bot_owner(user_id: int) -> bool:
    return user_id == BOT_OWNER_ID


async def is_tier1_or_above(bot, guild: discord.Guild, user_id: int) -> bool:
    """Checks Bot Owner, Tier 0 (Server Owner), or Tier 1 (Extra Owner)."""
    if is_bot_owner(user_id) or user_id == guild.owner_id:
        return True
    extra_owners = await bot.get_extra_owners(guild.id)
    return user_id in extra_owners


async def is_whitelisted_for_module(
    bot, guild: discord.Guild, member_or_user: discord.abc.User, module: str
) -> bool:
    """Evaluates strict authority hierarchy + user/role module whitelists with expiry checks."""
    uid = member_or_user.id
    if is_bot_owner(uid) or uid == guild.owner_id or uid == bot.user.id:
        return True

    extra_owners = await bot.get_extra_owners(guild.id)
    if uid in extra_owners:
        return True

    entries = await bot.get_whitelist(guild.id)
    now = datetime.now(timezone.utc)
    member = guild.get_member(uid)
    member_role_ids = {r.id for r in member.roles} if member else set()

    for entry in entries:
        exp = entry.get("expires_at")
        if exp and datetime.fromisoformat(exp) <= now:
            continue

        mods = entry["allowed_modules"]
        if "*" not in mods and module not in mods:
            continue

        if entry["target_type"] == "user" and entry["target_id"] == uid:
            return True
        if entry["target_type"] == "role" and entry["target_id"] in member_role_ids:
            return True

    return False


def check_bot_owner():
    async def predicate(ctx: commands.Context):
        if not is_bot_owner(ctx.author.id):
            raise commands.CheckFailure("This command is strictly restricted to the global Bot Owner.")
        return True
    return commands.check(predicate)


def check_tier1():
    async def predicate(ctx: commands.Context):
        if not ctx.guild:
            return False
        if not await is_tier1_or_above(ctx.bot, ctx.guild, ctx.author.id):
            raise commands.CheckFailure("Requires **Server Owner** or **Extra Owner** authority.")
        return True
    return commands.check(predicate)


def check_admin_or_tier1():
    async def predicate(ctx: commands.Context):
        if not ctx.guild:
            return False
        if await is_tier1_or_above(ctx.bot, ctx.guild, ctx.author.id):
            return True
        if ctx.author.guild_permissions.administrator or ctx.author.guild_permissions.manage_guild:
            return True
        raise commands.CheckFailure("Requires **Administrator**, **Manage Server**, or **Extra Owner** authority.")
    return commands.check(predicate)


def can_act_on_target(guild: discord.Guild, actor: discord.Member, target: discord.Member) -> tuple[bool, str]:
    """Verifies role hierarchy for both the command invoker and the bot."""
    if target.id == guild.owner_id:
        return False, "Cannot perform moderation actions on the Server Owner."
    if target.id == BOT_OWNER_ID:
        return False, "Cannot perform moderation actions on the global Bot Owner."
    if target.id == guild.me.id:
        return False, "I cannot moderate myself."
    if actor.id != guild.owner_id and actor.id != BOT_OWNER_ID:
        if actor.top_role <= target.top_role:
            return False, "Your highest role must be strictly above the target member's highest role."
    if guild.me.top_role <= target.top_role:
        return False, "My highest role is below or equal to the target member's highest role."
    return True, ""
