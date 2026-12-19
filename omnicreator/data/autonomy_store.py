"""[Block (1) Start : Autonomous DB Store (Reputation, Gemini History, Niche Insights)]"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional

DEFAULT_DB_PATH = Path("data") / "studio.db"


class AutonomyStore:
    """Stores asset whitelist/denylist, Gemini prompt/response history, and trend/channel proposals."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS asset_reputation (
                    asset_type TEXT NOT NULL,
                    asset_id TEXT NOT NULL,
                    domain TEXT DEFAULT 'general',
                    status TEXT NOT NULL DEFAULT 'neutral', -- neutral | whitelist | denylist
                    uses INTEGER DEFAULT 0,
                    claims INTEGER DEFAULT 0,
                    avg_retention REAL DEFAULT 0.0,
                    reason TEXT DEFAULT '',
                    updated_utc TEXT NOT NULL,
                    PRIMARY KEY (asset_type, asset_id)
                );

                CREATE TABLE IF NOT EXISTS gemini_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_utc TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    response TEXT NOT NULL,
                    meta_json TEXT DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS channel_proposals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_utc TEXT NOT NULL,
                    proposed_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    score REAL DEFAULT 0.0,
                    pros TEXT DEFAULT '',
                    cons TEXT DEFAULT '',
                    stats_json TEXT DEFAULT '{}',
                    notified_discord INTEGER DEFAULT 0
                );
                """
            )

    def _now_utc(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    # --- Asset Whitelist / Denylist ---
    def mark_asset(
        self,
        asset_type: str,
        asset_id: str,
        status: str,
        domain: str = "general",
        reason: str = "",
        avg_retention: float = 0.0,
        claim_hit: bool = False,
    ) -> None:
        if status not in ("neutral", "whitelist", "denylist"):
            raise ValueError(f"Invalid asset status: {status}")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO asset_reputation
                    (asset_type, asset_id, domain, status, uses, claims, avg_retention, reason, updated_utc)
                VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)
                ON CONFLICT(asset_type, asset_id) DO UPDATE SET
                    status = excluded.status,
                    uses = uses + 1,
                    claims = claims + ?,
                    avg_retention = CASE WHEN excluded.avg_retention > 0 THEN excluded.avg_retention ELSE avg_retention END,
                    reason = CASE WHEN excluded.reason != '' THEN excluded.reason ELSE reason END,
                    updated_utc = excluded.updated_utc
                """,
                (
                    asset_type,
                    asset_id,
                    domain,
                    status,
                    1 if claim_hit else 0,
                    avg_retention,
                    reason,
                    self._now_utc(),
                    1 if claim_hit else 0,
                ),
            )

    def get_assets(self, asset_type: str, status: str) -> List[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT asset_id FROM asset_reputation WHERE asset_type = ? AND status = ? ORDER BY avg_retention DESC",
                (asset_type, status),
            ).fetchall()
            return [r["asset_id"] for r in rows]

    # --- Gemini Prompt History (replaces missing web-app history) ---
    def log_gemini(
        self,
        domain: str,
        purpose: str,
        prompt: str,
        response: str,
        meta: Optional[Dict[str, Any]] = None,
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO gemini_history (created_utc, domain, purpose, prompt, response, meta_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    self._now_utc(),
                    domain,
                    purpose,
                    prompt,
                    response,
                    json.dumps(meta or {}, ensure_ascii=False),
                ),
            )
            return int(cur.lastrowid)

    def recent_gemini(self, limit: int = 10) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM gemini_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Autonomous Channel Proposals ---
    def save_proposal(
        self,
        proposed_name: str,
        category: str,
        score: float,
        pros: str,
        cons: str,
        stats: Optional[Dict[str, Any]] = None,
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO channel_proposals
                    (created_utc, proposed_name, category, score, pros, cons, stats_json, notified_discord)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    self._now_utc(),
                    proposed_name,
                    category,
                    float(score),
                    pros,
                    cons,
                    json.dumps(stats or {}, ensure_ascii=False),
                ),
            )
            return int(cur.lastrowid)


""" [Block (1) End : Autonomous DB Store]"""
