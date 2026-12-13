from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "studio.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

PT_TZ = ZoneInfo("America/Los_Angeles")
DAILY_LIMIT = 10000


class YouTubeQuotaTracker:
    """Tracks daily YouTube Data API v3 quota inside SQLite (data/studio.db), resetting at 00:00 PT."""

    COSTS = {
        "list": 1,
        "read": 1,
        "update": 50,
        "delete": 50,
        "search": 100,
        "upload": 1600,
    }

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._init_table()
        self._state = self._load()
        self._check_reset()

    @staticmethod
    def _today_pt() -> str:
        return datetime.now(PT_TZ).strftime("%Y-%m-%d")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(DB_PATH), timeout=5.0)

    def _init_table(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS yt_quota (
                        id INTEGER PRIMARY KEY CHECK (id = 1),
                        date_pt TEXT NOT NULL,
                        used INTEGER NOT NULL DEFAULT 0,
                        daily_limit INTEGER NOT NULL DEFAULT 10000,
                        calls INTEGER NOT NULL DEFAULT 0,
                        last_action TEXT,
                        updated_utc TEXT NOT NULL
                    )
                    """
                )
                conn.commit()
            finally:
                conn.close()

    def _load(self) -> Dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT date_pt, used, daily_limit, calls, last_action, updated_utc FROM yt_quota WHERE id = 1"
                ).fetchone()
            finally:
                conn.close()
        if row:
            return {
                "date_pt": row[0],
                "used": int(row[1]),
                "limit": int(row[2]),
                "calls": int(row[3]),
                "last_action": row[4] or "None",
                "updated_utc": row[5],
            }
        fresh = {
            "date_pt": self._today_pt(),
            "used": 0,
            "limit": DAILY_LIMIT,
            "calls": 0,
            "last_action": "Initialized",
            "updated_utc": datetime.now(timezone.utc).strftime("%d/%m/%y %H:%M:%S UTC"),
        }
        self._save(fresh)
        return fresh

    def _save(self, state: Dict[str, Any]) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO yt_quota (id, date_pt, used, daily_limit, calls, last_action, updated_utc)
                    VALUES (1, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        date_pt = excluded.date_pt,
                        used = excluded.used,
                        daily_limit = excluded.daily_limit,
                        calls = excluded.calls,
                        last_action = excluded.last_action,
                        updated_utc = excluded.updated_utc
                    """,
                    (
                        state["date_pt"],
                        int(state["used"]),
                        int(state["limit"]),
                        int(state["calls"]),
                        state["last_action"],
                        state["updated_utc"],
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    def _check_reset(self) -> None:
        today = self._today_pt()
        if self._state.get("date_pt") != today:
            self._state = {
                "date_pt": today,
                "used": 0,
                "limit": DAILY_LIMIT,
                "calls": 0,
                "last_action": "Daily reset (00:00 PT)",
                "updated_utc": datetime.now(timezone.utc).strftime(
                    "%d/%m/%y %H:%M:%S UTC"
                ),
            }
            self._save(self._state)

    def consume(self, action: str, custom_cost: int = 0) -> Dict[str, Any]:
        cost = custom_cost if custom_cost > 0 else self.COSTS.get(action, 1)
        with self._lock:
            self._check_reset()
            self._state["used"] = int(self._state.get("used", 0)) + cost
            self._state["calls"] = int(self._state.get("calls", 0)) + 1
            self._state["last_action"] = f"{action} (+{cost})"
            self._state["updated_utc"] = datetime.now(timezone.utc).strftime(
                "%d/%m/%y %H:%M:%S UTC"
            )
            self._save(self._state)
            return self.status()

    def status(self) -> Dict[str, Any]:
        with self._lock:
            self._check_reset()
            used = int(self._state.get("used", 0))
            limit = int(self._state.get("limit", DAILY_LIMIT))
            pct = round((used / max(1, limit)) * 100.0, 1)
            return {
                "used": used,
                "limit": limit,
                "remaining": max(0, limit - used),
                "pct": pct,
                "calls": int(self._state.get("calls", 0)),
                "date_pt": self._state.get("date_pt", self._today_pt()),
                "last_action": self._state.get("last_action", "None"),
            }
