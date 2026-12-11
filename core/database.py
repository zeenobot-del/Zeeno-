import json
import aiosqlite
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

DEFAULT_MODULES = {
    "channel_create": {"enabled": True, "threshold": 2, "window": 10, "punishment": "quarantine"},
    "channel_delete": {"enabled": True, "threshold": 2, "window": 10, "punishment": "quarantine"},
    "role_create": {"enabled": True, "threshold": 2, "window": 10, "punishment": "quarantine"},
    "role_delete": {"enabled": True, "threshold": 2, "window": 10, "punishment": "quarantine"},
    "role_update": {"enabled": True, "threshold": 1, "window": 10, "punishment": "strip"},
    "member_ban": {"enabled": True, "threshold": 2, "window": 15, "punishment": "ban"},
    "member_kick": {"enabled": True, "threshold": 2, "window": 15, "punishment": "quarantine"},
    "member_prune": {"enabled": True, "threshold": 1, "window": 60, "punishment": "ban"},
    "bot_add": {"enabled": True, "threshold": 1, "window": 60, "punishment": "ban"},
    "webhook_create": {"enabled": True, "threshold": 1, "window": 15, "punishment": "quarantine"},
    "guild_update": {"enabled": True, "threshold": 1, "window": 15, "punishment": "quarantine"},
    "emoji_delete": {"enabled": True, "threshold": 3, "window": 15, "punishment": "strip"},
    "mention_spam": {"enabled": True, "threshold": 2, "window": 10, "punishment": "quarantine"},
}


