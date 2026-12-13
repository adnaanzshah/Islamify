import argparse
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from core.quota_tracker import QuotaTracker

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
BROLL_DIR = BASE_DIR / "assets" / "broll"

STATUS_FILE = DATA_DIR / "status_report.json"
IDEAS_FILE = DATA_DIR / "video_ideas.json"
PROMPTS_FILE = BROLL_DIR / "broll_prompts.json"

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


def update_section(section: str, status: str, summary: str, note: str = "") -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    data = _load_json(STATUS_FILE, {"last_updated_utc": now_iso, "sections": {}})
    if not isinstance(data, dict):
        data = {"last_updated_utc": now_iso, "sections": {}}
    sections = data.setdefault("sections", {})

    sections[section] = {
        "status": status.upper(),
        "summary": summary.strip(),
        "note": note.strip(),
        "updated_utc": now_iso,
    }
    data["last_updated_utc"] = now_iso

    # Always snapshot current buffer counts
    ideas = _load_json(IDEAS_FILE, [])
    prompts = _load_json(PROMPTS_FILE, [])
    pending_prompts = [str(p.get("name", "")) for p in prompts if isinstance(p, dict) and not p.get("used")]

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
    lines = [f"**Islamify Unified Status**  |  Triggered by: `{trigger}`"]
    lines.append(f"Updated: `{data.get('last_updated_utc', 'N/A')}`")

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
        # Include any extra custom sections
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Update Islamify unified status_report.json and send to Discord.")
    parser.add_argument("--section", type=str, default="", help="Section to update (e.g. gemini, kaggle, upload)")
    parser.add_argument("--status", type=str, default="OK", help="Status label (OK, SKIP, ISSUE)")
    parser.add_argument("--summary", type=str, default="", help="Short summary of what happened")
    parser.add_argument("--note", type=str, default="", help="Optional plain-English note")
    parser.add_argument("--trigger", type=str, default="manual", help="Workflow name that triggered the report")
    parser.add_argument("--send", action="store_true", help="Send formatted status_report.json to Discord")
    parser.add_argument("--from-json", type=str, default="", help="Optional path to gemini_out.json to auto-fill --section gemini")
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
            data = update_section(args.section or "gemini", "ISSUE", "Unreadable output JSON")
    elif args.section:
        data = update_section(args.section, args.status, args.summary, args.note)
    else:
        data = _load_json(STATUS_FILE, {"last_updated_utc": "N/A", "sections": {}})

    msg = format_discord_message(data, trigger=args.trigger)
    print(msg)
    if args.send:
        send_discord(msg)


if __name__ == "__main__":
    main()
