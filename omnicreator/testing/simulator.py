"""[Block (1) Start : Imports, Paths & Reusable SimulatorUtils]"""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any, Dict, List, Optional

BASE_DIR = Path(os.environ.get("OMNICREATOR_WORKSPACE", os.getcwd())).resolve()
ENV_FILE = BASE_DIR / ".env"
DATA_DIR = BASE_DIR / "data"
FIXTURES_FILE = DATA_DIR / "simulator_fixtures.json"
OUTPUT_DIR = BASE_DIR / "outputs"
BROLL_DIR = BASE_DIR / "assets" / "broll"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)


class SimulatorUtils:
    """Reusable environment, flag, fixture, and sample-asset helpers for OmniCreator."""

    @staticmethod
    def read_env_value(key: str, default: str = "", env_file: Path = ENV_FILE) -> str:
        """[Entry: key, default, env_file | Exit: resolved env string]"""
        val = os.environ.get(key, "").strip()
        if val:
            return val
        if env_file.exists():
            for raw_line in env_file.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == key:
                    return v.strip().strip('"').strip("'")
        return default

    @staticmethod
    def load_fixtures(fixtures_file: Path = FIXTURES_FILE) -> Dict[str, Any]:
        """[Entry: fixtures_file | Exit: parsed JSON fixture dict]"""
        if not fixtures_file.exists():
            raise FileNotFoundError(
                f"Missing simulator fixtures file: {fixtures_file}. "
                "Create data/simulator_fixtures.json before running in simulator mode."
            )
        return json.loads(fixtures_file.read_text(encoding="utf-8"))

    @classmethod
    def is_real_api_enabled(cls) -> bool:
        """Master switch: USE_REAL_APIS=true hits live APIs; false routes to simulator."""
        return cls.read_env_value("USE_REAL_APIS", "false").lower() in (
            "true",
            "1",
            "yes",
            "on",
        )

    @classmethod
    def is_external_broll_enabled(cls) -> bool:
        """Local-first B-roll toggle: ENABLE_EXTERNAL_BROLL=true allows external clips."""
        return cls.read_env_value("ENABLE_EXTERNAL_BROLL", "false").lower() in (
            "true",
            "1",
            "yes",
            "on",
        )

    @classmethod
    def get_sample_video_path(
        cls,
        base_dir: Path = BASE_DIR,
        broll_dir: Path = BROLL_DIR,
        output_dir: Path = OUTPUT_DIR,
    ) -> Path:
        """[Entry: base_dir, broll_dir, output_dir | Exit: valid sample MP4 Path]"""
        configured = cls.read_env_value("SIMULATOR_SAMPLE_VIDEO", "")
        if configured:
            candidate = base_dir / configured
            if candidate.exists() and candidate.stat().st_size > 0:
                return candidate
        if broll_dir.exists():
            mp4s = sorted(
                p
                for p in broll_dir.glob("*.mp4")
                if p.is_file() and p.stat().st_size > 0
            )
            if mp4s:
                return mp4s[0]
        fallback = output_dir / "simulator_sample.mp4"
        if not fallback.exists():
            fallback.write_bytes(b"SIMULATOR_DUMMY_MP4_PLACEHOLDER")
        return fallback


def is_real_api_enabled() -> bool:
    return SimulatorUtils.is_real_api_enabled()


def is_external_broll_enabled() -> bool:
    return SimulatorUtils.is_external_broll_enabled()


def get_sample_video_path() -> Path:
    return SimulatorUtils.get_sample_video_path()


""" [Block (1) End : Imports, Paths & Reusable SimulatorUtils]"""


""" [Block (2) Start : IslamifySimulator Primary Class & Entry/Exit]"""


class IslamifySimulator:
    """Drop-in local simulator for all GitHub-Secret-backed integrations."""

    def __init__(self, label: str = "SIMULATOR") -> None:
        self.label = label
        self.sample_video = SimulatorUtils.get_sample_video_path()
        self.fixtures = SimulatorUtils.load_fixtures()
        self.events: List[Dict[str, Any]] = []

    def entry_point(self, action: str = "self_test", **payload: Any) -> Dict[str, Any]:
        """Standardized input gate (select *)."""
        if action == "secrets":
            return self.exit_point(report=self.check_secrets_presence(), **payload)
        if action == "discord":
            res = self.send_discord(
                str(payload.get("message", "")),
                trigger=str(payload.get("trigger", "Simulator")),
            )
            return self.exit_point(**res, **payload)
        if action == "gemini":
            res = self.generate_gemini_ideas(
                model=str(payload.get("model", "gemini-3.5-flash-lite"))
            )
            return self.exit_point(**res, **payload)
        if action == "kaggle":
            res = self.trigger_kaggle_broll(prompt_name=payload.get("prompt_name"))
            return self.exit_point(**res, **payload)
        if action == "upload":
            res = self.upload_youtube_video(**payload)
            return self.exit_point(**res, **payload)
        if action == "audit":
            res = self.audit_youtube_video(str(payload.get("video_id", "")))
            return self.exit_point(**res, **payload)
        run_self_test()
        return self.exit_point(events=list(self.events), **payload)

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        """Standardized output gate (select *)."""
        return {
            "source": "omnicreator.testing.simulator",
            "status": status,
            **payload,
        }

    def _log(self, service: str, action: str, details: Dict[str, Any]) -> None:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        entry = {"ts": ts, "service": service, "action": action, "details": details}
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
            raw = SimulatorUtils.read_env_value(k, "")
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
                "fixtures_file": str(FIXTURES_FILE.relative_to(BASE_DIR))
                if FIXTURES_FILE.is_relative_to(BASE_DIR)
                else str(FIXTURES_FILE),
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
                "simulated_output": str(out_path.relative_to(BASE_DIR))
                if out_path.is_relative_to(BASE_DIR)
                else str(out_path),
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
        **extra: Any,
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
            {"video_id": video_id, "flagged": False, "status": "clean (simulated)"},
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
        f"OMNICREATOR SIMULATOR | USE_REAL_APIS={is_real_api_enabled()} | "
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
        playlist_title=yt_fx.get("default_playlist", "Channel"),
    )
    sim.audit_youtube_video(upload_res["video_id"])
    sim.send_discord(
        f"[SIMULATOR] Uploaded & scheduled: {upload_res['title']} ({upload_res['url']})",
        trigger="omnicreator.testing.simulator self-test",
    )
    print(
        f"\n[SIMULATOR DONE] Intercepted {len(sim.events)} event(s). Zero external API calls made."
    )


if __name__ == "__main__":
    run_self_test()
    sys.exit(0)


""" [Block (2) End : IslamifySimulator Primary Class & Entry/Exit]"""
