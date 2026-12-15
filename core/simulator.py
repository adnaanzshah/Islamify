import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"
DATA_DIR = BASE_DIR / "data"
FIXTURES_FILE = DATA_DIR / "simulator_fixtures.json"
OUTPUT_DIR = BASE_DIR / "outputs"
BROLL_DIR = BASE_DIR / "assets" / "broll"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _read_env_value(key: str, default: str = "") -> str:
    """Read key from process environment first, then local .env file."""
    val = os.environ.get(key, "").strip()
    if val:
        return val
    if ENV_FILE.exists():
        for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key:
                return v.strip().strip('"').strip("'")
    return default


def _load_fixtures() -> Dict[str, Any]:
    """Load all simulated payloads from data/simulator_fixtures.json (no hardcoded fake prompts)."""
    if not FIXTURES_FILE.exists():
        raise FileNotFoundError(
            f"Missing simulator fixtures file: {FIXTURES_FILE}. "
            "Create data/simulator_fixtures.json before running in simulator mode."
        )
    return json.loads(FIXTURES_FILE.read_text(encoding="utf-8"))


def is_real_api_enabled() -> bool:
    """
    Master switch:
      USE_REAL_APIS=true  -> hit real external APIs using GitHub Secrets / .env
      USE_REAL_APIS=false -> route through IslamifySimulator (no external calls)
    """
    raw = _read_env_value("USE_REAL_APIS", "false").lower()
    return raw in ("true", "1", "yes", "on")


def is_external_broll_enabled() -> bool:
    """
    Local-first B-roll toggle:
      ENABLE_EXTERNAL_BROLL=false -> stay in native sprite/backdrop mode (no Kaggle/B-roll)
      ENABLE_EXTERNAL_BROLL=true  -> allow external B-roll clips when video_mode='broll'
    """
    raw = _read_env_value("ENABLE_EXTERNAL_BROLL", "false").lower()
    return raw in ("true", "1", "yes", "on")


def get_sample_video_path() -> Path:
    """Return a pre-uploaded sample MP4 for simulator video outputs."""
    configured = _read_env_value(
        "SIMULATOR_SAMPLE_VIDEO", "assets/broll/desert_dawn.mp4"
    )
    candidate = BASE_DIR / configured
    if candidate.exists() and candidate.stat().st_size > 0:
        return candidate
    if BROLL_DIR.exists():
        mp4s = sorted(
            p for p in BROLL_DIR.glob("*.mp4") if p.is_file() and p.stat().st_size > 0
        )
        if mp4s:
            return mp4s[0]
    fallback = OUTPUT_DIR / "simulator_sample.mp4"
    if not fallback.exists():
        fallback.write_bytes(b"SIMULATOR_DUMMY_MP4_PLACEHOLDER")
    return fallback


