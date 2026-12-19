"""[Block (1) Start : Imports, Paths, Voices & Theme Palettes]"""

import asyncio
import json
import math
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile
from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.parse
import urllib.request

import arabic_reshaper
from bidi.algorithm import get_display
import edge_tts
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from omnicreator.data.db_store import StudioDBStore
from omnicreator.content.domains.islamify.quran_api import QuranAPI

try:
    from omnicreator.testing.simulator import is_external_broll_enabled
except ImportError:

    def is_external_broll_enabled() -> bool:
        return os.environ.get("ENABLE_EXTERNAL_BROLL", "false").lower() in (
            "true",
            "1",
            "yes",
            "on",
        )


BASE_DIR = Path(os.environ.get("OMNICREATOR_WORKSPACE", os.getcwd())).resolve()
_ENGINE_ROOT = Path(__file__).resolve().parent.parent.parent

# Look for Amiri Arabic font in the active workspace first, then the engine repo root
AMIRI_DIR = (
    BASE_DIR / "Amiri" if (BASE_DIR / "Amiri").exists() else _ENGINE_ROOT / "Amiri"
)
FONTS_DIR = (
    BASE_DIR / "fonts" if (BASE_DIR / "fonts").exists() else _ENGINE_ROOT / "fonts"
)
OUTPUT_DIR = BASE_DIR / "outputs"
SPRITE_DIR = BASE_DIR / "assets" / "sprites"
DYNAMIC_SPRITE_DIR = SPRITE_DIR / "dynamic"
BROLL_DIR = BASE_DIR / "assets" / "broll"

AVAILABLE_VOICES = [
    {"id": "en-US-AndrewNeural", "label": "Andrew (Deep, Calm — US)"},
    {"id": "en-US-BrianNeural", "label": "Brian (Warm, Reflective — US)"},
    {"id": "en-GB-RyanNeural", "label": "Ryan (Clear, Measured — UK)"},
    {"id": "en-US-GuyNeural", "label": "Guy (Narrative — US)"},
    {"id": "en-AU-WilliamNeural", "label": "William (Gentle — AU)"},
]
GOLD_ACCENT = (245, 204, 126)
ENGLISH_RECITER_ID = "en.walk"

TTS_PRONUNCIATION_MAP = {
    "'aad": "aud",
    "'ad": "aud",
    " aad ": " aud ",
    " ahd ": " aud ",
    "thamud": "thamood",
    "al-fatihah": "al faatihah",
    "al-baqarah": "al baqarah",
    "al-asr": "al asr",
    "al-ikhlas": "al ikhlaas",
    "ash-sharh": "ash sharh",
    "ad-duhaa": "ad duhaa",
}

THEME_PALETTES: Dict[str, Dict[str, Any]] = {
    "royal_black_gold": {
        "core": (26, 22, 14),
        "edge": (6, 5, 4),
        "accent": (250, 210, 120),
        "text": (255, 248, 225),
        "sub": (235, 222, 195),
        "style": "stars",
    },
    "dawn_gold": {
        "core": (132, 92, 42),
        "edge": (28, 18, 10),
        "accent": (255, 214, 132),
        "text": (255, 255, 255),
        "sub": (245, 232, 210),
        "style": "arch",
    },
    "sky_serenity": {
        "core": (42, 110, 178),
        "edge": (12, 28, 56),
        "accent": (185, 230, 255),
        "text": (255, 255, 255),
        "sub": (228, 242, 255),
        "style": "stars",
    },
    "emerald_light": {
        "core": (28, 130, 96),
        "edge": (10, 36, 28),
        "accent": (232, 204, 128),
        "text": (255, 255, 255),
        "sub": (225, 248, 238),
        "style": "lattice",
    },
    "amber_glow": {
        "core": (152, 82, 30),
        "edge": (36, 16, 8),
        "accent": (255, 218, 142),
        "text": (255, 255, 255),
        "sub": (248, 230, 205),
        "style": "mosque",
    },
    "midnight_sapphire": {
        "core": (48, 76, 152),
        "edge": (10, 18, 42),
        "accent": (245, 214, 152),
        "text": (255, 255, 255),
        "sub": (226, 234, 250),
        "style": "stars",
    },
    "rose_dusk": {
        "core": (136, 62, 92),
        "edge": (30, 14, 24),
        "accent": (255, 210, 188),
        "text": (255, 255, 255),
        "sub": (246, 228, 234),
        "style": "arch",
    },
    "ocean_calm": {
        "core": (26, 122, 146),
        "edge": (8, 30, 40),
        "accent": (178, 245, 250),
        "text": (255, 255, 255),
        "sub": (222, 246, 248),
        "style": "lattice",
    },
}
""" [Block (1) End : Imports, Paths, Voices & Theme Palettes]"""


""" [Block (2) Start : SpriteManager (Sprites & Backdrops)]"""