class Database:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn: Optional[aiosqlite.Connection] = None

    async def connect(self):
        self.conn = await aiosqlite.connect(self.db_path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA journal_mode=WAL;")
        await self.conn.execute("PRAGMA foreign_keys=ON;")
        await self._init_schema()

    async def close(self):
        if self.conn:
            await self.conn.close()

    async def _init_schema(self):
        schema = """
        CREATE TABLE IF NOT EXISTS guild_configs (
            guild_id INTEGER PRIMARY KEY,
            prefix TEXT NOT NULL DEFAULT '!',
            antinuke_enabled INTEGER NOT NULL DEFAULT 1,
            panic_mode INTEGER NOT NULL DEFAULT 0,
            quarantine_role_id INTEGER,
            modules_json TEXT NOT NULL,
            warn_threshold INTEGER NOT NULL DEFAULT 3,
            warn_punishment TEXT NOT NULL DEFAULT 'timeout:1h'
        );

        CREATE TABLE IF NOT EXISTS no_prefix_users (
            user_id INTEGER PRIMARY KEY,
            added_by INTEGER NOT NULL,
            added_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS extra_owners (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            added_by INTEGER NOT NULL,
            added_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS whitelist_entries (
            guild_id INTEGER NOT NULL,
            target_type TEXT NOT NULL CHECK(target_type IN ('user', 'role')),
            target_id INTEGER NOT NULL,
            allowed_modules TEXT NOT NULL,
            added_by INTEGER NOT NULL,
            added_at TEXT NOT NULL,
            expires_at TEXT,
            PRIMARY KEY (guild_id, target_type, target_id)
        );

        CREATE TABLE IF NOT EXISTS quarantined_users (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            saved_roles_json TEXT NOT NULL,
            reason TEXT NOT NULL,
            quarantined_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS server_snapshots (
            guild_id INTEGER PRIMARY KEY,
            guild_meta_json TEXT NOT NULL,
            roles_json TEXT NOT NULL,
            channels_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS log_configs (
            guild_id INTEGER PRIMARY KEY,
            default_channel_id INTEGER,
            channel_logs_id INTEGER,
            role_logs_id INTEGER,
            member_logs_id INTEGER,
            message_logs_id INTEGER,
            voice_logs_id INTEGER,
            server_logs_id INTEGER,
            security_logs_id INTEGER,
            ignored_channels_json TEXT NOT NULL DEFAULT '[]',
            ignored_roles_json TEXT NOT NULL DEFAULT '[]'
        );

        CREATE TABLE IF NOT EXISTS mod_cases (
            case_id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            target_id INTEGER NOT NULL,
            moderator_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            reason TEXT NOT NULL,
            duration TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS warnings (
            warn_id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            moderator_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS verification_configs (
            guild_id INTEGER PRIMARY KEY,
            enabled INTEGER NOT NULL DEFAULT 0,
            channel_id INTEGER,
            verified_role_id INTEGER,
            unverified_role_id INTEGER,
            mode TEXT NOT NULL DEFAULT 'button',
            min_account_age_days INTEGER NOT NULL DEFAULT 0,
            embed_title TEXT NOT NULL DEFAULT 'Server Verification',
            embed_description TEXT NOT NULL DEFAULT 'Click the button below to verify your account and gain access to the server.',
            embed_color INTEGER NOT NULL DEFAULT 3066993
        );
        """
        await self.conn.executescript(schema)
        await self.conn.commit()

    async def get_guild_config(self, guild_id: int) -> Dict[str, Any]:
        cur = await self.conn.execute("SELECT * FROM guild_configs WHERE guild_id = ?", (guild_id,))
        row = await cur.fetchone()
        if not row:
            modules_str = json.dumps(DEFAULT_MODULES)
            await self.conn.execute(
                "INSERT INTO guild_configs (guild_id, prefix, modules_json) VALUES (?, '!', ?)",
                (guild_id, modules_str),
            )
            await self.conn.commit()
            return {
                "guild_id": guild_id,
                "prefix": "!",
                "antinuke_enabled": True,
                "panic_mode": False,
                "quarantine_role_id": None,
                "modules": json.loads(modules_str),
                "warn_threshold": 3,
                "warn_punishment": "timeout:1h",
            }
        data = dict(row)
        data["antinuke_enabled"] = bool(data["antinuke_enabled"])
        data["panic_mode"] = bool(data["panic_mode"])
        data["modules"] = json.loads(data.pop("modules_json"))
        for k, v in DEFAULT_MODULES.items():
            data["modules"].setdefault(k, v)
        return data

    async def update_guild_config(self, guild_id: int, **kwargs):
        await self.get_guild_config(guild_id)
        if "modules" in kwargs:
            kwargs["modules_json"] = json.dumps(kwargs.pop("modules"))
        if "antinuke_enabled" in kwargs:
            kwargs["antinuke_enabled"] = int(kwargs["antinuke_enabled"])
        if "panic_mode" in kwargs:
            kwargs["panic_mode"] = int(kwargs["panic_mode"])
        cols = ", ".join(f"{k} = ?" for k in kwargs)
        vals = list(kwargs.values()) + [guild_id]
        await self.conn.execute(f"UPDATE guild_configs SET {cols} WHERE guild_id = ?", vals)
        await self.conn.commit()

    async def get_all_noprefix_users(self) -> List[int]:
        cur = await self.conn.execute("SELECT user_id FROM no_prefix_users")
        return [r["user_id"] for r in await cur.fetchall()]

    async def add_noprefix_user(self, user_id: int, added_by: int):
        now = datetime.now(timezone.utc).isoformat()
        await self.conn.execute(
            "INSERT OR REPLACE INTO no_prefix_users (user_id, added_by, added_at) VALUES (?, ?, ?)",
            (user_id, added_by, now),
        )
        await self.conn.commit()

    async def remove_noprefix_user(self, user_id: int):
        await self.conn.execute("DELETE FROM no_prefix_users WHERE user_id = ?", (user_id,))
        await self.conn.commit()

    async def get_extra_owners(self, guild_id: int) -> List[int]:
        cur = await self.conn.execute("SELECT user_id FROM extra_owners WHERE guild_id = ?", (guild_id,))
        return [r["user_id"] for r in await cur.fetchall()]

    async def add_extra_owner(self, guild_id: int, user_id: int, added_by: int):
        now = datetime.now(timezone.utc).isoformat()
        await self.conn.execute(
            "INSERT OR REPLACE INTO extra_owners (guild_id, user_id, added_by, added_at) VALUES (?, ?, ?, ?)",
            (guild_id, user_id, added_by, now),
        )
        await self.conn.commit()

    async def remove_extra_owner(self, guild_id: int, user_id: int):
        await self.conn.execute(
            "DELETE FROM extra_owners WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        )
        await self.conn.commit()

    async def get_whitelist_entries(self, guild_id: int) -> List[Dict[str, Any]]:
        cur = await self.conn.execute("SELECT * FROM whitelist_entries WHERE guild_id = ?", (guild_id,))
        rows = await cur.fetchall()
        res = []
        for r in rows:
            d = dict(r)
            d["allowed_modules"] = json.loads(d["allowed_modules"])
            res.append(d)
        return res

    async def upsert_whitelist(
        self,
        guild_id: int,
        target_type: str,
        target_id: int,
        allowed_modules: List[str],
        added_by: int,
        expires_at: Optional[str] = None,
    ):
        now = datetime.now(timezone.utc).isoformat()
        await self.conn.execute(
            """
            INSERT OR REPLACE INTO whitelist_entries
            (guild_id, target_type, target_id, allowed_modules, added_by, added_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (guild_id, target_type, target_id, json.dumps(allowed_modules), added_by, now, expires_at),
        )
        await self.conn.commit()

    async def remove_whitelist(self, guild_id: int, target_type: str, target_id: int):
        await self.conn.execute(
            "DELETE FROM whitelist_entries WHERE guild_id = ? AND target_type = ? AND target_id = ?",
            (guild_id, target_type, target_id),
        )
        await self.conn.commit()

    async def clear_whitelist(self, guild_id: int):
        await self.conn.execute("DELETE FROM whitelist_entries WHERE guild_id = ?", (guild_id,))
        await self.conn.commit()

    async def save_quarantine(self, guild_id: int, user_id: int, role_ids: List[int], reason: str):
        now = datetime.now(timezone.utc).isoformat()
        await self.conn.execute(
            """
            INSERT OR REPLACE INTO quarantined_users
            (guild_id, user_id, saved_roles_json, reason, quarantined_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (guild_id, user_id, json.dumps(role_ids), reason, now),
        )
        await self.conn.commit()

    async def pop_quarantine(self, guild_id: int, user_id: int) -> Optional[Dict[str, Any]]:
        cur = await self.conn.execute(
            "SELECT * FROM quarantined_users WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        )
        row = await cur.fetchone()
        if not row:
            return None
        await self.conn.execute(
            "DELETE FROM quarantined_users WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        )
        await self.conn.commit()
        data = dict(row)
        data["saved_roles"] = json.loads(data.pop("saved_roles_json"))
        return data

    async def list_quarantined(self, guild_id: int) -> List[Dict[str, Any]]:
        cur = await self.conn.execute("SELECT * FROM quarantined_users WHERE guild_id = ?", (guild_id,))
        return [dict(r) for r in await cur.fetchall()]

    async def save_snapshot(self, guild_id: int, guild_meta: dict, roles: list, channels: list):
        now = datetime.now(timezone.utc).isoformat()
        await self.conn.execute(
            """
            INSERT OR REPLACE INTO server_snapshots
            (guild_id, guild_meta_json, roles_json, channels_json, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (guild_id, json.dumps(guild_meta), json.dumps(roles), json.dumps(channels), now),
        )
        await self.conn.commit()

    async def get_snapshot(self, guild_id: int) -> Optional[Dict[str, Any]]:
        cur = await self.conn.execute("SELECT * FROM server_snapshots WHERE guild_id = ?", (guild_id,))
        row = await cur.fetchone()
        if not row:
            return None
        return {
            "guild_meta": json.loads(row["guild_meta_json"]),
            "roles": json.loads(row["roles_json"]),
            "channels": json.loads(row["channels_json"]),
            "updated_at": row["updated_at"],
        }

    async def get_log_config(self, guild_id: int) -> Dict[str, Any]:
        cur = await self.conn.execute("SELECT * FROM log_configs WHERE guild_id = ?", (guild_id,))
        row = await cur.fetchone()
        if not row:
            await self.conn.execute("INSERT INTO log_configs (guild_id) VALUES (?)", (guild_id,))
            await self.conn.commit()
            return await self.get_log_config(guild_id)
        d = dict(row)
        d["ignored_channels"] = json.loads(d.pop("ignored_channels_json"))
        d["ignored_roles"] = json.loads(d.pop("ignored_roles_json"))
        return d

    async def update_log_config(self, guild_id: int, **kwargs):
        await self.get_log_config(guild_id)
        if "ignored_channels" in kwargs:
            kwargs["ignored_channels_json"] = json.dumps(kwargs.pop("ignored_channels"))
        if "ignored_roles" in kwargs:
            kwargs["ignored_roles_json"] = json.dumps(kwargs.pop("ignored_roles"))
        cols = ", ".join(f"{k} = ?" for k in kwargs)
        vals = list(kwargs.values()) + [guild_id]
        await self.conn.execute(f"UPDATE log_configs SET {cols} WHERE guild_id = ?", vals)
        await self.conn.commit()

    async def create_mod_case(
        self, guild_id: int, target_id: int, moderator_id: int, action: str, reason: str, duration: Optional[str] = None
    ) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = await self.conn.execute(
            """
            INSERT INTO mod_cases (guild_id, target_id, moderator_id, action, reason, duration, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (guild_id, target_id, moderator_id, action, reason, duration, now),
        )
        await self.conn.commit()
        return cur.lastrowid

    async def add_warning(self, guild_id: int, user_id: int, moderator_id: int, reason: str) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = await self.conn.execute(
            "INSERT INTO warnings (guild_id, user_id, moderator_id, reason, created_at) VALUES (?, ?, ?, ?, ?)",
            (guild_id, user_id, moderator_id, reason, now),
        )
        await self.conn.commit()
        return cur.lastrowid

    async def get_warnings(self, guild_id: int, user_id: int) -> List[Dict[str, Any]]:
        cur = await self.conn.execute(
            "SELECT * FROM warnings WHERE guild_id = ? AND user_id = ? ORDER BY warn_id ASC",
            (guild_id, user_id),
        )
        return [dict(r) for r in await cur.fetchall()]

    async def remove_warning(self, guild_id: int, warn_id: int) -> bool:
        cur = await self.conn.execute(
            "DELETE FROM warnings WHERE guild_id = ? AND warn_id = ?", (guild_id, warn_id)
        )
        await self.conn.commit()
        return cur.rowcount > 0

    async def clear_warnings(self, guild_id: int, user_id: int) -> int:
        cur = await self.conn.execute(
            "DELETE FROM warnings WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        )
        await self.conn.commit()
        return cur.rowcount

    async def get_verification_config(self, guild_id: int) -> Dict[str, Any]:
        cur = await self.conn.execute("SELECT * FROM verification_configs WHERE guild_id = ?", (guild_id,))
        row = await cur.fetchone()
        if not row:
            await self.conn.execute("INSERT INTO verification_configs (guild_id) VALUES (?)", (guild_id,))
            await self.conn.commit()
            return await self.get_verification_config(guild_id)
        d = dict(row)
        d["enabled"] = bool(d["enabled"])
        return d

    async def update_verification_config(self, guild_id: int, **kwargs):
        await self.get_verification_config(guild_id)
        if "enabled" in kwargs:
            kwargs["enabled"] = int(kwargs["enabled"])
        cols = ", ".join(f"{k} = ?" for k in kwargs)
        vals = list(kwargs.values()) + [guild_id]
        await self.conn.execute(f"UPDATE verification_configs SET {cols} WHERE guild_id = ?", vals)
        await self.conn.commit()
