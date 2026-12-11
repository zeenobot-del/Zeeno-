import time
import discord
from discord import app_commands
from discord.ext import commands
from typing import Optional

from core.checks import (
    BOT_OWNER_ID,
    is_bot_owner,
    check_bot_owner,
    check_tier1,
    check_admin_or_tier1,
)
from core.utils import download_image_bytes


class AdminCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="prefix", description="View or change the server command prefix.")
    @commands.guild_only()
    async def prefix_group(self, ctx: commands.Context):
        cfg = await self.bot.get_guild_cfg(ctx.guild.id)
        await ctx.send(
            embed=discord.Embed(
                title="Server Command Prefix",
                description=f"Current prefix for **{ctx.guild.name}** is `{cfg['prefix']}`",
                color=discord.Color.blurple(),
            )
        )

    @prefix_group.command(name="show", description="Display the current server prefix.")
    @commands.guild_only()
    async def prefix_show(self, ctx: commands.Context):
        cfg = await self.bot.get_guild_cfg(ctx.guild.id)
        await ctx.send(f"Current server prefix: `{cfg['prefix']}`")

    @prefix_group.command(name="set", description="Set a new command prefix for this server.")
    @commands.guild_only()
    @check_admin_or_tier1()
    @app_commands.describe(new_prefix="New prefix (1 to 5 characters)")
    async def prefix_set(self, ctx: commands.Context, new_prefix: str):
        new_prefix = new_prefix.strip()
        if not (1 <= len(new_prefix) <= 5):
            return await ctx.send("Prefix must be between 1 and 5 characters.", ephemeral=True)
        await self.bot.db.update_guild_config(ctx.guild.id, prefix=new_prefix)
        await self.bot.refresh_guild_cfg(ctx.guild.id)
        await ctx.send(
            embed=discord.Embed(
                title="Prefix Updated",
                description=f"Server prefix updated to `{new_prefix}` by {ctx.author.mention}.",
                color=discord.Color.green(),
            )
        )

    @commands.group(name="noprefix", aliases=["np"], invoke_without_command=True)
    @check_bot_owner()
    async def noprefix_group(self, ctx: commands.Context):
        await ctx.send(
            "Usage: `noprefix add <@user|id>`, `noprefix remove <@user|id>`, `noprefix list`"
        )

    @noprefix_group.command(name="add")
    @check_bot_owner()
    async def noprefix_add(self, ctx: commands.Context, user: discord.User):
        await self.bot.db.add_noprefix_user(user.id, ctx.author.id)
        self.bot.noprefix_cache.add(user.id)

        if ctx.guild:
            await self.bot.logger.send_log(
                ctx.guild,
                "security",
                discord.Embed(
                    title="No-Prefix Access Granted",
                    description=f"**User:** {user} (`{user.id}`)\n**Granted By:** {ctx.author.mention}",
                    color=discord.Color.gold(),
                ),
            )
        await ctx.send(f"Granted global **No-Prefix** access to **{user}** (`{user.id}`).")

    @noprefix_group.command(name="remove", aliases=["del", "rm"])
    @check_bot_owner()
    async def noprefix_remove(self, ctx: commands.Context, user: discord.User):
        if user.id == BOT_OWNER_ID:
            return await ctx.send("The global Bot Owner cannot be removed from No-Prefix.")
        await self.bot.db.remove_noprefix_user(user.id)
        self.bot.noprefix_cache.discard(user.id)

        if ctx.guild:
            await self.bot.logger.send_log(
                ctx.guild,
                "security",
                discord.Embed(
                    title="No-Prefix Access Revoked",
                    description=f"**User:** {user} (`{user.id}`)\n**Revoked By:** {ctx.author.mention}",
                    color=discord.Color.orange(),
                ),
            )
        await ctx.send(f"Revoked **No-Prefix** access from **{user}** (`{user.id}`).")

    @noprefix_group.command(name="list")
    @check_bot_owner()
    async def noprefix_list(self, ctx: commands.Context):
        lines = []
        for uid in sorted(self.bot.noprefix_cache):
            tag = " *(Global Bot Owner)*" if uid == BOT_OWNER_ID else ""
            u = self.bot.get_user(uid)
            label = f"{u} (`{uid}`)" if u else f"`{uid}`"
            lines.append(f"• {label}{tag}")
        embed = discord.Embed(
            title="Global No-Prefix Users",
            description="\n".join(lines) or "None",
            color=discord.Color.blurple(),
        )
        await ctx.send(embed=embed)

    @commands.hybrid_group(name="extraowner", aliases=["eo"], description="Manage Tier 1 Extra Owners.")
    @commands.guild_only()
    async def extraowner_group(self, ctx: commands.Context):
        await self.extraowner_list(ctx)

    @extraowner_group.command(name="add", description="Add a Tier 1 Extra Owner (Server Owner only).")
    @commands.guild_only()
    async def extraowner_add(self, ctx: commands.Context, member: discord.Member):
        if ctx.author.id != ctx.guild.owner_id and not is_bot_owner(ctx.author.id):
            return await ctx.send("Only the **Server Owner** can add Extra Owners.", ephemeral=True)
        if member.bot:
            return await ctx.send("Bots cannot be designated as Extra Owners.", ephemeral=True)

        await self.bot.db.add_extra_owner(ctx.guild.id, member.id, ctx.author.id)
        await self.bot.refresh_extra_owners(ctx.guild.id)
        await ctx.send(f"**{member.mention}** is now a **Tier 1 Extra Owner**.")

    @extraowner_group.command(name="remove", description="Remove a Tier 1 Extra Owner (Server Owner only).")
    @commands.guild_only()
    async def extraowner_remove(self, ctx: commands.Context, member: discord.Member):
        if ctx.author.id != ctx.guild.owner_id and not is_bot_owner(ctx.author.id):
            return await ctx.send("Only the **Server Owner** can remove Extra Owners.", ephemeral=True)

        await self.bot.db.remove_extra_owner(ctx.guild.id, member.id)
        await self.bot.refresh_extra_owners(ctx.guild.id)
        await ctx.send(f"Removed **{member.mention}** from Tier 1 Extra Owners.")

    @extraowner_group.command(name="list", description="List Tier 1 Extra Owners.")
    @commands.guild_only()
    async def extraowner_list(self, ctx: commands.Context):
        eos = await self.bot.get_extra_owners(ctx.guild.id)
        desc = "\n".join(f"• <@{uid}> (`{uid}`)" for uid in eos) or "No Extra Owners configured."
        await ctx.send(
            embed=discord.Embed(title=f"Extra Owners — {ctx.guild.name}", description=desc, color=discord.Color.gold())
        )

    @commands.hybrid_command(name="setpfp", aliases=["servericon", "seticon"], description="Change the server icon.")
    @commands.guild_only()
    @check_tier1()
    @app_commands.describe(url="Direct image URL", user="Copy avatar from a user/bot", attachment="Upload an image")
    async def setpfp(
        self,
        ctx: commands.Context,
        url: Optional[str] = None,
        user: Optional[discord.User] = None,
        attachment: Optional[discord.Attachment] = None,
    ):
        await ctx.defer()
        image_bytes: Optional[bytes] = None
        source_desc = ""

        try:
            if attachment:
                image_bytes = await attachment.read()
                source_desc = f"Attachment (`{attachment.filename}`)"
            elif ctx.message and ctx.message.attachments:
                att = ctx.message.attachments[0]
                image_bytes = await att.read()
                source_desc = f"Attachment (`{att.filename}`)"
            elif user:
                image_bytes = await user.display_avatar.with_size(1024).read()
                source_desc = f"User Avatar ({user})"
            elif url:
                if url.startswith("<@") and url.endswith(">"):
                    uid = int(url.strip("<@!>"))
                    target_u = self.bot.get_user(uid) or await self.bot.fetch_user(uid)
                    image_bytes = await target_u.display_avatar.with_size(1024).read()
                    source_desc = f"User Avatar ({target_u})"
                else:
                    image_bytes = await download_image_bytes(url)
                    source_desc = "Image URL"
            else:
                return await ctx.send("Provide an attached image, direct image URL, or target `@user`.")

            self.bot.authorized_guild_updates[ctx.guild.id] = time.monotonic() + 15.0
            await ctx.guild.edit(icon=image_bytes, reason=f"Server PFP updated by {ctx.author}")

            embed = discord.Embed(
                title="Server Icon Updated",
                description=f"Successfully updated **{ctx.guild.name}**'s icon.\n**Source:** {source_desc}\n**By:** {ctx.author.mention}",
                color=discord.Color.green(),
            )
            if ctx.guild.icon:
                embed.set_thumbnail(url=ctx.guild.icon.url)
            await ctx.send(embed=embed)

            await self.bot.logger.send_log(ctx.guild, "security", embed)
        except Exception as e:
            await ctx.send(f"Failed to update server icon: `{e}`")

    @commands.hybrid_command(name="setbanner", aliases=["serverbanner"], description="Change the server banner.")
    @commands.guild_only()
    @check_tier1()
    @app_commands.describe(url="Direct image URL", attachment="Upload a banner image")
    async def setbanner(
        self,
        ctx: commands.Context,
        url: Optional[str] = None,
        attachment: Optional[discord.Attachment] = None,
    ):
        await ctx.defer()
        if "BANNER" not in ctx.guild.features:
            return await ctx.send(
                "This server does not have the **BANNER** feature unlocked (requires Server Boost Level 2+)."
            )

        try:
            if attachment:
                image_bytes = await attachment.read()
                source_desc = f"Attachment (`{attachment.filename}`)"
            elif ctx.message and ctx.message.attachments:
                att = ctx.message.attachments[0]
                image_bytes = await att.read()
                source_desc = f"Attachment (`{att.filename}`)"
            elif url:
                image_bytes = await download_image_bytes(url)
                source_desc = "Image URL"
            else:
                return await ctx.send("Provide an attached image or a direct image URL.")

            self.bot.authorized_guild_updates[ctx.guild.id] = time.monotonic() + 15.0
            await ctx.guild.edit(banner=image_bytes, reason=f"Server Banner updated by {ctx.author}")

            embed = discord.Embed(
                title="Server Banner Updated",
                description=f"Successfully updated **{ctx.guild.name}**'s banner.\n**Source:** {source_desc}\n**By:** {ctx.author.mention}",
                color=discord.Color.green(),
            )
            if ctx.guild.banner:
                embed.set_image(url=ctx.guild.banner.url)
            await ctx.send(embed=embed)

            await self.bot.logger.send_log(ctx.guild, "security", embed)
        except Exception as e:
            await ctx.send(f"Failed to update server banner: `{e}`")


async def setup(bot):
    await bot.add_cog(AdminCog(bot))
