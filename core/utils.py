import re
import aiohttp
import discord
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple, List

DURATION_REGEX = re.compile(r"(\d+)\s*([smhdw])", re.IGNORECASE)
UNIT_SECONDS = {
    "s": 1,
    "m": 60,
    "h": 3600,
    "d": 86400,
    "w": 604800,
}

DANGEROUS_PERMS = {
    "administrator",
    "ban_members",
    "kick_members",
    "manage_guild",
    "manage_roles",
    "manage_channels",
    "manage_webhooks",
    "mention_everyone",
}


def parse_duration(text: str) -> Optional[timedelta]:
    """Parses strings like '10m', '2h30m', '7d' into a timedelta."""
    if not text:
        return None
    matches = DURATION_REGEX.findall(text)
    if not matches:
        return None
    total_seconds = sum(int(val) * UNIT_SECONDS[unit.lower()] for val, unit in matches)
    return timedelta(seconds=total_seconds) if total_seconds > 0 else None


def format_dt(dt: Optional[datetime] = None) -> str:
    dt = dt or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return f"<t:{int(dt.timestamp())}:F> (<t:{int(dt.timestamp())}:R>)"


def get_permission_diff(before: discord.Permissions, after: discord.Permissions) -> Tuple[List[str], List[str]]:
    """Returns (added_perms, removed_perms) formatted cleanly."""
    added, removed = [], []
    for perm, after_val in after:
        before_val = getattr(before, perm)
        if not before_val and after_val:
            added.append(perm.replace("_", " ").title())
        elif before_val and not after_val:
            removed.append(perm.replace("_", " ").title())
    return added, removed


def has_dangerous_escalation(before: discord.Permissions, after: discord.Permissions) -> List[str]:
    """Checks if any dangerous permissions were newly granted."""
    escalated = []
    for perm in DANGEROUS_PERMS:
        if not getattr(before, perm, False) and getattr(after, perm, False):
            escalated.append(perm.replace("_", " ").title())
    return escalated


async def download_image_bytes(url: str, max_bytes: int = 10 * 1024 * 1024) -> bytes:
    """Safely downloads image bytes with size and content-type validation."""
    async with aiohttp.ClientSession() as session:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            if resp.status != 200:
                raise ValueError(f"Failed to fetch image (HTTP {resp.status}).")
            ctype = resp.headers.get("Content-Type", "")
            if not ctype.startswith("image/"):
                raise ValueError("URL does not point to a valid image file.")
            data = await resp.read()
            if len(data) > max_bytes:
                raise ValueError("Image exceeds Discord's 10MB upload limit.")
            return data
          
