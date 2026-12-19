"""[Block (1) Start : Imports, Paths & Constants]"""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
BROLL_DIR = BASE_DIR / "assets" / "broll"

QUOTA_STATE_FILE = DATA_DIR / "quota_state.json"
KAGGLE_QUOTA_FILE = BROLL_DIR / "kaggle_quota.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)
BROLL_DIR.mkdir(parents=True, exist_ok=True)

SOFT_CAP_PCT = 75.0

DEFAULTS = {
    "youtube_units_daily_max": 10000,  # YouTube Data API v3 default daily quota
    "github_minutes_monthly_max": 2000,  # GitHub Actions Free (private repos; public is unlimited)
    "kaggle_minutes_weekly_max": 1800,  # 30 hrs/week
    "discord_requests_daily_max": 500,  # Safe self-imposed daily cap
    "gemini_requests_daily_max": 20,  # Conservative free-tier daily cap (workflow uses 2/day)
}
""" [Block (1) End : Imports, Paths & Constants]"""


""" [Block (2) Start : Reset Window & JSON Helpers]"""


def _next_youtube_reset_utc(now: datetime) -> datetime:
    reset = now.replace(hour=8, minute=0, second=0, microsecond=0)
    if reset <= now:
        reset += timedelta(days=1)
    return reset


def _next_github_reset_utc(now: datetime) -> datetime:
    if now.month == 12:
        return now.replace(
            year=now.year + 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0
        )
    return now.replace(
        month=now.month + 1, day=1, hour=0, minute=0, second=0, microsecond=0
    )


