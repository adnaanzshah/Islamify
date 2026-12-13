from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent
SPRITE_DIR = BASE_DIR / "assets" / "sprites"
OUTPUT_DIR = BASE_DIR / "outputs"


class LocalStudioAssistant:
    """Fast local Q&A assistant inspecting live Islamify Studio state & files."""

    def __init__(self, studio_ref: Any, rl_manager: Any) -> None:
        self.studio = studio_ref
        self.rl_manager = rl_manager

    def answer(self, question: str) -> Dict[str, Any]:
        q = question.strip().lower()
        cached = self.studio.sync_bot.get_cached_state()
        videos: List[Dict[str, Any]] = cached.get("videos", [])
        stats = cached.get("stats", {})

        scheduled = [v for v in videos if v.get("is_scheduled")]
        public_vids = [
            v
            for v in videos
            if v.get("privacy") == "public" and not v.get("is_scheduled")
        ]

        # 1. Sprites / graphics inventory
        if "sprite" in q or "graphic" in q or "asset" in q:
            if not SPRITE_DIR.exists():
                return {
                    "reply": "The assets/sprites folder does not exist yet. It will be created on your first video render."
                }
            files = sorted([p.name for p in SPRITE_DIR.iterdir() if p.is_file()])
            if not files:
                return {
                    "reply": "0 sprites cached right now in assets/sprites/. Render a Short or Video to generate your backdrop & particle sprites automatically."
                }
            return {
                "reply": f"We have {len(files)} cached sprite(s) in assets/sprites/: "
                + ", ".join(files)
            }

        # 2. Scheduled / published video counts
        if any(
            k in q for k in ("schedule", "publish", "live", "how many video", "count")
        ):
            next_up = cached.get("next_up")
            next_txt = (
                f" Next up: '{next_up['title']}' at {next_up.get('publish_at', '--').replace('T', ' ').replace('Z', ' UTC')}."
                if next_up
                else " No upcoming scheduled video in heap."
            )
            return {
                "reply": (
                    f"Channel stats: {stats.get('videos', 0)} total public videos, "
                    f"{len(public_vids)} public in recent sync, and {len(scheduled)} scheduled videos."
                    f"{next_txt}"
                )
            }

        # 3. Local renders in outputs/
        if "render" in q or "output" in q or "local file" in q:
            files = (
                [p.name for p in OUTPUT_DIR.iterdir() if p.is_file()]
                if OUTPUT_DIR.exists()
                else []
            )
            return {
                "reply": f"There are {len(files)} local file(s) in outputs/."
                + (f" Latest: {', '.join(files[:5])}" if files else "")
            }

        # 4. RL weekly / golden model status
        if "model" in q or "golden" in q or "reinforce" in q or "rl" in q:
            st = self.rl_manager.status()
            w = st["weekly"]
            g = st["golden"]
            return {
                "reply": (
                    f"Weekly Model avg views: {w.get('avg_views', 0)} (updated {w.get('updated_utc', 'N/A')}). "
                    f"Golden Backup avg views: {g.get('avg_views', 0)}. "
                    f"Best pattern: '{g.get('best_pattern', '')}'."
                )
            }

        # 5. Project file structure / contents
        if "file" in q or "structure" in q or "folder" in q:
            py_files = sorted(
                str(p.relative_to(BASE_DIR))
                for p in BASE_DIR.rglob("*.py")
                if ".venv" not in str(p)
            )
            return {
                "reply": f"Project contains {len(py_files)} Python module(s): "
                + ", ".join(py_files[:14])
            }

        # Default helpful summary
        return {
            "reply": (
                f"Live summary — Subs: {stats.get('subscribers', 0)}, Views: {stats.get('views', 0)}, "
                f"Scheduled: {len(scheduled)}, Public (recent): {len(public_vids)}. "
                f"Ask me about 'sprites', 'scheduled videos', 'local renders', 'RL golden model', or 'project files'."
            )
        }
