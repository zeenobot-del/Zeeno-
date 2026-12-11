# Zeeno — Discord Anti-Nuke, Moderation & Verification Bot

## Files
- `zeeno.py` — Main bot (anti-nuke, moderation, honeypot, verification, full user/role/channel whitelists, permissions, `/setpfp`, `/setbanner`, `@Zeeno` tag prefix reply, interactive embed `/help` & `!help`, and no-prefix owner commands)
- `premium_features.py` — Image captchas, emergency lockdown/restore/leave, auto-recovery, server backups, anti-alt, auto-mod, custom branding
- `requirements.txt` — Python dependencies
- `Procfile` — Railway worker start command
- `.gitignore` — Git ignore rules

## Quick Deploy on Railway
1. Unzip this archive and upload all extracted files to a private GitHub repository.
2. In Railway, click **New Project -> Deploy from GitHub repo** and select the repo.
3. Under **Variables**, add:
   - `DISCORD_TOKEN` = your Discord bot token
   - `DATA_FILE` = `/data/zeeno_data.json`
4. Attach a **Volume** with Mount Path `/data` so settings, whitelists, and backups persist across restarts.
5. In the Discord Developer Portal -> **Bot**, enable **Server Members Intent** and **Message Content Intent**.
6. Once online, type `sync` in your server (no prefix from the Bot Owner account) to sync all slash commands.