def _next_kaggle_reset_utc(now: datetime) -> datetime:
    days_ahead = (5 - now.weekday()) % 7
    reset = (now + timedelta(days=days_ahead)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    if reset <= now:
        reset += timedelta(days=7)
    return reset


def _estimate_exhaustion_str(
    used: float, limit: float, period_start: datetime, now: datetime
) -> str:
    if used <= 0:
        return "N/A (0 used)"
    elapsed_days = max(0.05, (now - period_start).total_seconds() / 86400.0)
    rate_per_day = used / elapsed_days
    remaining = max(0.0, limit - used)
    if remaining <= 0:
        return now.strftime("%Y-%m-%d %H:%M UTC (EXHAUSTED)")
    days_left = remaining / rate_per_day
    eta = now + timedelta(days=days_left)
    return eta.strftime("%Y-%m-%d %H:%M UTC")


def _load_json(path: Path, fallback: Dict[str, Any]) -> Dict[str, Any]:
    if not path.exists():
        return dict(fallback)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return dict(fallback)


""" [Block (2) End : Reset Window & JSON Helpers]"""


""" [Block (3) Start : QuotaTracker Class with Entry/Exit Points]"""


class QuotaTracker:
    """Tracks YouTube, GitHub Actions, Kaggle GPU, Discord, and Gemini usage against a 75% soft cap."""

    def __init__(self) -> None:
        self.now = datetime.now(timezone.utc)
        self.state = self._load_and_roll_periods()

    def entry_point(self, action: str = "report", **payload: Any) -> Dict[str, Any]:
        """Standardized input gate (select *)."""
        if action == "can_call_gemini":
            return self.exit_point(allowed=self.can_call_gemini(), **payload)
        if action == "add_gemini":
            self.add_gemini_requests(int(payload.get("count", 1)))
            return self.exit_point(updated=True, **payload)
        if action == "add_youtube":
            self.add_youtube_units(int(payload.get("units", 0)))
            return self.exit_point(updated=True, **payload)
        if action == "add_github":
            self.add_github_minutes(float(payload.get("minutes", 0.0)))
            return self.exit_point(updated=True, **payload)
        if action == "add_discord":
            self.add_discord_requests(int(payload.get("count", 1)))
            return self.exit_point(updated=True, **payload)
        return self.exit_point(**self.get_report(), **payload)

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        """Standardized output gate (select *)."""
        return {"source": "omnicreator.core.quota_tracker", "status": status, **payload}

    def _load_and_roll_periods(self) -> Dict[str, Any]:
        today = self.now.strftime("%Y-%m-%d")
        month = self.now.strftime("%Y-%m")
        state = _load_json(
            QUOTA_STATE_FILE,
            {
                "yt_date": today,
                "yt_units_used": 0,
                "gh_month": month,
                "gh_minutes_used": 0.0,
                "discord_date": today,
                "discord_requests_used": 0,
                "gemini_date": today,
                "gemini_requests_used": 0,
                "last_updated_utc": self.now.isoformat(),
            },
        )
        if state.get("yt_date") != today:
            state["yt_date"] = today
            state["yt_units_used"] = 0
        if state.get("gh_month") != month:
            state["gh_month"] = month
            state["gh_minutes_used"] = 0.0
        if state.get("discord_date") != today:
            state["discord_date"] = today
            state["discord_requests_used"] = 0
        if state.get("gemini_date") != today:
            state["gemini_date"] = today
            state["gemini_requests_used"] = 0
        return state

    def save(self) -> None:
        self.state["last_updated_utc"] = datetime.now(timezone.utc).isoformat()
        QUOTA_STATE_FILE.write_text(json.dumps(self.state, indent=2), encoding="utf-8")

    def add_youtube_units(self, units: int) -> None:
        self.state["yt_units_used"] = int(self.state.get("yt_units_used", 0)) + max(
            0, int(units)
        )
        self.save()

    def add_github_minutes(self, minutes: float) -> None:
        self.state["gh_minutes_used"] = round(
            float(self.state.get("gh_minutes_used", 0.0)) + max(0.0, float(minutes)), 2
        )
        self.save()

    def add_discord_requests(self, count: int = 1) -> None:
        self.state["discord_requests_used"] = int(
            self.state.get("discord_requests_used", 0)
        ) + max(0, int(count))
        self.save()

    def add_gemini_requests(self, count: int = 1) -> None:
        self.state["gemini_requests_used"] = int(
            self.state.get("gemini_requests_used", 0)
        ) + max(0, int(count))
        self.save()

    def can_call_gemini(self) -> bool:
        used = int(self.state.get("gemini_requests_used", 0))
        limit = DEFAULTS["gemini_requests_daily_max"]
        return (used / limit) * 100.0 < SOFT_CAP_PCT

    def _read_kaggle_quota(self) -> Dict[str, Any]:
        default_k = {
            "week_start_utc": (self.now - timedelta(days=(self.now.weekday() - 5) % 7))
            .replace(hour=0, minute=0, second=0, microsecond=0)
            .isoformat(),
            "gpu_minutes_used": 0.0,
            "gpu_minutes_limit": DEFAULTS["kaggle_minutes_weekly_max"],
            "clips_generated_week": 0,
            "last_run_utc": "Never",
        }
        return _load_json(KAGGLE_QUOTA_FILE, default_k)

    def get_report(self) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        yt_used = int(self.state.get("yt_units_used", 0))
        yt_max = DEFAULTS["youtube_units_daily_max"]
        yt_pct = round((yt_used / yt_max) * 100.0, 1)
        yt_start = now.replace(hour=8, minute=0, second=0, microsecond=0)
        if yt_start > now:
            yt_start -= timedelta(days=1)

        gh_used = float(self.state.get("gh_minutes_used", 0.0))
        gh_max = DEFAULTS["github_minutes_monthly_max"]
        gh_pct = round((gh_used / gh_max) * 100.0, 1)
        gh_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        dc_used = int(self.state.get("discord_requests_used", 0))
        dc_max = DEFAULTS["discord_requests_daily_max"]
        dc_pct = round((dc_used / dc_max) * 100.0, 1)
        dc_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        gm_used = int(self.state.get("gemini_requests_used", 0))
        gm_max = DEFAULTS["gemini_requests_daily_max"]
        gm_pct = round((gm_used / gm_max) * 100.0, 1)
        gm_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        kg = self._read_kaggle_quota()
        kg_used = float(kg.get("gpu_minutes_used", 0.0))
        kg_max = float(
            kg.get("gpu_minutes_limit", DEFAULTS["kaggle_minutes_weekly_max"])
        )
        kg_pct = round((kg_used / kg_max) * 100.0, 1) if kg_max > 0 else 0.0
        try:
            kg_start = datetime.fromisoformat(
                str(kg.get("week_start_utc", "")).replace("Z", "+00:00")
            )
        except Exception:
            kg_start = now - timedelta(days=1)

        services = [
            {
                "name": "YouTube API",
                "used": yt_used,
                "max": yt_max,
                "unit": "units",
                "pct": yt_pct,
                "reset": _next_youtube_reset_utc(now).strftime("%Y-%m-%d %H:%M UTC"),
                "eta": _estimate_exhaustion_str(yt_used, yt_max, yt_start, now),
            },
            {
                "name": "GitHub Actions",
                "used": round(gh_used, 1),
                "max": gh_max,
                "unit": "min",
                "pct": gh_pct,
                "reset": _next_github_reset_utc(now).strftime("%Y-%m-%d %H:%M UTC"),
                "eta": _estimate_exhaustion_str(gh_used, gh_max, gh_start, now),
            },
            {
                "name": "Kaggle GPU",
                "used": round(kg_used, 1),
                "max": int(kg_max),
                "unit": "min",
                "pct": kg_pct,
                "reset": _next_kaggle_reset_utc(now).strftime("%Y-%m-%d %H:%M UTC"),
                "eta": _estimate_exhaustion_str(kg_used, kg_max, kg_start, now),
            },
            {
                "name": "Discord",
                "used": dc_used,
                "max": dc_max,
                "unit": "req",
                "pct": dc_pct,
                "reset": (dc_start + timedelta(days=1)).strftime("%Y-%m-%d %H:%M UTC"),
                "eta": _estimate_exhaustion_str(dc_used, dc_max, dc_start, now),
            },
            {
                "name": "Gemini API",
                "used": gm_used,
                "max": gm_max,
                "unit": "req",
                "pct": gm_pct,
                "reset": (gm_start + timedelta(days=1)).strftime("%Y-%m-%d %H:%M UTC"),
                "eta": _estimate_exhaustion_str(gm_used, gm_max, gm_start, now),
            },
        ]

        alerts: List[str] = []
        for s in services:
            if s["pct"] >= SOFT_CAP_PCT:
                alerts.append(
                    f"EMERGENCY {s['name']}: {s['pct']}% used ({s['used']}/{s['max']} {s['unit']}) | "
                    f"Est. Exhaust: {s['eta']} | Reset: {s['reset']}"
                )

        summary_line = " | ".join(
            f"{s['name']}={s['pct']}% ({s['used']}/{s['max']})" for s in services
        )
        return {
            "services": services,
            "emergency": len(alerts) > 0,
            "alerts": alerts,
            "summary_line": summary_line,
            "alert_line": " ;; ".join(alerts)
            if alerts
            else "OK (all under 75% soft cap)",
        }


""" [Block (3) End : QuotaTracker Class with Entry/Exit Points]"""
