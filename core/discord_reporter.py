import argparse
import json
import os
import re
import sqlite3
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

from core.quota_tracker import QuotaTracker

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
BROLL_DIR = BASE_DIR / "assets" / "broll"

STATUS_FILE = DATA_DIR / "status_report.json"
IDEAS_FILE = DATA_DIR / "video_ideas.json"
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


def _parse_timestamp_to_ist(raw_ts: str) -> Optional[datetime]:
    """Parses ISO or common UTC/local timestamp strings into Asia/Kolkata (IST) datetime."""
    if not raw_ts:
        return None
    s = raw_ts.strip()
    if not s or s.lower() in ("none", "null", "now", "immediate"):
        return None

    # Handle trailing Z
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
    """Best-effort lookup from studio.db if an upload table exists."""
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
    title: str = "",
    publish_at: str = "",
    publish_now: bool = False,
) -> str:
    """Formats clear IST publishing status for Discord & YouTube Studio lookup."""
    now_ist = datetime.now(IST)
    sched_ist = _parse_timestamp_to_ist(publish_at)

    # Determine if scheduled for a future time or publishing now
    is_scheduled_future = False
    if not publish_now and sched_ist is not None:
        # Allow 2-minute tolerance for clock/execution jitter
        if (sched_ist - now_ist).total_seconds() > 120:
            is_scheduled_future = True

    video_label = (
        f' — "{title.strip()}"'
        if title and title.strip() and title.strip().lower() != "none"
        else ""
    )

    if is_scheduled_future and sched_ist is not None:
        day_str = sched_ist.strftime("%A, %d %b %Y")
        time_str = sched_ist.strftime("%I:%M %p IST").lstrip("0")
        return f"SCHEDULED for {day_str} at {time_str}{video_label}"

    now_day = now_ist.strftime("%A, %d %b %Y")
    now_time = now_ist.strftime("%I:%M %p IST").lstrip("0")
    return f"PUBLISHING NOW at {now_time} ({now_day}){video_label}"


