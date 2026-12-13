import json
import os
import re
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

MAX_STORED_IDEAS = 30
MAX_STORED_PROMPTS = 18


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


def generate_batch_ideas_and_broll_prompts(
    model: str = "gemini-3.5-flash-lite",
) -> Dict[str, Any]:
    """Makes ONE Gemini API call per workflow run to generate future video ideas and Kaggle B-roll prompts."""
    api_key = _load_env_key("GEMINI_API_KEY")
    if not api_key:
        return {"ok": False, "reason": "GEMINI_API_KEY not set in environment or .env"}

    qt = QuotaTracker()
    if not qt.can_call_gemini():
        return {
            "ok": False,
            "reason": "Gemini API reached 75% soft cap today; skipping call.",
        }

    prompt_text = (
        "You are planning calm, serene Islamic YouTube Shorts content for @islamify-ai. "
        "Return ONLY valid JSON with two keys:\n"
        '1. "video_ideas": array of 2 objects, each with "theme" (short string), "surah_hint" (e.g. "Surah Ad-Duha 93"), and "intro_hook" (one calm reflective sentence).\n'
        '2. "broll_prompts": array of 2 objects for AI vertical 9:16 ambient video backgrounds (NO text, NO people, NO faces, slow motion only), each with "name" (short snake_case filename without extension) and "prompt" (detailed peaceful scene description).\n'
        "Do not include markdown code fences."
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {
            "temperature": 0.7,
            "responseMimeType": "application/json",
            "maxOutputTokens": 1024,
        },
    }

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
    except Exception as exc:
        return {"ok": False, "reason": f"Gemini API error: {exc}"}

    try:
        parts = raw["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
        text = re.sub(
            r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL
        ).strip()
        parsed = json.loads(text)
    except Exception as exc:
        return {"ok": False, "reason": f"Failed to parse Gemini JSON: {exc}"}

    now_iso = datetime.now(timezone.utc).isoformat()

    ideas = _load_json_list(IDEAS_FILE)
    added_ideas = 0
    for item in parsed.get("video_ideas", []):
        if isinstance(item, dict) and item.get("intro_hook"):
            ideas.append({**item, "created_utc": now_iso})
            added_ideas += 1
    if len(ideas) > MAX_STORED_IDEAS:
        ideas = ideas[-MAX_STORED_IDEAS:]
    _save_json_list(IDEAS_FILE, ideas)

    prompts = _load_json_list(BROLL_PROMPTS_FILE)
    existing_names = {str(p.get("name", "")).lower() for p in prompts}
    added_prompts = 0
    for item in parsed.get("broll_prompts", []):
        if not isinstance(item, dict) or not item.get("prompt"):
            continue
        safe_name = re.sub(
            r"[^a-z0-9_]+", "_", str(item.get("name", "")).lower()
        ).strip("_")
        if not safe_name or safe_name in existing_names:
            continue
        prompts.append(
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
    if len(prompts) > MAX_STORED_PROMPTS:
        prompts = prompts[-MAX_STORED_PROMPTS:]
    _save_json_list(BROLL_PROMPTS_FILE, prompts)

    return {
        "ok": True,
        "added_ideas": added_ideas,
        "added_prompts": added_prompts,
        "quota_summary": qt.get_report()["summary_line"],
    }


if __name__ == "__main__":
    print(json.dumps(generate_batch_ideas_and_broll_prompts(), indent=2))
