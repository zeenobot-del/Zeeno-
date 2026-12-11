import random
import discord
from discord import app_commands
from discord.ext import commands
from datetime import datetime, timezone
from typing import Optional

from core.checks import check_tier1


class CaptchaModal(discord.ui.Modal):
    def __init__(self, bot, a: int, b: int):
        super().__init__(title="Human Verification Challenge")
        self.bot = bot
        self.expected = str(a + b)
        self.answer = discord.ui.TextInput(
            label=f"What is {a} + {b}?",
            placeholder="Enter the numeric sum...",
            min_length=1,
            max_length=4,
            required=True,
        )
        self.add_item(self.answer)

    async def on_submit(self, interaction: discord.Interaction):
        if self.answer.value.strip() != self.expected:
            return await interaction.response.send_message(
                "❌ Incorrect answer. Click **Verify** again to retry.", ephemeral=True
            )
        cog = self.bot.get_cog("VerificationCog")
        await cog.complete_verification(interaction)


class PersistentVerifyView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(
        label="Verify",
        style=discord.ButtonStyle.success,
        emoji="✅",
        custom_id="sentinel:verify_button",
    )
    async def verify_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        cfg = await self.bot.db.get_verification_config(interaction.guild.id)
        if not cfg["enabled"] or not cfg["verified_role_id"]:
            return await interaction.response.send_message(
                "Verification is not currently configured on this server.", ephemeral=True
            )

        min_age = cfg.get("min_account_age_days", 0)
        if min_age > 0:
            age_days = (datetime.now(timezone.utc) - interaction.user.created_at).days
            if age_days < min_age:
                await self.bot.logger.send_log(
                    interaction.guild,
                    "security",
                    discord.Embed(
                        title="⚠️ Verification Blocked (Account Age Gate)",
                        description=(
                            f"**User:** {interaction.user.mention} (`{interaction.user.id}`)\n"
                            f"**Account Age:** `{age_days}` days (Minimum required: `{min_age}` days)"
                        ),
                        color=discord.Color.orange(),
                    ),
                )
                return await interaction.response.send_message(
                    f"Your Discord account must be at least **{min_age} days old** to verify here (yours is `{age_days}` days).",
                    ephemeral=True,
                )

        if cfg["mode"] == "captcha":
            a, b = random.randint(2, 19), random.randint(2, 19)
            return await interaction.response.send_modal(CaptchaModal(self.bot, a, b))

        cog = self.bot.get_cog("VerificationCog")
        await cog.complete_verification(interaction)


class VerificationCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.bot.add_view(PersistentVerifyView(bot))

    async def complete_verification(self, interaction: discord.Interaction):
        guild = interaction.guild
        member = interaction.user
        cfg = await self.bot.db.get_verification_config(guild.id)

        v_role = guild.get_role(cfg["verified_role_id"])
        u_role = guild.get_role(cfg["unverified_role_id"]) if cfg.get("unverified_role_id") else None

        if not v_role:
            return await interaction.response.send_message("Verified role no longer exists. Contact an admin.", ephemeral=True)

        if v_role in member.roles:
            return await interaction.response.send_message("You are already verified!", ephemeral=True)

        try:
            await member.add_roles(v_role, reason="Member Verification Completed")
            if u_role and u_role in member.roles:
                await member.remove_roles(u_role, reason="Member Verification Completed")
        except discord.HTTPException as e:
            return await interaction.response.send_message(f"Role assignment failed: `{e}`", ephemeral=True)

        await interaction.response.send_message(
            f"✅ Verification successful! Welcome to **{guild.name}**.", ephemeral=True
        )
        await self.bot.logger.send_log(
            guild,
            "member",
            discord.Embed(
                title="Member Verified",
                description=f"**Member:** {member.mention} (`{member.id}`)\n**Mode:** `{cfg['mode']}`",
                color=discord.Color.green(),
                timestamp=datetime.now(timezone.utc),
            ),
        )

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.bot:
            return
        cfg = await self.bot.db.get_verification_config(member.guild.id)
        if cfg["enabled"] and cfg.get("unverified_role_id"):
            u_role = member.guild.get_role(cfg["unverified_role_id"])
            if u_role:
                try:
                    await member.add_roles(u_role, reason="Auto-assign Unverified Role on Join")
                except discord.HTTPException:
                    pass

    @commands.hybrid_group(name="verify", description="Configure and deploy server verification.")
    @commands.guild_only()
    @check_tier1()
    async def verify_group(self, ctx: commands.Context):
        await self.verify_status(ctx)

    @verify_group.command(name="setup", description="Configure verification channel, roles, mode, and minimum account age.")
    @commands.guild_only()
    @check_tier1()
    @app_commands.describe(
        channel="Channel where the verification panel will be posted",
        verified_role="Role granted upon verification",
        mode="button or captcha",
        unverified_role="Optional role assigned on join and removed on verification",
        min_account_age_days="Minimum Discord account age in days (0 to disable)",
        title="Embed title",
        description="Embed description",
    )
    async def verify_setup(
        self,
        ctx: commands.Context,
        channel: discord.TextChannel,
        verified_role: discord.Role,
        mode: str = "button",
        unverified_role: Optional[discord.Role] = None,
        min_account_age_days: int = 0,
        title: str = "Server Verification",
        description: str = "Click the **Verify** button below to prove you are human and unlock the server.",
    ):
        mode = mode.lower()
        if mode not in ("button", "captcha"):
            return await ctx.send("Mode must be either `button` or `captcha`.", ephemeral=True)

        await self.bot.db.update_verification_config(
            ctx.guild.id,
            enabled=True,
            channel_id=channel.id,
            verified_role_id=verified_role.id,
            unverified_role_id=unverified_role.id if unverified_role else None,
            mode=mode,
            min_account_age_days=max(0, min_account_age_days),
            embed_title=title,
            embed_description=description,
        )
        await ctx.send(
            f"✅ Verification configured for {channel.mention} (Mode: `{mode}`, Verified Role: {verified_role.mention}). Run `/verify panel` to deploy."
        )

    @verify_group.command(name="panel", description="Deploy the interactive verification embed to the configured channel.")
    @commands.guild_only()
    @check_tier1()
    async def verify_panel(self, ctx: commands.Context):
        cfg = await self.bot.db.get_verification_config(ctx.guild.id)
        if not cfg["enabled"] or not cfg.get("channel_id"):
            return await ctx.send("Run `/verify setup` first.", ephemeral=True)

        ch = ctx.guild.get_channel(cfg["channel_id"])
        if not isinstance(ch, discord.TextChannel):
            return await ctx.send("Configured verification channel not found.", ephemeral=True)

        embed = discord.Embed(
            title=cfg["embed_title"],
            description=cfg["embed_description"],
            color=discord.Color(cfg["embed_color"]),
        )
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)

        await ch.send(embed=embed, view=PersistentVerifyView(self.bot))
        await ctx.send(f"✅ Deployed verification panel in {ch.mention}.")

    @verify_group.command(name="status", description="Check current verification configuration.")
    @commands.guild_only()
    @check_tier1()
    async def verify_status(self, ctx: commands.Context):
        cfg = await self.bot.db.get_verification_config(ctx.guild.id)
        ch_display = f"<#{cfg['channel_id']}>" if cfg.get("channel_id") else "Not Set"
        v_display = f"<@&{cfg['verified_role_id']}>" if cfg.get("verified_role_id") else "Not Set"
        u_display = f"<@&{cfg['unverified_role_id']}>" if cfg.get("unverified_role_id") else "None"
        desc = (
            f"**Enabled:** `{cfg['enabled']}`\n"
            f"**Channel:** {ch_display}\\n"
            f"**Verified Role:** {v_display}\\n"
            f"**Verified Role:** {v_display}\\n"
            f"**Mode:** `{cfg['mode']}` | **Min Account Age:** `{cfg['min_account_age_days']}d`"
        )
        await ctx.send(embed=discord.Embed(title="Verification Status", description=desc, color=discord.Color.blurple()))


async def setup(bot):
    await bot.add_cog(VerificationCog(bot))