class SpriteManager:
    """SQLite-backed dynamic sprite downloader & least-recently-used rotator."""

    @staticmethod
    def _extract_nouns_from_text(text: str, max_words: int = 4) -> List[str]:
        stop = {
            "the",
            "and",
            "that",
            "this",
            "with",
            "from",
            "have",
            "will",
            "your",
            "they",
            "what",
            "when",
            "where",
            "which",
            "their",
            "them",
            "been",
            "were",
            "into",
            "more",
            "some",
            "such",
            "than",
            "then",
            "also",
            "only",
            "over",
            "very",
            "allah",
            "lord",
            "surah",
            "ayah",
            "verse",
            "quran",
            "shorts",
            "islam",
            "islamify",
            "reflections",
        }
        words = re.findall(r"[a-z]{4,14}", (text or "").lower())
        out: List[str] = []
        for w in words:
            if w not in stop and w not in out:
                out.append(w)
            if len(out) >= max_words:
                break
        return out

    @classmethod
    def _create_procedural_sprite(
        cls, key: str, out_path: Path, accent: Tuple[int, int, int]
    ) -> Path:
        rng = random.Random(hash(key) & 0xFFFFFFFF)
        size = 240
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        cx, cy = size // 2, size // 2
        shape = rng.choice(["orb", "diamond", "crescent", "starburst"])
        if shape == "crescent":
            draw.ellipse([cx - 60, cy - 60, cx + 60, cy + 60], fill=(*accent, 175))
            draw.ellipse([cx - 34, cy - 72, cx + 82, cy + 46], fill=(0, 0, 0, 0))
        elif shape == "orb":
            for r in range(88, 10, -11):
                a = int(24 + (1.0 - r / 88.0) * 130)
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*accent, a))
        elif shape == "diamond":
            for r in range(78, 12, -13):
                a = int(26 + (1.0 - r / 78.0) * 130)
                draw.polygon(
                    [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)],
                    outline=(*accent, a),
                )
        else:
            for i in range(8):
                ang = math.radians(i * 45 + rng.randint(-8, 8))
                r = rng.randint(52, 92)
                draw.line(
                    [
                        (cx, cy),
                        (cx + int(r * math.cos(ang)), cy + int(r * math.sin(ang))),
                    ],
                    fill=(*accent, 150),
                    width=4,
                )
        img = img.filter(ImageFilter.GaussianBlur(radius=0.7))
        img.save(str(out_path), "PNG")
        return out_path

    @classmethod
    def download_and_register(
        cls,
        topic: str,
        db_store: StudioDBStore,
        accent: Tuple[int, int, int] = GOLD_ACCENT,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> Optional[Tuple[str, Path]]:
        safe = re.sub(r"[^a-z0-9_]+", "", topic.lower()).strip("_")
        if not safe:
            return None
        path = DYNAMIC_SPRITE_DIR / f"sprite_{safe}.png"
        if path.exists():
            db_store.register_sprite(safe, str(path), source="cached")
            return safe, path
        if progress_cb:
            progress_cb(f"Downloading sprite for '{safe}'...")
        try:
            q = urllib.parse.quote(f"{safe} silhouette png")
            api_url = (
                f"https://commons.wikimedia.org/w/api.php?action=query&generator=search"
                f"&gsrsearch=filetype:bitmap+{q}&gsrlimit=4&prop=imageinfo&iiprop=url|mime"
                f"&iiurlwidth=320&format=json"
            )
            req = urllib.request.Request(
                api_url, headers={"User-Agent": "OmniCreator/1.0"}
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            pages = (data.get("query") or {}).get("pages") or {}
            for page in pages.values():
                ii = (page.get("imageinfo") or [{}])[0]
                if "png" in str(ii.get("mime", "")).lower():
                    img_url = ii.get("thumburl") or ii.get("url")
                    if img_url:
                        img_req = urllib.request.Request(
                            img_url, headers={"User-Agent": "OmniCreator/1.0"}
                        )
                        with urllib.request.urlopen(img_req, timeout=8) as img_resp:
                            raw = img_resp.read()
                        if len(raw) > 800:
                            path.write_bytes(raw)
                            sp = Image.open(str(path)).convert("RGBA")
                            sp.thumbnail((280, 280))
                            r, g, b, a = sp.split()
                            a = a.point(lambda p: int(p * 0.56))
                            Image.merge("RGBA", (r, g, b, a)).save(str(path), "PNG")
                            db_store.register_sprite(
                                safe, str(path), source="wikimedia"
                            )
                            return safe, path
        except Exception:
            pass
        cls._create_procedural_sprite(safe, path, accent=accent)
        db_store.register_sprite(safe, str(path), source="procedural")
        return safe, path

    @classmethod
    def pick_unique_sprites_from_db(
        cls,
        ayah_data: Dict[str, Any],
        db_store: StudioDBStore,
        accent: Tuple[int, int, int],
        extra_topics: Optional[List[str]] = None,
        count: int = 2,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> List[Tuple[str, Path]]:
        raw_text = f"{ayah_data.get('english', '')} {ayah_data.get('surah_name', '')} {' '.join(extra_topics or [])}"
        for term in cls._extract_nouns_from_text(raw_text, max_words=3):
            cls.download_and_register(
                term, db_store, accent=accent, progress_cb=progress_cb
            )
        lru_rows = db_store.get_sprites_lru(limit=24)
        valid_rows = [r for r in lru_rows if Path(r["file_path"]).exists()]
        if len(valid_rows) >= count:
            pool = valid_rows[: max(count * 2, 6)]
            chosen = random.sample(pool, count)
            for row in chosen:
                db_store.mark_sprite_used(row["sprite_key"])
            return [(row["sprite_key"], Path(row["file_path"])) for row in chosen]
        res = cls.download_and_register(
            f"motif_{random.randint(100, 999)}",
            db_store,
            accent=accent,
            progress_cb=progress_cb,
        )
        out = [(r["sprite_key"], Path(r["file_path"])) for r in valid_rows]
        if res:
            out.append(res)
            db_store.mark_sprite_used(res[0])
        while len(out) < count:
            out.append(out[0])
        return out[:count]

    @staticmethod
    def _blend_circle(
        img: Image.Image,
        draw: ImageDraw.ImageDraw,
        px: int,
        py: int,
        pr: int,
        color: Tuple[int, int, int],
        alpha: int,
    ) -> None:
        if px < 0 or py < 0 or px >= img.width or py >= img.height:
            return
        bg = img.getpixel((px, py))
        a = alpha / 255.0
        mix = tuple(int(bg[i] * (1.0 - a) + color[i] * a) for i in range(3))
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=mix)

    @staticmethod
    def _draw_geometric_lattice(
        draw: ImageDraw.ImageDraw, width: int, height: int, color: Tuple[int, int, int]
    ) -> None:
        step = max(90, min(width, height) // 7)
        r = int(step * 0.44)
        for cy in range(0, height + step, step):
            for cx in range(0, width + step, step):
                pts_a = [
                    (
                        cx + int(r * math.cos(math.radians(i * 90))),
                        cy + int(r * math.sin(math.radians(i * 90))),
                    )
                    for i in range(4)
                ]
                pts_b = [
                    (
                        cx + int(r * math.cos(math.radians(i * 90 + 45))),
                        cy + int(r * math.sin(math.radians(i * 90 + 45))),
                    )
                    for i in range(4)
                ]
                draw.polygon(pts_a, outline=color)
                draw.polygon(pts_b, outline=color)

    @staticmethod
    def _draw_crescent(
        draw: ImageDraw.ImageDraw,
        cx: int,
        cy: int,
        r: int,
        sky_color: Tuple[int, int, int],
    ) -> None:
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(252, 240, 210))
        draw.ellipse(
            [
                cx - r + int(r * 0.36),
                cy - r - int(r * 0.14),
                cx + r + int(r * 0.36),
                cy + r - int(r * 0.14),
            ],
            fill=sky_color,
        )

    @staticmethod
    def _draw_mosque_silhouette(
        draw: ImageDraw.ImageDraw, width: int, height: int, fill: Tuple[int, int, int]
    ) -> None:
        base_y = height - int(height * 0.08)
        draw.rectangle([0, base_y, width, height], fill=fill)
        draw.ellipse(
            [
                -int(width * 0.15),
                base_y - int(height * 0.04),
                int(width * 0.55),
                base_y + int(height * 0.08),
            ],
            fill=fill,
        )
        draw.ellipse(
            [
                int(width * 0.45),
                base_y - int(height * 0.035),
                int(width * 1.15),
                base_y + int(height * 0.08),
            ],
            fill=fill,
        )
        dome_w = int(min(width, height) * 0.22)
        dome_h = int(dome_w * 0.68)
        cx = width // 2
        draw.pieslice(
            [cx - dome_w // 2, base_y - dome_h, cx + dome_w // 2, base_y + dome_h],
            start=180,
            end=360,
            fill=fill,
        )
        draw.line(
            [(cx, base_y - dome_h), (cx, base_y - dome_h - int(dome_h * 0.26))],
            fill=fill,
            width=max(2, width // 360),
        )
        min_w, min_h = max(8, int(dome_w * 0.08)), int(dome_h * 1.35)
        for sign in (-1, 1):
            mx = cx + sign * int(dome_w * 0.78)
            draw.rectangle(
                [mx - min_w // 2, base_y - min_h, mx + min_w // 2, base_y], fill=fill
            )
            draw.polygon(
                [
                    (mx - min_w, base_y - min_h),
                    (mx + min_w, base_y - min_h),
                    (mx, base_y - min_h - int(min_h * 0.22)),
                ],
                fill=fill,
            )

    @classmethod
    def get_backdrop(
        cls,
        width: int,
        height: int,
        theme: str = "royal_black_gold",
        pal: Optional[Dict[str, Any]] = None,
    ) -> Path:
        pal = pal or THEME_PALETTES.get(theme, THEME_PALETTES["royal_black_gold"])
        path = SPRITE_DIR / f"backdrop_v3_{theme}_{width}x{height}.png"
        if path.exists():
            return path
        core, edge, accent, style = (
            pal["core"],
            pal["edge"],
            pal["accent"],
            pal["style"],
        )
        img = Image.new("RGB", (width, height), edge)
        draw = ImageDraw.Draw(img)
        cx, cy = width // 2, int(height * 0.45)
        max_r = int(math.hypot(width, height) * 0.72)
        for r in range(max_r, 0, -14):
            curve = (1.0 - (r / max_r)) ** 1.25
            draw.ellipse(
                [cx - r, cy - r, cx + r, cy + r],
                fill=tuple(
                    int(edge[i] + (core[i] - edge[i]) * curve) for i in range(3)
                ),
            )
        rng = random.Random(hash(theme) & 0xFFFF)
        if style == "stars":
            for _ in range(160):
                cls._blend_circle(
                    img,
                    draw,
                    rng.randint(0, width - 1),
                    rng.randint(0, int(height * 0.78)),
                    rng.randint(1, 3),
                    (255, 250, 235) if rng.random() > 0.35 else accent,
                    rng.randint(90, 215),
                )
            moon_x, moon_y = int(width * 0.78), int(height * 0.16)
            cls._draw_crescent(
                draw,
                moon_x,
                moon_y,
                max(24, int(min(width, height) * 0.042)),
                img.getpixel((moon_x, moon_y)),
            )
            cls._draw_mosque_silhouette(
                draw, width, height, fill=tuple(max(0, c - 6) for c in edge)
            )
        elif style == "lattice":
            cls._draw_geometric_lattice(
                draw, width, height, color=tuple(min(255, c + 28) for c in core)
            )
            for _ in range(120):
                cls._blend_circle(
                    img,
                    draw,
                    rng.randint(0, width - 1),
                    rng.randint(0, height - 1),
                    rng.randint(1, 3),
                    accent,
                    rng.randint(70, 180),
                )
        elif style == "arch":
            arch_pad = int(width * 0.07)
            arch_col = tuple(
                min(255, int(accent[i] * 0.60 + core[i] * 0.40)) for i in range(3)
            )
            draw.rounded_rectangle(
                [
                    arch_pad,
                    int(height * 0.14),
                    width - arch_pad,
                    height - int(height * 0.11),
                ],
                radius=int(width * 0.22),
                outline=arch_col,
                width=max(3, width // 300),
            )
            for _ in range(130):
                cls._blend_circle(
                    img,
                    draw,
                    rng.randint(0, width - 1),
                    rng.randint(0, height - 1),
                    rng.randint(1, 3),
                    accent,
                    rng.randint(75, 185),
                )
        else:
            for _ in range(135):
                cls._blend_circle(
                    img,
                    draw,
                    rng.randint(0, width - 1),
                    rng.randint(0, height - 1),
                    rng.randint(1, 3),
                    accent if rng.random() > 0.3 else (255, 255, 255),
                    rng.randint(75, 190),
                )
            cls._draw_mosque_silhouette(
                draw, width, height, fill=tuple(max(0, c - 6) for c in edge)
            )
        img = img.filter(ImageFilter.GaussianBlur(radius=0.5))
        img.save(str(path), "PNG")
        return path


""" [Block (2) End : SpriteManager (Sprites & Backdrops)]"""


""" [Block (3) Start : VideoEngine Init, Fonts, RTL Shaping & Frame Rendering]"""


class VideoEngine:
    """Multi-scene 1x-speed renderer with native, broll (ping-pong loop), and hybrid (2:1) modes."""

    def __init__(self) -> None:
        self.db_store = StudioDBStore()
        self.nvenc_available = self._detect_nvenc()
        self.arabic_font_path = self._find_font(
            AMIRI_DIR, preferred=["Amiri-Bold.ttf", "Amiri-Regular.ttf"]
        )
        self.english_bold_path = self._find_english_font(bold=True)
        self.english_reg_path = self._find_english_font(bold=False)

    def entry_point(
        self, action: str = "render_video", **payload: Any
    ) -> Dict[str, Any]:
        if action == "post_card":
            out = self.render_post_card(**payload)
            return self.exit_point(path=str(out), duration=0.0, **payload)
        out, dur = self.render_video(**payload)
        return self.exit_point(path=str(out), duration=dur, **payload)

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        return {
            "source": "omnicreator.production.video_engine",
            "status": status,
            **payload,
        }

    @staticmethod
    def _normalize_tts_text(text: str) -> str:
        spoken = (
            (text or "")
            .replace("[", "")
            .replace("]", "")
            .replace("‘", "'")
            .replace("’", "'")
        )
        for raw, replacement in TTS_PRONUNCIATION_MAP.items():
            spoken = re.sub(re.escape(raw), replacement, spoken, flags=re.IGNORECASE)
        return re.sub(r"\s+", " ", spoken).strip()

    @staticmethod
    def _pick_broll_clip() -> Optional[Path]:
        if not is_external_broll_enabled() or not BROLL_DIR.exists():
            return None
        clips = [
            p
            for p in BROLL_DIR.glob("*.mp4")
            if p.is_file() and p.stat().st_size > 1_000
        ]
        return random.choice(clips) if clips else None

    def _pick_fresh_theme_and_voice(
        self, requested_voice: str
    ) -> Tuple[Dict[str, Any], str]:
        themes = self.db_store.get_themes_lru()
        if themes:
            pal = random.choice(themes[: max(1, min(3, len(themes)))])
            self.db_store.mark_theme_used(pal["theme_key"])
        else:
            key = random.choice(list(THEME_PALETTES.keys()))
            pal = {"theme_key": key, **THEME_PALETTES[key]}
        recent = self.db_store.get_recent_render_history(limit=6)
        if not requested_voice or requested_voice == "random":
            recent_voices = {r["voice"] for r in recent[:2]}
            all_voices = [v["id"] for v in AVAILABLE_VOICES]
            fresh_voices = [
                v for v in all_voices if v not in recent_voices
            ] or all_voices
            voice = random.choice(fresh_voices)
        else:
            voice = requested_voice
        return pal, voice

    @staticmethod
    def _detect_nvenc() -> bool:
        try:
            res = subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=256x256:d=0.1",
                    "-frames:v",
                    "1",
                    "-c:v",
                    "h264_nvenc",
                    "-f",
                    "null",
                    "-",
                ],
                capture_output=True,
                text=True,
                timeout=8,
            )
            return res.returncode == 0
        except Exception:
            return False

    @staticmethod
    def _find_font(folder: Path, preferred: List[str]) -> Optional[str]:
        if not folder.exists():
            return None
        for name in preferred:
            c = folder / name
            if c.exists():
                return str(c)
        for ttf in folder.rglob("*.ttf"):
            return str(ttf)
        return None

    @classmethod
    def _find_english_font(cls, bold: bool = True) -> Optional[str]:
        preferred_names = (
            [
                "Inter-Bold.ttf",
                "Montserrat-Bold.ttf",
                "Poppins-Bold.ttf",
                "Roboto-Bold.ttf",
                "JetBrainsMono-Bold.ttf",
                "DejaVuSans-Bold.ttf",
                "segoeuib.ttf",
                "arialbd.ttf",
                "calibrib.ttf",
                "verdanab.ttf",
            ]
            if bold
            else [
                "Inter-Regular.ttf",
                "Montserrat-Regular.ttf",
                "Poppins-Regular.ttf",
                "Roboto-Regular.ttf",
                "JetBrainsMono-Regular.ttf",
                "DejaVuSans.ttf",
                "segoeui.ttf",
                "arial.ttf",
                "calibri.ttf",
            ]
        )
        if FONTS_DIR.exists():
            for name in preferred_names:
                c = FONTS_DIR / name
                if c.exists():
                    return str(c)
            for ttf in FONTS_DIR.rglob("*.ttf"):
                return str(ttf)
        for folder in [
            BASE_DIR / ".cache" / "fonts",
            Path.home() / ".local" / "share" / "fonts",
            Path("/usr/share/fonts/truetype/dejavu"),
            Path("/usr/share/fonts/truetype/liberation"),
            Path("/usr/share/fonts/truetype"),
            Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
        ]:
            if not folder.exists():
                continue
            for name in preferred_names:
                c = folder / name
                if c.exists():
                    return str(c)
        return None

    def _load_font(self, path: Optional[str], size: int) -> ImageFont.FreeTypeFont:
        if path and Path(path).exists():
            return ImageFont.truetype(path, size=size)
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()

    @staticmethod
    def _reshape_arabic(text: str) -> str:
        from PIL import features

        if features.check("raqm"):
            # Pillow + HarfBuzz/FriBidi already shapes & reverses Arabic natively.
            return text
        return get_display(arabic_reshaper.reshape(text), base_dir="R")

    @staticmethod
    def _wrap_text(
        draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int
    ) -> List[str]:
        words = text.split()
        lines: List[str] = []
        current = ""
        for word in words:
            test = f"{current} {word}".strip()
            bbox = draw.textbbox((0, 0), test, font=font)
            if (bbox[2] - bbox[0]) <= max_width or not current:
                current = test
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines

    def _fit_text_block(
        self,
        draw: ImageDraw.ImageDraw,
        text: str,
        font_path: Optional[str],
        max_width: int,
        max_height: int,
        start_size: int,
        min_size: int,
        is_arabic: bool = False,
    ) -> Tuple[ImageFont.FreeTypeFont, List[str], List[int], List[int], int]:
        size = start_size
        while size >= min_size:
            font = self._load_font(font_path, size)
            raw_lines = self._wrap_text(draw, text, font, max_width)
            lines = (
                [self._reshape_arabic(ln) for ln in raw_lines]
                if is_arabic
                else raw_lines
            )
            line_widths, line_heights = [], []
            for ln in lines:
                bbox = draw.textbbox((0, 0), ln, font=font)
                line_widths.append(bbox[2] - bbox[0])
                line_heights.append(max(size // 2, bbox[3] - bbox[1]))
            gap = max(12, int(size * (0.42 if is_arabic else 0.36)))
            if (
                sum(line_heights) + gap * max(0, len(lines) - 1) <= max_height
                or size == min_size
            ):
                return font, lines, line_widths, line_heights, gap
            size -= 3
        font = self._load_font(font_path, min_size)
        fallback_line = self._reshape_arabic(text) if is_arabic else text
        fb_box = draw.textbbox((0, 0), fallback_line, font=font)
        return (
            font,
            [fallback_line],
            [fb_box[2] - fb_box[0]],
            [max(min_size // 2, fb_box[3] - fb_box[1])],
            10,
        )

    def _draw_watermark(
        self, img: Image.Image, watermark: str = "", keep_alpha: bool = False
    ) -> Image.Image:
        base = img.convert("RGBA")
        if not watermark:
            return base if keep_alpha else base.convert("RGB")
        overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        w, h = base.size
        wm_font = self._load_font(
            self.english_bold_path, max(18, int(min(w, h) * 0.024))
        )
        wb = d.textbbox((0, 0), watermark, font=wm_font)
        d.text(
            (w - (wb[2] - wb[0]) - int(w * 0.05), int(h * 0.03)),
            watermark,
            font=wm_font,
            fill=(255, 255, 255, 130),
        )
        composited = Image.alpha_composite(base, overlay)
        return composited if keep_alpha else composited.convert("RGB")

    def _render_scene_frame(
        self,
        out_path: Path,
        width: int,
        height: int,
        kicker: str,
        main_text: str,
        sub_text: str = "",
        is_arabic: bool = False,
        footer: Optional[str] = None,
        watermark: str = "",
        theme: str = "royal_black_gold",
        pal: Optional[Dict[str, Any]] = None,
        y_bias: float = 0.5,
        transparent: bool = False,
    ) -> None:
        pal = pal or THEME_PALETTES.get(theme, THEME_PALETTES["royal_black_gold"])
        accent = pal["accent"]
        footer_text = footer or watermark
        if transparent:
            img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            accent_fill, text_fill, sub_fill = (
                (*accent, 255),
                (*pal["text"], 255),
                (*pal["sub"], 255),
            )
            shadow_fill, shadow_soft = (0, 0, 0, 215), (0, 0, 0, 155)
        else:
            img = Image.open(
                str(SpriteManager.get_backdrop(width, height, theme=theme, pal=pal))
            ).convert("RGB")
            draw = ImageDraw.Draw(img)
            accent_fill, text_fill, sub_fill = accent, pal["text"], pal["sub"]
            shadow_fill, shadow_soft = (0, 0, 0), (0, 0, 0)
        min_dim = min(width, height)
        max_text_w = width - int(width * 0.12)
        font_kicker = self._load_font(
            self.english_bold_path, max(24, int(min_dim * 0.032))
        )
        font_footer = self._load_font(
            self.english_reg_path, max(18, int(min_dim * 0.023))
        )
        font_sub = self._load_font(self.english_reg_path, max(24, int(min_dim * 0.031)))
        bar_w, bar_y, bar_h = (
            int(width * 0.18),
            int(height * 0.09),
            max(4, int(min_dim * 0.005)),
        )
        draw.rectangle(
            [(width - bar_w) // 2, bar_y, (width + bar_w) // 2, bar_y + bar_h],
            fill=accent_fill,
        )
        safe_top = bar_y + bar_h + int(height * 0.025)
        if kicker:
            has_arabic = any("\u0600" <= ch <= "\u06ff" for ch in kicker)
            kicker_font = (
                self._load_font(self.arabic_font_path, max(26, int(min_dim * 0.038)))
                if has_arabic
                else font_kicker
            )
            kicker_draw = self._reshape_arabic(kicker) if has_arabic else kicker.upper()
            kb = draw.textbbox((0, 0), kicker_draw, font=kicker_font)
            draw.text(
                ((width - (kb[2] - kb[0])) // 2, safe_top),
                kicker_draw,
                font=kicker_font,
                fill=accent_fill,
            )
            safe_top += (kb[3] - kb[1]) + int(height * 0.030)
        foot_y = height - int(height * 0.08)
        draw.rectangle(
            [
                (width - int(bar_w * 0.6)) // 2,
                foot_y - 16,
                (width + int(bar_w * 0.6)) // 2,
                foot_y - 14,
            ],
            fill=accent_fill,
        )
        if footer_text:
            fb = draw.textbbox((0, 0), footer_text, font=font_footer)
            draw.text(
                ((width - (fb[2] - fb[0])) // 2, foot_y),
                footer_text,
                font=font_footer,
                fill=sub_fill,
            )
        safe_height = max(
            180,
            (foot_y - 36 - (int(height * 0.11) if sub_text else int(height * 0.03)))
            - safe_top,
        )
        start_sz = (
            max(44, int(min_dim * 0.088 * random.uniform(0.95, 1.04)))
            if is_arabic
            else max(48, int(min_dim * 0.072))
        )
        min_sz = 28 if is_arabic else max(36, int(min_dim * 0.042))
        font_main, lines, line_widths, line_heights, gap = self._fit_text_block(
            draw,
            main_text,
            self.arabic_font_path if is_arabic else self.english_bold_path,
            max_text_w,
            safe_height,
            start_sz,
            min_sz,
            is_arabic=is_arabic,
        )
        cur_y = safe_top + int(
            max(0, safe_height - (sum(line_heights) + gap * max(0, len(lines) - 1)))
            * max(0.25, min(0.75, y_bias))
        )
        for idx, ln in enumerate(lines):
            x = (width - line_widths[idx]) // 2
            draw.text((x + 3, cur_y + 3), ln, font=font_main, fill=shadow_fill)
            draw.text((x + 1, cur_y + 1), ln, font=font_main, fill=shadow_soft)
            draw.text((x, cur_y), ln, font=font_main, fill=text_fill)
            cur_y += line_heights[idx] + gap
        if sub_text:
            sub_lines = self._wrap_text(draw, sub_text, font_sub, max_text_w)
            sub_y = min(
                cur_y + int(height * 0.022), foot_y - 46 - (len(sub_lines[:3]) * 38)
            )
            for sln in sub_lines[:3]:
                sb = draw.textbbox((0, 0), sln, font=font_sub)
                sx = (width - (sb[2] - sb[0])) // 2
                draw.text((sx + 2, sub_y + 2), sln, font=font_sub, fill=shadow_fill)
                draw.text((sx, sub_y), sln, font=font_sub, fill=sub_fill)
                sub_y += (sb[3] - sb[1]) + 10
        self._draw_watermark(img, watermark, keep_alpha=transparent).save(
            str(out_path), "PNG"
        )

    """ [Block (4) Start : TTS, Audio Probe, Post Card & Video Render Pipeline]"""

    async def _synthesize_tts(self, text: str, voice: str, out_mp3: Path) -> None:
        spoken_text = self._normalize_tts_text(text)
        candidates = [voice] + [v["id"] for v in AVAILABLE_VOICES if v["id"] != voice]
        last_err: Optional[Exception] = None
        for attempt in range(3):
            try:
                await edge_tts.Communicate(
                    text=spoken_text, voice=candidates[attempt % len(candidates)]
                ).save(str(out_mp3))
                if out_mp3.exists() and out_mp3.stat().st_size > 200:
                    return
            except Exception as exc:
                last_err = exc
                await asyncio.sleep(2.5 * (attempt + 1))
        if last_err:
            raise last_err

    @staticmethod
    def _probe_duration(path: Path) -> float:
        try:
            res = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(path),
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            return max(0.0, float(res.stdout.strip()))
        except Exception:
            return 0.0

    def render_post_card(
        self,
        ayah_data: Dict[str, Any],
        width: int = 1080,
        height: int = 1350,
        output_filename: Optional[str] = None,
        channel_name: str = "",
        channel_handle: str = "",
    ) -> Path:
        out_path = OUTPUT_DIR / (
            output_filename or f"post_{ayah_data['surah']}_{ayah_data['ayah']}.png"
        )
        pal, _ = self._pick_fresh_theme_and_voice("random")
        surah_ar = (ayah_data.get("surah_name_ar") or "").strip()
        kicker = (
            f"{surah_ar} • {ayah_data['surah']}:{ayah_data['ayah']}"
            if surah_ar
            else f"SURAH {ayah_data['surah_name']} • {ayah_data['surah']}:{ayah_data['ayah']}"
        )
        self._render_scene_frame(
            out_path,
            width,
            height,
            kicker=kicker,
            main_text=ayah_data["arabic"],
            sub_text=ayah_data["english"],
            is_arabic=True,
            footer=f"{channel_name.upper()} • {channel_handle}"
            if channel_name
            else channel_handle,
            watermark=channel_handle,
            theme=pal.get("theme_key", "royal_black_gold"),
            pal=pal,
            y_bias=random.uniform(0.35, 0.65),
        )
        return out_path

    def render_video(
        self,
        ayah_data: Dict[str, Any],
        quran_api: QuranAPI,
        content_type: str = "short",
        width: int = 1080,
        height: int = 1920,
        target_duration: int = 15,
        strict_duration: bool = True,
        voice: str = "random",
        reciter: str = "ar.shaatree",
        intro_text: Optional[str] = None,
        english_text: Optional[str] = None,
        extra_sprite_topics: Optional[List[str]] = None,
        channel_name: str = "",
        channel_handle: str = "",
        video_mode: str = "native",
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> Tuple[Path, float]:
        surah, ayah, surah_name = (
            ayah_data["surah"],
            ayah_data["ayah"],
            ayah_data["surah_name"],
        )
        surah_ar = (ayah_data.get("surah_name_ar") or "").strip()
        header_kicker = (
            f"{surah_ar} • {surah}:{ayah}"
            if surah_ar
            else f"SURAH {surah_name} • {surah}:{ayah}"
        )
        footer_text = (
            f"{channel_name.upper()} • {channel_handle}"
            if channel_name
            else channel_handle
        )
        brand_sub = (
            f"{channel_name} • {channel_handle}" if channel_name else channel_handle
        )
        target_dur = max(10, int(target_duration))
        pal, voice = self._pick_fresh_theme_and_voice(voice)
        theme = pal.get("theme_key", "royal_black_gold")
        slug = (
            re.sub(r"[^a-z0-9]+", "_", channel_handle.lstrip("@").lower()).strip("_")
            or "omnicreator"
        )
        out_mp4 = OUTPUT_DIR / f"{slug}_{content_type}_s{surah}_a{ayah}.mp4"

        def log(msg: str) -> None:
            if progress_cb:
                progress_cb(msg)

        requested_mode = (video_mode or "native").strip().lower()
        broll_clip = (
            self._pick_broll_clip()
            if (requested_mode == "broll" and is_external_broll_enabled())
            else None
        )
        active_mode = "broll" if broll_clip is not None else "native"

        picked_sprites = SpriteManager.pick_unique_sprites_from_db(
            ayah_data=ayah_data,
            db_store=self.db_store,
            accent=pal["accent"],
            extra_topics=extra_sprite_topics,
            count=2,
            progress_cb=log,
        )
        sprite_keys, sprite_paths = (
            [p[0] for p in picked_sprites],
            [p[1] for p in picked_sprites],
        )
        self.db_store.record_render_combo(
            f"{theme}|{active_mode}|{','.join(sorted(sprite_keys))}|{voice}",
            theme,
            ",".join(sprite_keys),
            voice,
            f"{surah}:{ayah}",
        )

        y_bias = random.uniform(0.38, 0.60)
        intro_line = intro_text or "Take a moment for a calm reminder."
        english_line = english_text or ayah_data["english"]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            raw_mp4 = tmp_dir / "raw_concat.mp4"
            scenes = [
                {
                    "img": tmp_dir / "scene_1.png",
                    "mp3": tmp_dir / "audio_1.mp3",
                    "clip": tmp_dir / "clip_1.mp4",
                    "type": "tts",
                    "narration": intro_line,
                    "kicker": header_kicker,
                    "main": ayah_data["arabic"],
                    "sub": ayah_data["english"],
                    "is_arabic": True,
                    "pad": 0.35,
                },
                {
                    "img": tmp_dir / "scene_2.png",
                    "mp3": tmp_dir / "audio_2.mp3",
                    "clip": tmp_dir / "clip_2.mp4",
                    "type": "arabic_reciter",
                    "narration": "",
                    "kicker": header_kicker,
                    "main": ayah_data["arabic"],
                    "sub": ayah_data["english"],
                    "is_arabic": True,
                    "pad": 0.45,
                },
                {
                    "img": tmp_dir / "scene_3.png",
                    "mp3": tmp_dir / "audio_3.mp3",
                    "clip": tmp_dir / "clip_3.mp4",
                    "type": "english_reciter",
                    "narration": english_line,
                    "kicker": f"MEANING • {surah}:{ayah}",
                    "main": f'"{ayah_data["english"]}"',
                    "sub": brand_sub,
                    "is_arabic": False,
                    "pad": 0.45,
                },
            ]
            fps = 30
            codec = "h264_nvenc" if self.nvenc_available else "libx264"
            preset_args = (
                ["-preset", "p4", "-cq", "20"]
                if codec == "h264_nvenc"
                else ["-preset", "medium", "-crf", "18"]
            )
            for idx, sc in enumerate(scenes, start=1):
                log(
                    f"Scene {idx}/3 [{active_mode} | {theme} | {voice} | {reciter}]: rendering 1x..."
                )
                if sc["type"] == "arabic_reciter":
                    try:
                        quran_api.download_ayah_audio(surah, ayah, reciter, sc["mp3"])
                    except Exception:
                        subprocess.run(
                            [
                                "ffmpeg",
                                "-y",
                                "-hide_banner",
                                "-loglevel",
                                "error",
                                "-f",
                                "lavfi",
                                "-i",
                                "anullsrc=r=44100:cl=mono",
                                "-t",
                                "3.0",
                                str(sc["mp3"]),
                            ],
                            check=True,
                        )
                elif sc["type"] == "english_reciter":
                    try:
                        quran_api.download_ayah_audio(
                            surah, ayah, ENGLISH_RECITER_ID, sc["mp3"]
                        )
                    except Exception:
                        asyncio.run(
                            self._synthesize_tts(sc["narration"], voice, sc["mp3"])
                        )
                else:
                    asyncio.run(self._synthesize_tts(sc["narration"], voice, sc["mp3"]))
                audio_len = max(1.0, self._probe_duration(sc["mp3"]))
                clip_dur = round(audio_len + sc["pad"], 2)
                frames = max(30, int(clip_dur * fps))
                fade_out_start, a_fade_out = (
                    max(0.2, clip_dur - 0.35),
                    max(0.15, clip_dur - 0.40),
                )
                audio_filter = f"apad,afade=t=in:st=0:d=0.30,afade=t=out:st={a_fade_out:.2f}:d=0.35,loudnorm=I=-16:TP=-1.5:LRA=11"
                rendered_broll = False
                if active_mode == "broll" and broll_clip is not None:
                    self._render_scene_frame(
                        sc["img"],
                        width,
                        height,
                        sc["kicker"],
                        sc["main"],
                        sc["sub"],
                        sc["is_arabic"],
                        footer=footer_text,
                        watermark=channel_handle,
                        theme=theme,
                        pal=pal,
                        y_bias=y_bias,
                        transparent=True,
                    )
                    broll_filter = f"[0:v]split[fwd][rev_in];[rev_in]reverse[rev];[fwd][rev]concat=n=2:v=1:a=0,loop=loop=-1:size=32767:start=0,scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps},eq=brightness=-0.16:saturation=0.88,vignette=PI/4[bg];[1:v]format=rgba[fg];[bg][fg]overlay=0:0:shortest=1,fade=t=in:st=0:d=0.35,fade=t=out:st={fade_out_start:.2f}:d=0.35,format=yuv420p[v]"
                    try:
                        subprocess.run(
                            [
                                "ffmpeg",
                                "-y",
                                "-hide_banner",
                                "-loglevel",
                                "error",
                                "-i",
                                str(broll_clip),
                                "-loop",
                                "1",
                                "-i",
                                str(sc["img"]),
                                "-i",
                                str(sc["mp3"]),
                                "-filter_complex",
                                broll_filter,
                                "-map",
                                "[v]",
                                "-map",
                                "2:a",
                                "-af",
                                audio_filter,
                                "-t",
                                f"{clip_dur:.2f}",
                                "-c:v",
                                codec,
                                *preset_args,
                                "-c:a",
                                "aac",
                                "-b:a",
                                "192k",
                                "-ar",
                                "44100",
                                "-ac",
                                "2",
                                str(sc["clip"]),
                            ],
                            check=True,
                            timeout=180,
                        )
                        rendered_broll = True
                    except Exception:
                        rendered_broll = False
                if not rendered_broll:
                    self._render_scene_frame(
                        sc["img"],
                        width,
                        height,
                        sc["kicker"],
                        sc["main"],
                        sc["sub"],
                        sc["is_arabic"],
                        footer=footer_text,
                        watermark=channel_handle,
                        theme=theme,
                        pal=pal,
                        y_bias=y_bias,
                        transparent=False,
                    )
                    s1_w, s2_w = random.randint(130, 220), random.randint(110, 185)
                    v1, v2 = random.randint(34, 66), random.randint(26, 54)
                    y1, y2 = (
                        round(random.uniform(0.17, 0.31), 2),
                        round(random.uniform(0.65, 0.79), 2),
                    )
                    off1, off2 = random.randint(0, 480), random.randint(120, 680)
                    fc = f"[0:v]scale={width * 2}:{height * 2},zoompan=z='min(zoom+0.00040,1.05)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={width}x{height}:fps={fps}[bg];[1:v]format=rgba,scale={s1_w}:-1[sp1];[2:v]format=rgba,scale={s2_w}:-1[sp2];[bg][sp1]overlay=x='mod(t*{v1}+{off1},W+{s1_w})-{s1_w}':y='H*{y1}+sin(t*1.4)*26':shortest=1[tmpv];[tmpv][sp2]overlay=x='W-mod(t*{v2}+{off2},W+{s2_w})':y='H*{y2}+cos(t*1.2)*28':shortest=1,fade=t=in:st=0:d=0.35,fade=t=out:st={fade_out_start:.2f}:d=0.35,format=yuv420p[v]"
                    subprocess.run(
                        [
                            "ffmpeg",
                            "-y",
                            "-hide_banner",
                            "-loglevel",
                            "error",
                            "-loop",
                            "1",
                            "-i",
                            str(sc["img"]),
                            "-loop",
                            "1",
                            "-i",
                            str(sprite_paths[0]),
                            "-loop",
                            "1",
                            "-i",
                            str(sprite_paths[1]),
                            "-i",
                            str(sc["mp3"]),
                            "-filter_complex",
                            fc,
                            "-map",
                            "[v]",
                            "-map",
                            "3:a",
                            "-af",
                            audio_filter,
                            "-t",
                            f"{clip_dur:.2f}",
                            "-c:v",
                            codec,
                            *preset_args,
                            "-c:a",
                            "aac",
                            "-b:a",
                            "192k",
                            "-ar",
                            "44100",
                            "-ac",
                            "2",
                            str(sc["clip"]),
                        ],
                        check=True,
                        timeout=180,
                    )
            concat_txt = tmp_dir / "concat.txt"
            concat_txt.write_text(
                "\n".join(f"file '{sc['clip'].as_posix()}'" for sc in scenes),
                encoding="utf-8",
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(concat_txt),
                    "-c",
                    "copy",
                    "-movflags",
                    "+faststart",
                    str(raw_mp4),
                ],
                check=True,
                timeout=120,
            )
            actual_dur = self._probe_duration(raw_mp4)
            if strict_duration and actual_dur < target_dur - 0.15:
                pad_extra = round(target_dur - actual_dur, 2)
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-i",
                        str(raw_mp4),
                        "-vf",
                        f"tpad=stop_mode=clone:stop_duration={pad_extra:.2f}",
                        "-af",
                        f"apad=pad_dur={pad_extra:.2f}",
                        "-t",
                        f"{target_dur:.2f}",
                        "-c:v",
                        codec,
                        *preset_args,
                        "-c:a",
                        "aac",
                        "-b:a",
                        "192k",
                        "-movflags",
                        "+faststart",
                        str(out_mp4),
                    ],
                    check=True,
                    timeout=120,
                )
                return out_mp4, float(target_dur)
            raw_mp4.replace(out_mp4)
            return out_mp4, round(actual_dur, 1)

    """ [Block (4) End : TTS, Audio Probe, Post Card & Video Render Pipeline]"""


""" [Block (3) End : VideoEngine Init, Fonts, RTL Shaping & Frame Rendering]"""
