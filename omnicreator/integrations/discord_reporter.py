"""[Block (1) Start : Imports, Paths & Helpers]"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional
import urllib.request
from zoneinfo import ZoneInfo

from omnicreator.core.quota_tracker import QuotaTracker

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
BROLL_DIR = BASE_DIR / "assets" / "broll"

STATUS_FILE = DATA_DIR / "status_report.json"
IDEAS_FILE = DATA_DIR / "video_ideas.json"
ACTIVE_ISSUES_FILE = DATA_DIR / "active_issues.json"
PROMPTS_FILE = BROLL_DIR / "broll_prompts.json"
STUDIO_CONFIG_FILE = BASE_DIR / "studio_config.txt"
STUDIO_DB_FILE = DATA_DIR / "studio.db"

IST = ZoneInfo("Asia/Kolkata")
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_env_key(key_name: str) -> str:
    val = os.environ.get(key_name, "").strip()
    if val:
        return val
    env_file = BASE_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key_name:
                return v.strip().strip('"').strip("'")
    return ""


def _load_json(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return fallback


def _save_status(data: Dict[str, Any]) -> None:
    STATUS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _load_active_issues() -> List[Dict[str, Any]]:
    raw = _load_json(ACTIVE_ISSUES_FILE, [])
    return raw if isinstance(raw, list) else []


""" [Block (1) End : Imports, Paths & Helpers]"""


""" [Block (2) Start : Timestamps, Config & DB Lookups]"""


def _parse_timestamp_to_ist(raw_ts: str) -> Optional[datetime]:
    if not raw_ts:
        return None
    s = raw_ts.strip()
    if not s or s.lower() in ("none", "null", "now", "immediate"):
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(IST)
    except Exception:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S %z",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d/%m/%y %H:%M:%S UTC",
        "%d/%m/%y %H:%M UTC",
    ):
        try:
            dt = datetime.strptime(s, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(IST)
        except Exception:
            continue
    return None


def _read_studio_config_kv() -> Dict[str, str]:
    kv: Dict[str, str] = {}
    if not STUDIO_CONFIG_FILE.exists():
        return kv
    for line in STUDIO_CONFIG_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("[") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        kv[k.strip().upper()] = v.strip()
    return kv


def _read_latest_upload_from_db() -> Dict[str, str]:
    info: Dict[str, str] = {}
    if not STUDIO_DB_FILE.exists():
        return info
    try:
        conn = sqlite3.connect(str(STUDIO_DB_FILE))
        cur = conn.cursor()
        tables = [
            r[0]
            for r in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        for tbl in tables:
            cols = [c[1] for c in cur.execute(f"PRAGMA table_info({tbl})").fetchall()]
            col_lower = {c.lower(): c for c in cols}
            title_col = next(
                (
                    col_lower[k]
                    for k in ("title", "video_title", "seo_title", "name")
                    if k in col_lower
                ),
                None,
            )
            sched_col = next(
                (
                    col_lower[k]
                    for k in (
                        "publish_at",
                        "scheduled_at",
                        "schedule_time",
                        "publish_time",
                        "created_at",
                    )
                    if k in col_lower
                ),
                None,
            )
            if title_col:
                order_col = col_lower.get("id") or sched_col or title_col
                row = cur.execute(
                    f"SELECT {title_col}{', ' + sched_col if sched_col else ''} FROM {tbl} ORDER BY {order_col} DESC LIMIT 1"
                ).fetchone()
                if row and row[0]:
                    info["title"] = str(row[0]).strip()
                    if sched_col and len(row) > 1 and row[1]:
                        info["publish_at"] = str(row[1]).strip()
                    break
        conn.close()
    except Exception:
        pass
    return info


def build_publish_timing_text(
    title: str = "", publish_at: str = "", publish_now: bool = False
) -> str:
    now_ist = datetime.now(IST)
    sched_ist = _parse_timestamp_to_ist(publish_at)
    is_scheduled_future = (
        not publish_now
        and sched_ist is not None
        and (sched_ist - now_ist).total_seconds() > 120
    )
    video_label = (
        f' — "{title.strip()}"'
        if title and title.strip() and title.strip().lower() != "none"
        else ""
    )
    if is_scheduled_future and sched_ist is not None:
        return f"SCHEDULED for {sched_ist.strftime('%A, %d %b %Y')} at {sched_ist.strftime('%I:%M %p IST').lstrip('0')}{video_label}"
    return f"PUBLISHING NOW at {now_ist.strftime('%I:%M %p IST').lstrip('0')} ({now_ist.strftime('%A, %d %b %Y')}){video_label}"


""" [Block (2) End : Timestamps, Config & DB Lookups]"""


""" [Block (3) Start : Status Update, Issue Queue Formatting & Discord Send]"""


def update_section(
    section: str,
    status: str,
    summary: str,
    note: str = "",
    upload_meta: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    data = _load_json(STATUS_FILE, {"last_updated_utc": now_iso, "sections": {}})
    if not isinstance(data, dict):
        data = {"last_updated_utc": now_iso, "sections": {}}
    sections = data.setdefault("sections", {})

    final_summary = summary.strip()
    if section.lower() == "upload" and upload_meta:
        timing_line = build_publish_timing_text(
            title=upload_meta.get("title", ""),
            publish_at=upload_meta.get("publish_at", ""),
            publish_now=upload_meta.get("publish_now", "false").lower() == "true",
        )
        if upload_meta.get("url"):
            timing_line = f"{timing_line} | {upload_meta['url'].strip()}"
        final_summary = (
            f"{timing_line} ({final_summary})" if final_summary else timing_line
        )
        data["last_upload"] = {
            "timing_ist": timing_line,
            "title": upload_meta.get("title", ""),
            "publish_at_raw": upload_meta.get("publish_at", ""),
            "url": upload_meta.get("url", ""),
            "updated_utc": now_iso,
        }

    sections[section] = {
        "status": status.upper(),
        "summary": final_summary,
        "note": note.strip(),
        "updated_utc": now_iso,
    }
    data["last_updated_utc"] = now_iso

    ideas = _load_json(IDEAS_FILE, [])
    prompts = _load_json(PROMPTS_FILE, [])
    pending_prompts = [
        str(p.get("name", ""))
        for p in prompts
        if isinstance(p, dict) and not p.get("used")
    ]
    data["buffer"] = {
        "ideas_total": len(ideas) if isinstance(ideas, list) else 0,
        "prompts_total": len(prompts) if isinstance(prompts, list) else 0,
        "prompts_unused": len(pending_prompts),
        "next_queued": pending_prompts[:6],
    }

    qt_report = QuotaTracker().get_report()
    data["quotas"] = {
        "summary_line": qt_report["summary_line"],
        "emergency": qt_report["emergency"],
        "alert_line": qt_report["alert_line"],
    }
    data["active_issues"] = _load_active_issues()
    _save_status(data)
    return data


def format_discord_message(data: Dict[str, Any], trigger: str = "System") -> str:
    cfg = _read_studio_config_kv()
    brand = cfg.get("CHANNEL_NAME") or "OmniCreator"
    now_ist = (
        datetime.now(IST).strftime("%a, %d %b %Y · %I:%M %p IST").replace(" 0", " ")
    )
    lines = [f"**{brand} Unified Status**  |  Triggered by: `{trigger}`"]
    lines.append(f"Updated: `{data.get('last_updated_utc', 'N/A')}` (`{now_ist}`)")

    sections = data.get("sections", {})
    if sections:
        lines.append("\n**Pipeline Components:**")
        for name in ("gemini", "kaggle", "upload"):
            if name in sections:
                s = sections[name]
                note_part = f" — {s['note']}" if s.get("note") else ""
                lines.append(
                    f"- **{name.upper()}** [`{s.get('status', 'OK')}`]: {s.get('summary', '')}{note_part} *({s.get('updated_utc', '')})*"
                )
        for name, s in sections.items():
            if name not in ("gemini", "kaggle", "upload"):
                note_part = f" — {s['note']}" if s.get("note") else ""
                lines.append(
                    f"- **{name.upper()}** [`{s.get('status', 'OK')}`]: {s.get('summary', '')}{note_part} *({s.get('updated_utc', '')})*"
                )

    issues = (
        data.get("active_issues")
        if isinstance(data.get("active_issues"), list)
        else _load_active_issues()
    )
    if issues:
        lines.append(f"\n**Pending Issues Queue ({len(issues)}):**")
        for iss in issues[:5]:
            lines.append(
                f"- `{iss.get('file', '?')}:{iss.get('line', 0)}` ({iss.get('func', '?')}) — {iss.get('key', 'issue')}: {str(iss.get('error', ''))[:120]}"
            )
    else:
        lines.append("\n**Pending Issues Queue:** None (clean)")

    buf = data.get("buffer", {})
    if buf:
        queued = ", ".join(f"`{q}`" for q in buf.get("next_queued", [])) or "None"
        lines.append(
            f"\n**Saved Buffer:** **{buf.get('ideas_total', 0)}** ideas | "
            f"**{buf.get('prompts_unused', 0)}/{buf.get('prompts_total', 0)}** B-roll prompts unused\n"
            f"Next for Kaggle: {queued}"
        )

    quotas = data.get("quotas", {})
    if quotas:
        lines.append(f"\n**Quotas:** `{quotas.get('summary_line', 'N/A')}`")
        if quotas.get("emergency"):
            lines.append(f"**ALERT:** {quotas.get('alert_line', '')}")

    return "\n".join(lines)[:1950]


def send_discord(message: str) -> bool:
    webhook_url = _load_env_key("DISCORD_WEBHOOK_URL")
    if not webhook_url:
        print("DISCORD_WEBHOOK_URL not set; skipping Discord send.")
        return False
    req = urllib.request.Request(
        webhook_url,
        data=json.dumps({"content": message}).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "OmniCreator-Bot"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return 200 <= resp.status < 300


def entry_point(**payload: Any) -> Dict[str, Any]:
    data = update_section(
        section=str(payload.get("section", "upload")),
        status=str(payload.get("status", "OK")),
        summary=str(payload.get("summary", "")),
        note=str(payload.get("note", "")),
        upload_meta=payload.get("upload_meta"),
    )
    msg = format_discord_message(
        data, trigger=str(payload.get("trigger", "entry_point"))
    )
    sent = send_discord(msg) if payload.get("send") else False
    return exit_point(data=data, message=msg, sent=sent, **payload)


def exit_point(status: str = "ok", **payload: Any) -> Dict[str, Any]:
    return {
        "source": "omnicreator.integrations.discord_reporter",
        "status": status,
        **payload,
    }


""" [Block (3) End : Status Update, Issue Queue Formatting & Discord Send]"""
