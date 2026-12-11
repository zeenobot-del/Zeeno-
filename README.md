# Zeeno — Discord Anti-Nuke, Moderation & Verification Bot

## Files
- `zeeno.py` — Main bot (anti-nuke, moderation, honeypot, verification, whitelist, permissions, no-prefix owner commands)
- `premium_features.py` — Image captchas, emergency lockdown/restore/leave, auto-recovery, server backups, anti-alt, auto-mod, custom branding
- `requirements.txt` — Python dependencies
- `Procfile` — Railway worker start command
- `.gitignore` — Git ignore rules

## Quick Deploy on Railway
1. Upload all files to a private GitHub repository.
2. In Railway, click **New Project -> Deploy from GitHub repo** and select the repo.
3. Under **Variables**, add:
   - `DISCORD_TOKEN` = your Discord bot token
   - `DATA_FILE` = `/data/zeeno_data.json`
4. Attach a **Volume** with Mount Path `/data` so settings, whitelists, and backups persist across restarts.
5. In the Discord Developer Portal -> **Bot**, enable **Server Members Intent** and **Message Content Intent**.