def update_section(
    section: str,
    status: str,
    summary: str,
    note: str = "",
    upload_meta: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    now_utc_dt = datetime.now(timezone.utc)
    now_iso = now_utc_dt.strftime("%Y-%m-%d %H:%M UTC")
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

    # Always snapshot current buffer counts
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

    # Always attach the latest 5-service quota snapshot
    qt_report = QuotaTracker().get_report()
    data["quotas"] = {
        "summary_line": qt_report["summary_line"],
        "emergency": qt_report["emergency"],
        "alert_line": qt_report["alert_line"],
    }

    _save_status(data)
    return data


def format_discord_message(data: Dict[str, Any], trigger: str = "System") -> str:
    now_ist = (
        datetime.now(IST).strftime("%a, %d %b %Y · %I:%M %p IST").replace(" 0", " ")
    )
    lines = [f"**Islamify Unified Status**  |  Triggered by: `{trigger}`"]
    lines.append(f"Updated: `{data.get('last_updated_utc', 'N/A')}` (`{now_ist}`)")

    sections = data.get("sections", {})
    if sections:
        lines.append("\n**Pipeline Components:**")
        for name in ("gemini", "kaggle", "upload"):
            if name not in sections:
                continue
            s = sections[name]
            note_part = f" — {s['note']}" if s.get("note") else ""
            lines.append(
                f"- **{name.upper()}** [`{s.get('status', 'OK')}`]: {s.get('summary', '')}{note_part} *({s.get('updated_utc', '')})*"
            )
        for name, s in sections.items():
            if name in ("gemini", "kaggle", "upload"):
                continue
            note_part = f" — {s['note']}" if s.get("note") else ""
            lines.append(
                f"- **{name.upper()}** [`{s.get('status', 'OK')}`]: {s.get('summary', '')}{note_part} *({s.get('updated_utc', '')})*"
            )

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
        headers={"Content-Type": "application/json", "User-Agent": "Islamify-Bot"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return 200 <= resp.status < 300


def _collect_upload_meta(args: argparse.Namespace) -> Dict[str, str]:
    meta: Dict[str, str] = {
        "title": args.video_title or "",
        "publish_at": args.publish_at or "",
        "url": args.video_url or "",
        "publish_now": "true" if args.publish_now else "false",
    }

    if args.upload_json and Path(args.upload_json).exists():
        raw = _load_json(Path(args.upload_json), {})
        if isinstance(raw, dict):
            # Support nested list or dict shapes
            record = raw
            for list_key in ("uploads", "results", "videos", "items"):
                if isinstance(raw.get(list_key), list) and raw[list_key]:
                    last_item = raw[list_key][-1]
                    if isinstance(last_item, dict):
                        record = last_item
                    break

            if not meta["title"]:
                for k in ("title", "video_title", "seo_title", "last_uploaded_video"):
                    v = record.get(k)
                    if isinstance(v, str) and v.strip() and v.strip().lower() != "none":
                        meta["title"] = v.strip()
                        break

            if not meta["publish_at"]:
                for k in (
                    "publish_at",
                    "scheduled_at",
                    "publishAt",
                    "schedule_time",
                    "publish_time",
                ):
                    v = record.get(k)
                    if isinstance(v, str) and v.strip():
                        meta["publish_at"] = v.strip()
                        break

            if not meta["url"]:
                for k in ("url", "video_url", "watch_url", "youtube_url"):
                    v = record.get(k)
                    if isinstance(v, str) and v.strip():
                        meta["url"] = v.strip()
                        break

            if not args.publish_now:
                pub_mode = (
                    str(
                        record.get("publish_mode") or record.get("privacy_status") or ""
                    )
                    .strip()
                    .lower()
                )
                if pub_mode in ("now", "immediate", "public", "unlisted"):
                    meta["publish_now"] = "true"

    # Fallback to studio_config.txt / studio.db if still missing
    cfg_kv = _read_studio_config_kv()
    db_info = _read_latest_upload_from_db()

    if not meta["title"]:
        last_vid = cfg_kv.get("LAST_UPLOADED_VIDEO", "")
        if last_vid and last_vid.lower() != "none":
            meta["title"] = last_vid
        elif db_info.get("title"):
            meta["title"] = db_info["title"]

    if not meta["publish_at"]:
        for k in ("PUBLISH_AT", "SCHEDULED_FOR", "NEXT_PUBLISH_AT", "LAST_PUBLISH_AT"):
            if cfg_kv.get(k):
                meta["publish_at"] = cfg_kv[k]
                break
        if not meta["publish_at"] and db_info.get("publish_at"):
            meta["publish_at"] = db_info["publish_at"]

    # If summary explicitly says "scheduled" with a date/time, preserve it if publish_at wasn't given
    if not meta["publish_at"] and args.summary:
        m = re.search(
            r"(\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)",
            args.summary,
        )
        if m:
            meta["publish_at"] = m.group(1)

    return meta


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Update Islamify unified status_report.json and send to Discord."
    )
    parser.add_argument(
        "--section",
        type=str,
        default="",
        help="Section to update (e.g. gemini, kaggle, upload)",
    )
    parser.add_argument(
        "--status", type=str, default="OK", help="Status label (OK, SKIP, ISSUE)"
    )
    parser.add_argument(
        "--summary", type=str, default="", help="Short summary of what happened"
    )
    parser.add_argument(
        "--note", type=str, default="", help="Optional plain-English note"
    )
    parser.add_argument(
        "--trigger",
        type=str,
        default="manual",
        help="Workflow name that triggered the report",
    )
    parser.add_argument(
        "--send",
        action="store_true",
        help="Send formatted status_report.json to Discord",
    )
    parser.add_argument(
        "--from-json",
        type=str,
        default="",
        help="Optional path to gemini_out.json to auto-fill --section gemini",
    )
    parser.add_argument(
        "--upload-json",
        type=str,
        default="",
        help="Optional path to upload result JSON",
    )
    parser.add_argument(
        "--video-title",
        type=str,
        default="",
        help="Video title for easy lookup in YouTube Studio",
    )
    parser.add_argument(
        "--publish-at",
        type=str,
        default="",
        help="Scheduled publish timestamp (ISO or UTC/IST string)",
    )
    parser.add_argument(
        "--video-url", type=str, default="", help="Optional YouTube video URL"
    )
    parser.add_argument(
        "--publish-now",
        action="store_true",
        help="Mark upload as publishing immediately now",
    )
    args = parser.parse_args()

    if args.from_json and Path(args.from_json).exists():
        raw = _load_json(Path(args.from_json), {})
        if isinstance(raw, dict):
            ok = bool(raw.get("ok"))
            status = "OK" if ok else "SKIP"
            summary = (
                f"+{raw.get('added_ideas', 0)} ideas, +{raw.get('added_prompts', 0)} B-roll prompts"
                if ok
                else "No new items added"
            )
            note = str(raw.get("reason", ""))
            data = update_section(args.section or "gemini", status, summary, note)
        else:
            data = update_section(
                args.section or "gemini", "ISSUE", "Unreadable output JSON"
            )
    elif args.section:
        upload_meta = (
            _collect_upload_meta(args) if args.section.lower() == "upload" else None
        )
        data = update_section(
            args.section, args.status, args.summary, args.note, upload_meta=upload_meta
        )
    else:
        data = _load_json(STATUS_FILE, {"last_updated_utc": "N/A", "sections": {}})

    msg = format_discord_message(data, trigger=args.trigger)
    print(msg)
    if args.send:
        send_discord(msg)


if __name__ == "__main__":
    main()
