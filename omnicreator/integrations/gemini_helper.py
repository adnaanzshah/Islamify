"""[Block (1) Start : Imports, Config & Mode Flag]"""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import time
from typing import Any, Dict, List
import urllib.error
import urllib.request

from omnicreator.core.quota_tracker import QuotaTracker

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
BROLL_DIR = BASE_DIR / "assets" / "broll"

IDEAS_FILE = DATA_DIR / "video_ideas.json"
BROLL_PROMPTS_FILE = BROLL_DIR / "broll_prompts.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)
BROLL_DIR.mkdir(parents=True, exist_ok=True)

MAX_STORED_IDEAS = 40
MAX_STORED_PROMPTS = 24

# Toggle between "default" (current OmniCreator workflow) and "new" (upcoming custom project hook)
GEMINI_MODE = os.environ.get("GEMINI_MODE", "default").strip().lower()
""" [Block (1) End : Imports, Config & Mode Flag]"""


""" [Block (2) Start : Helpers & Error Messages]"""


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


def _load_json_list(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_json_list(path: Path, data: List[Dict[str, Any]]) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _friendly_error_message(code: int = 0, raw_detail: str = "") -> str:
    if code == 503:
        return "Gemini servers are temporarily overloaded (HTTP 503). Saved queue stays untouched."
    if code == 429:
        return "Gemini rate limit hit temporarily (HTTP 429). Pipeline will use saved buffer."
    if code in (500, 502, 504):
        return (
            f"Temporary Gemini server issue (HTTP {code}). Saved entries remain ready."
        )
    if code in (401, 403):
        return f"Gemini rejected API key (HTTP {code}). Check GEMINI_API_KEY secret."
    if code == 404:
        return "Gemini model endpoint not found (HTTP 404)."
    if "timed out" in raw_detail.lower():
        return "Gemini request timed out. Saved entries remain untouched."
    return f"Temporary Gemini issue ({raw_detail}). Saved entries remain untouched."


""" [Block (2) End : Helpers & Error Messages]"""


""" [Block (3) Start : Mode Router, Batch Generator & Entry/Exit]"""


def _run_new_mode(**payload: Any) -> Dict[str, Any]:
    """Placeholder for the upcoming secondary Gemini workflow (set GEMINI_MODE=new)."""
    pass
    return {
        "ok": True,
        "mode": "new",
        "note": "GEMINI_MODE=new hook ready (no-op pass).",
    }


def generate_batch_ideas_and_broll_prompts(
    model: str = "gemini-3.5-flash-lite",
    mode: str = "",
) -> Dict[str, Any]:
    active_mode = (mode or GEMINI_MODE or "default").strip().lower()
    if active_mode == "new":
        return _run_new_mode(model=model)

    qt = QuotaTracker()
    quota_summary = qt.get_report()["summary_line"]
    api_key = _load_env_key("GEMINI_API_KEY")
    if not api_key:
        return {
            "ok": False,
            "reason": "GEMINI_API_KEY not set.",
            "quota_summary": quota_summary,
        }
    if not qt.can_call_gemini():
        return {
            "ok": False,
            "reason": "Gemini reached 75% daily safety cap.",
            "quota_summary": quota_summary,
        }

    existing_ideas = _load_json_list(IDEAS_FILE)
    existing_prompts = _load_json_list(BROLL_PROMPTS_FILE)
    avoid_themes = [
        str(i.get("theme", "")).strip() for i in existing_ideas if i.get("theme")
    ][-15:]
    avoid_scenes = [
        str(p.get("name", "")).strip() for p in existing_prompts if p.get("name")
    ][-15:]

    prompt_text = (
        "You are planning calm, serene Islamic YouTube Shorts content. "
        "Return ONLY valid JSON with two keys:\n"
        '1. "video_ideas": array of 2 objects with "theme", "surah_hint", and "intro_hook".\n'
        '2. "broll_prompts": array of 2 objects for AI vertical 9:16 ambient video backgrounds (NO text, NO people, NO faces, slow motion only), each with "name" and "prompt".\n'
        f"Avoid repeating themes: {', '.join(avoid_themes) if avoid_themes else 'none'}.\n"
        f"Avoid repeating scenes: {', '.join(avoid_scenes) if avoid_scenes else 'none'}.\n"
        "Do not include markdown code fences."
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {
            "temperature": 0.85,
            "responseMimeType": "application/json",
            "maxOutputTokens": 1024,
        },
    }

    raw = None
    last_reason = ""
    for attempt in range(3):
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            qt.add_gemini_requests(1)
            break
        except urllib.error.HTTPError as exc:
            last_reason = _friendly_error_message(
                exc.code, f"HTTP Error {exc.code}: {exc.reason}"
            )
            if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            return {
                "ok": False,
                "reason": last_reason,
                "quota_summary": qt.get_report()["summary_line"],
            }
        except Exception as exc:
            last_reason = _friendly_error_message(0, str(exc))
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            return {
                "ok": False,
                "reason": last_reason,
                "quota_summary": qt.get_report()["summary_line"],
            }

    if raw is None:
        return {
            "ok": False,
            "reason": last_reason or "Temporary Gemini issue.",
            "quota_summary": qt.get_report()["summary_line"],
        }

    try:
        parts = raw["candidates"][0]["content"]["parts"]
        text = re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            "".join(p.get("text", "") for p in parts).strip(),
            flags=re.IGNORECASE | re.DOTALL,
        ).strip()
        parsed = json.loads(text)
    except Exception as exc:
        return {
            "ok": False,
            "reason": f"Incomplete Gemini response ({exc}).",
            "quota_summary": qt.get_report()["summary_line"],
        }

    now_iso = datetime.now(timezone.utc).isoformat()
    added_ideas = 0
    for item in parsed.get("video_ideas", []):
        if isinstance(item, dict) and item.get("intro_hook"):
            existing_ideas.append({**item, "created_utc": now_iso})
            added_ideas += 1
    _save_json_list(IDEAS_FILE, existing_ideas[-MAX_STORED_IDEAS:])

    existing_names = {str(p.get("name", "")).lower() for p in existing_prompts}
    added_prompts = 0
    for item in parsed.get("broll_prompts", []):
        if not isinstance(item, dict) or not item.get("prompt"):
            continue
        safe_name = re.sub(
            r"[^a-z0-9_]+", "_", str(item.get("name", "")).lower()
        ).strip("_")
        if not safe_name or safe_name in existing_names:
            continue
        existing_prompts.append(
            {
                "name": safe_name,
                "prompt": str(item["prompt"]).strip(),
                "source": "gemini",
                "used": False,
                "created_utc": now_iso,
            }
        )
        existing_names.add(safe_name)
        added_prompts += 1
    _save_json_list(BROLL_PROMPTS_FILE, existing_prompts[-MAX_STORED_PROMPTS:])

    return {
        "ok": True,
        "mode": active_mode,
        "added_ideas": added_ideas,
        "added_prompts": added_prompts,
        "quota_summary": qt.get_report()["summary_line"],
    }


def entry_point(**payload: Any) -> Dict[str, Any]:
    res = generate_batch_ideas_and_broll_prompts(
        model=str(payload.get("model", "gemini-3.5-flash-lite")),
        mode=str(payload.get("mode", "")),
    )
    return exit_point(**res)


def exit_point(status: str = "ok", **payload: Any) -> Dict[str, Any]:
    return {
        "source": "omnicreator.integrations.gemini_helper",
        "status": status,
        **payload,
    }


if __name__ == "__main__":
    print(json.dumps(generate_batch_ideas_and_broll_prompts(), indent=2))
""" [Block (3) End : Mode Router, Batch Generator & Entry/Exit]"""