class IslamifySimulator:
    """
    Drop-in local simulator for all GitHub-Secret-backed integrations.
    All fake payloads are loaded strictly from data/simulator_fixtures.json.
    """

    def __init__(self, label: str = "SIMULATOR") -> None:
        self.label = label
        self.sample_video = get_sample_video_path()
        self.fixtures = _load_fixtures()
        self.events: List[Dict[str, Any]] = []

    def _log(self, service: str, action: str, details: Dict[str, Any]) -> None:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        entry = {
            "ts": ts,
            "service": service,
            "action": action,
            "details": details,
        }
        self.events.append(entry)
        print(f"\n[{self.label} | {service}] {action} ({ts})")
        for k, v in details.items():
            val_str = str(v)
            if len(val_str) > 220:
                val_str = val_str[:217] + "..."
            print(f"  - {k}: {val_str}")

    def check_secrets_presence(self) -> Dict[str, str]:
        """Inspect which GitHub Secrets / .env keys are present (masked)."""
        keys = [
            "DISCORD_WEBHOOK_URL",
            "GEMINI_API_KEY",
            "KAGGLE_API_TOKEN",
            "YT_CLIENT_SECRET_JSON",
            "YT_TOKEN_JSON",
        ]
        report: Dict[str, str] = {}
        for k in keys:
            raw = _read_env_value(k, "")
            if not raw or raw.startswith("YOUR_"):
                report[k] = "PLACEHOLDER / NOT SET (safe for simulator)"
            else:
                report[k] = f"SET (len={len(raw)})"
        self._log("SECRETS_CHECK", "Inspected local .env / GitHub Secrets", report)
        return report

    def send_discord(self, message: str, trigger: str = "Simulator") -> Dict[str, Any]:
        """Simulate Discord webhook notification in terminal."""
        self._log(
            "DISCORD",
            f"Intercepted webhook POST (trigger={trigger})",
            {
                "secret_key": "DISCORD_WEBHOOK_URL",
                "status_simulated": "204 No Content",
                "message_preview": message.replace("\n", " | "),
            },
        )
        print("  --- DISCORD MESSAGE BODY (LOCAL) ---")
        print(message)
        print("  ------------------------------------")
        return {"ok": True, "simulated": True, "status": 204}

    def generate_gemini_ideas(
        self, model: str = "gemini-3.5-flash-lite"
    ) -> Dict[str, Any]:
        """Simulate Gemini API idea & B-roll prompt generation from fixtures JSON."""
        gem_cfg = self.fixtures.get("gemini", {})
        ideas = gem_cfg.get("video_ideas", [])
        prompts = gem_cfg.get("broll_prompts", [])
        fake_response = {
            "ok": True,
            "simulated": True,
            "model": model,
            "added_ideas": len(ideas),
            "added_prompts": len(prompts),
            "quota_summary": "SIMULATOR (0 real Gemini calls used)",
            "video_ideas": ideas,
            "broll_prompts": prompts,
        }
        self._log(
            "GEMINI",
            "Intercepted generateContent POST",
            {
                "secret_key": "GEMINI_API_KEY",
                "model": model,
                "fixtures_file": str(FIXTURES_FILE.relative_to(BASE_DIR)),
                "added_ideas": fake_response["added_ideas"],
                "added_prompts": fake_response["added_prompts"],
            },
        )
        return fake_response

    def trigger_kaggle_broll(self, prompt_name: Optional[str] = None) -> Dict[str, Any]:
        """Simulate Kaggle GPU push by reusing a local pre-uploaded MP4."""
        p_name = prompt_name or self.fixtures.get("kaggle", {}).get(
            "default_prompt_name", "sample"
        )
        out_path = OUTPUT_DIR / f"sim_kaggle_{p_name}.mp4"
        if self.sample_video.exists() and self.sample_video != out_path:
            shutil.copy2(self.sample_video, out_path)
        self._log(
            "KAGGLE_GPU",
            "Intercepted kaggle kernels push -p kaggle_worker",
            {
                "secret_key": "KAGGLE_API_TOKEN",
                "reused_sample_video": str(self.sample_video.relative_to(BASE_DIR))
                if self.sample_video.is_relative_to(BASE_DIR)
                else str(self.sample_video),
                "simulated_output": str(out_path.relative_to(BASE_DIR)),
            },
        )
        return {"ok": True, "simulated": True, "video_path": str(out_path)}

    def upload_youtube_video(
        self,
        video_path: Path,
        title: str,
        description: str = "",
        tags: Optional[List[str]] = None,
        mode: str = "schedule",
        publish_at_ist: Optional[datetime] = None,
        playlist_title: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Simulate YouTube Data API v3 resumable upload & scheduling."""
        fake_id = f"SIM_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
        publish_str = (
            publish_at_ist.strftime("%d/%m/%Y %I:%M %p IST")
            if publish_at_ist is not None
            else f"mode={mode}"
        )
        self._log(
            "YOUTUBE_UPLOAD",
            "Intercepted videos().insert()",
            {
                "secrets_used": "YT_CLIENT_SECRET_JSON + YT_TOKEN_JSON",
                "simulated_video_id": fake_id,
                "title": title,
                "mode": mode,
                "scheduled_for": publish_str,
                "playlist": playlist_title or "None",
                "tags_count": len(tags or []),
                "source_file": str(video_path),
            },
        )
        return {
            "ok": True,
            "simulated": True,
            "video_id": fake_id,
            "title": title,
            "url": f"https://youtu.be/{fake_id}",
            "publish_at": publish_str,
        }

    def audit_youtube_video(self, video_id: str) -> Dict[str, Any]:
        """Simulate YouTube Content ID / status audit check."""
        self._log(
            "YOUTUBE_AUDIT",
            "Intercepted videos().list(part='status,contentDetails')",
            {
                "video_id": video_id,
                "flagged": False,
                "status": "clean (simulated)",
            },
        )
        return {
            "ok": True,
            "simulated": True,
            "video_id": video_id,
            "flagged": False,
            "reasons": [],
        }


def run_self_test() -> None:
    print("=" * 72)
    print(
        f"ISLAMIFY SIMULATOR | USE_REAL_APIS={is_real_api_enabled()} | "
        f"ENABLE_EXTERNAL_BROLL={is_external_broll_enabled()}"
    )
    print("=" * 72)
    sim = IslamifySimulator()
    sim.check_secrets_presence()
    sim.generate_gemini_ideas()
    sim.trigger_kaggle_broll()
    yt_fx = sim.fixtures.get("youtube", {})
    upload_res = sim.upload_youtube_video(
        video_path=sim.sample_video,
        title=yt_fx.get("default_title", "Simulated Upload #Shorts"),
        description=yt_fx.get("default_description", ""),
        tags=yt_fx.get("default_tags", []),
        mode="schedule",
        publish_at_ist=datetime.now(timezone.utc),
        playlist_title=yt_fx.get("default_playlist", "Islamify"),
    )
    sim.audit_youtube_video(upload_res["video_id"])
    sim.send_discord(
        f"[SIMULATOR] Uploaded & scheduled: {upload_res['title']} ({upload_res['url']})",
        trigger="core.simulator self-test",
    )
    print(
        f"\n[SIMULATOR DONE] Intercepted {len(sim.events)} event(s). Zero external API calls made."
    )


if __name__ == "__main__":
    run_self_test()
    sys.exit(0)
