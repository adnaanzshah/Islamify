"""[Block (1) Start : Dynamic Domain / Niche Pack Loader]"""

import json
from pathlib import Path
from typing import Any, Dict

DOMAINS_ROOT = Path(__file__).resolve().parent / "domains"

DEFAULT_CONFIG: Dict[str, Any] = {
    "domain": "general",
    "tts_voice": "en-US-AndrewNeural",
    "uses_quran": False,
    "sprite_style": "modern clean 2.5d vector",
    "default_hashtags": ["#Shorts"],
}


def load_domain_config(domain: str) -> Dict[str, Any]:
    slug = (domain or "general").strip().lower()
    cfg_path = DOMAINS_ROOT / slug / "domain.json"
    if cfg_path.exists():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            return {**DEFAULT_CONFIG, "domain": slug, **data}
        except Exception:
            pass
    return {**DEFAULT_CONFIG, "domain": slug}


def scaffold_domain_pack(domain: str, label: str = "") -> Path:
    slug = (
        "".join(
            c if c.isalnum() or c == "_" else "_" for c in domain.strip().lower()
        ).strip("_")
        or "general"
    )
    pack_dir = DOMAINS_ROOT / slug
    pack_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = pack_dir / "domain.json"
    if not cfg_path.exists():
        cfg_path.write_text(
            json.dumps(
                {
                    "domain": slug,
                    "label": label or slug.replace("_", " ").title(),
                    "tts_voice": "en-US-AndrewNeural",
                    "uses_quran": slug in ("islamic", "islamify"),
                    "sprite_style": "dynamic 2.5d minimal",
                    "default_hashtags": ["#Shorts", f"#{slug}"],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    return pack_dir


""" [Block (1) End : Dynamic Domain / Niche Pack Loader]"""
