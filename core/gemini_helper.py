import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from core.quota_tracker import QuotaTracker

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
BROLL_DIR = BASE_DIR / "assets" / "broll"

IDEAS_FILE = DATA_DIR / "video_ideas.json"
BROLL_PROMPTS_FILE = BROLL_DIR / "broll_prompts.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)
BROLL_DIR.mkdir(parents=True, exist_ok=True)

# Buffer kept ahead of time so temporary Gemini server spikes never stall Kaggle
MAX_STORED_IDEAS = 40
MAX_STORED_PROMPTS = 24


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
        return (
            "Don't worry—Gemini servers are temporarily spiked/overloaded right now (HTTP 503). "
            "This is NOT an issue in your code or keys. Your saved queue stays untouched and ready for Kaggle."
        )
    if code == 429:
        return (
            "Don't worry—Gemini's rate limit was hit temporarily (HTTP 429). "
            "Not a code bug. The pipeline will safely use your saved buffer and retry on the next run."
        )
    if code in (500, 502, 504):
        return (
            f"Don't worry—Google's Gemini server hit a temporary hiccup (HTTP {code}). "
            "This is NOT an issue in your code. Your saved entries remain ready to use."
        )
    if code in (401, 403):
        return (
            f"Gemini rejected the API key (HTTP {code}). "
            "Check that GEMINI_API_KEY in GitHub Secrets matches a valid, active key."
        )
    if code == 404:
        return (
            "Gemini model endpoint was not found (HTTP 404). "
            "The model name may have been retired or renamed."
        )
    if "timed out" in raw_detail.lower():
        return (
            "Don't worry—the connection to Gemini timed out because servers are slow right now. "
            "Not an issue in your code; saved entries remain untouched."
        )
    return f"Temporary Gemini issue ({raw_detail}). Saved entries remain untouched."


def generate_batch_ideas_and_broll_prompts(
    model: str = "gemini-3.5-flash-lite",
) -> Dict[str, Any]:
    """Makes ONE Gemini API call per workflow run (with retry) and always returns quota_summary."""
    qt = QuotaTracker()
    quota_summary = qt.get_report()["summary_line"]

    api_key = _load_env_key("GEMINI_API_KEY")
    if not api_key:
        return {
            "ok": False,
            "reason": "GEMINI_API_KEY is not set in GitHub Secrets or local .env.",
            "quota_summary": quota_summary,
        }

    if not qt.can_call_gemini():
        return {
            "ok": False,
            "reason": (
                "Don't worry—Gemini reached your 75% daily safety cap, so this call was skipped "
                "to protect your free tier. Your saved entries will be used instead."
            ),
            "quota_summary": quota_summary,
        }

    existing_ideas = _load_json_list(IDEAS_FILE)
    existing_prompts = _load_json_list(BROLL_PROMPTS_FILE)

    avoid_themes = [str(i.get("theme", "")).strip() for i in existing_ideas if i.get("theme")][-15:]
    avoid_scenes = [str(p.get("name", "")).strip() for p in existing_prompts if p.get("name")][-15:]

    prompt_text = (
        "You are planning calm, serene Islamic YouTube Shorts content for @islamify-ai. "
        "Return ONLY valid JSON with two keys:\n"
        '1. "video_ideas": array of 2 objects, each with "theme" (short string), "surah_hint" (e.g. "Surah Ad-Duha 93"), and "intro_hook" (one calm reflective sentence).\n'
        '2. "broll_prompts": array of 2 objects for AI vertical 9:16 ambient video backgrounds (NO text, NO people, NO faces, slow motion only), each with "name" (short snake_case filename without extension) and "prompt" (detailed peaceful scene description).\n'
        f"Avoid repeating or closely resembling these existing themes: {', '.join(avoid_themes) if avoid_themes else 'none'}.\n"
        f"Avoid repeating or closely resembling these existing B-roll scenes: {', '.join(avoid_scenes) if avoid_scenes else 'none'}.\n"
        "Pick visually distinct settings (e.g., mosque arches, olive trees, misty mountains, flowing creek, candlelight, courtyard fountain, rain on leaves, crescent moon clouds).\n"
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
            last_reason = _friendly_error_message(exc.code, f"HTTP Error {exc.code}: {exc.reason}")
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
            "reason": last_reason or "Unknown temporary Gemini issue. Saved entries remain untouched.",
            "quota_summary": qt.get_report()["summary_line"],
        }

    try:
        parts = raw["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
        parsed = json.loads(text)
    except Exception as exc:
        return {
            "ok": False,
            "reason": (
                f"Gemini returned an incomplete response this time ({exc}). "
                "Your saved queue is untouched and it will retry on the next run."
            ),
            "quota_summary": qt.get_report()["summary_line"],
        }

    now_iso = datetime.now(timezone.utc).isoformat()

    added_ideas = 0
    for item in parsed.get("video_ideas", []):
        if isinstance(item, dict) and item.get("intro_hook"):
            existing_ideas.append({**item, "created_utc": now_iso})
            added_ideas += 1
    if len(existing_ideas) > MAX_STORED_IDEAS:
        existing_ideas = existing_ideas[-MAX_STORED_IDEAS:]
    _save_json_list(IDEAS_FILE, existing_ideas)

    existing_names = {str(p.get("name", "")).lower() for p in existing_prompts}
    added_prompts = 0
    for item in parsed.get("broll_prompts", []):
        if not isinstance(item, dict) or not item.get("prompt"):
            continue
        safe_name = re.sub(r"[^a-z0-9_]+", "_", str(item.get("name", "")).lower()).strip("_")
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
    if len(existing_prompts) > MAX_STORED_PROMPTS:
        existing_prompts = existing_prompts[-MAX_STORED_PROMPTS:]
    _save_json_list(BROLL_PROMPTS_FILE, existing_prompts)

    return {
        "ok": True,
        "added_ideas": added_ideas,
        "added_prompts": added_prompts,
        "quota_summary": qt.get_report()["summary_line"],
    }


if __name__ == "__main__":
    print(json.dumps(generate_batch_ideas_and_broll_prompts(), indent=2))
