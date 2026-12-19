"""[Block (1) Start : Headless Multi-API Engine v12 (3-Tier Sprite Stack + 2D Motion Sprites + Real Arabic/Reciter + Channel Isolation)]"""

import asyncio
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

import arabic_reshaper
from bidi.algorithm import get_display
import edge_tts
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from omnicreator.data.autonomy_store import AutonomyStore
from omnicreator.production.hub import PhysicsField25D

ENV_FILE = Path(r"C:\SandBox\Projects\.env")
OUT_DIR = Path("outputs") / "sandbox"
SPRITE_ROOT = OUT_DIR / "sprites"
OUT_DIR.mkdir(parents=True, exist_ok=True)
SPRITE_ROOT.mkdir(parents=True, exist_ok=True)

_ROOT = Path(__file__).resolve().parent
AMIRI_FONT_CANDIDATES = [
    _ROOT / "Amiri" / "Amiri-Bold.ttf",
    _ROOT / "Amiri" / "Amiri-Regular.ttf",
    Path("Amiri") / "Amiri-Bold.ttf",
    Path("Amiri") / "Amiri-Regular.ttf",
]

WIDTH, HEIGHT = 1080, 1920
FPS = 30
TRANSITION_SEC = 0.24
KEEP_LAST_VIDEOS = 3

STOP_WORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "into",
    "over",
    "under",
    "about",
    "your",
    "that",
    "this",
    "their",
    "they",
    "them",
    "are",
    "was",
    "were",
    "have",
    "has",
    "had",
    "not",
    "but",
    "all",
    "can",
    "will",
    "just",
    "now",
    "wearing",
    "holding",
    "tiny",
    "giant",
    "classic",
    "vintage",
    "retro",
    "scene",
    "background",
    "style",
    "cartoon",
    "animated",
    "create",
    "make",
    "show",
    "trailer",
    "meaning",
    "video",
    "side",
    "inside",
    "around",
    "transparent",
    "png",
    "sprite",
    "vector",
    "clipart",
    "what",
    "who",
    "how",
    "why",
    "when",
    "where",
    "first",
    "last",
    "new",
    "best",
    "old",
    "shorts",
    "islamify",
    "ai",
    "quran",
    "surah",
    "ayah",
    "reflections",
}

BOILERPLATE_PHRASES = (
    "take a moment for a calm reminder",
    "in this video",
    "subscribe for more",
    "follow for more",
)

USER_AGENT = "OmniCoreHeadless/12.0 (https://github.com/adnaanzshah/omnicore)"


def resolve_content_format(content_type: str) -> Tuple[str, str, int, int]:
    ct = (content_type or "").strip().lower()
    if ct == "short":
        return "short", "9:16", 1080, 1920
    if ct == "video":
        return "video", "16:9", 1920, 1080
    raise ValueError(
        f"Invalid content_type '{content_type}'. Must be strictly 'short' (9:16) or 'video' (16:9)."
    )


def sanitize_spoken_text(text: str, extra_strip: Tuple[str, ...] = ()) -> str:
    cleaned = re.sub(r"https?://\S+", "", text or "")
    cleaned = re.sub(r"#\w+", "", cleaned)
    cleaned = re.sub(
        r"\b(?:Meaning of|Surah\s+[A-Za-z\-]+)\s*\([^)]*\)",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\b\d{1,3}:\d{1,3}(?:-\d{1,3})?\b", "", cleaned)
    cleaned = cleaned.replace("|", " ")
    for tok in ("islamify-ai", "islamify-reflections", "islamify", *extra_strip):
        if tok:
            cleaned = re.sub(re.escape(tok), "", cleaned, flags=re.IGNORECASE)
    for bp in BOILERPLATE_PHRASES:
        cleaned = re.sub(re.escape(bp), "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,-–—")
    return cleaned


def load_env_file(env_path: Path = ENV_FILE) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def get_gemini_keys() -> List[str]:
    keys: List[str] = []
    for var in ["GEMINI_API_KEY"] + [f"GEMINI_API_KEY_{i}" for i in range(1, 11)]:
        val = os.environ.get(var, "").strip()
        if val and val not in keys:
            keys.append(val)
    return keys


class SpriteStackManager:
    """
    Channel-isolated 3-tier sprite stack:
      stack_0 (fresh) -> stack_1 (used once) -> stack_2 (used twice) -> recycle to stack_0.
    Ensures every sprite in stack_0 is used before any sprite is reused.
    """

    def __init__(self, channel_slug: str = "default") -> None:
        safe_slug = (
            re.sub(r"[^a-z0-9_-]+", "_", (channel_slug or "default").lower()).strip("_")
            or "default"
        )
        self.base_dir = SPRITE_ROOT / safe_slug
        self.stacks = [
            self.base_dir / "stack_0",
            self.base_dir / "stack_1",
            self.base_dir / "stack_2",
        ]
        for s in self.stacks:
            s.mkdir(parents=True, exist_ok=True)
        self.audit_and_clean()

    @staticmethod
    def _file_hash(path: Path) -> str:
        return hashlib.md5(path.read_bytes()).hexdigest()

    @staticmethod
    def extract_keywords(query: str, max_words: int = 4) -> List[str]:
        tokens = re.findall(r"[a-z0-9]+", (query or "").lower())
        meaningful = [t for t in tokens if len(t) > 2 and t not in STOP_WORDS]
        return meaningful[:max_words] if meaningful else tokens[:max_words]

    def audit_and_clean(self) -> None:
        seen_hashes: Dict[str, Path] = {}
        for s_dir in self.stacks:
            for f in sorted(s_dir.glob("*")):
                if not f.is_file() or f.suffix.lower() not in (
                    ".jpg",
                    ".jpeg",
                    ".png",
                    ".webp",
                ):
                    continue
                if f.stat().st_size < 4_000:
                    f.unlink(missing_ok=True)
                    continue
                h = self._file_hash(f)
                if h in seen_hashes:
                    f.unlink(missing_ok=True)
                else:
                    seen_hashes[h] = f

    def _list_stack(self, idx: int) -> List[Path]:
        return [
            f
            for f in sorted(self.stacks[idx].glob("*"))
            if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
        ]

    def _promote_file(self, path: Path, from_idx: int) -> Path:
        next_idx = (from_idx + 1) % 3
        dst = self.stacks[next_idx] / path.name
        if dst.exists():
            dst = (
                self.stacks[next_idx]
                / f"{path.stem}_{random.randint(100, 999)}{path.suffix}"
            )
        try:
            shutil.move(str(path), str(dst))
            return dst
        except Exception:
            return path

    def pop_next_background(self, used_hashes: set) -> Optional[Path]:
        for s_idx in range(3):
            candidates = self._list_stack(s_idx)
            random.shuffle(candidates)
            for f in candidates:
                h = self._file_hash(f)
                if h not in used_hashes:
                    used_hashes.add(h)
                    return self._promote_file(f, s_idx)
        return None

    def create_2d_overlay_sprite(
        self, seed_key: str, accent: Tuple[int, int, int]
    ) -> Path:
        rng = random.Random(hash(seed_key) & 0xFFFFFFFF)
        size = 220
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        cx, cy = size // 2, size // 2
        shape = rng.choice(["crescent", "orb", "diamond", "ring", "starburst"])
        if shape == "crescent":
            draw.ellipse([cx - 56, cy - 56, cx + 56, cy + 56], fill=(*accent, 190))
            draw.ellipse([cx - 32, cy - 68, cx + 76, cy + 44], fill=(0, 0, 0, 0))
        elif shape == "orb":
            for r in range(78, 8, -10):
                a = int(20 + (1.0 - r / 78.0) * 140)
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*accent, a))
        elif shape == "diamond":
            for r in range(72, 14, -12):
                a = int(28 + (1.0 - r / 72.0) * 145)
                draw.polygon(
                    [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)],
                    outline=(*accent, a),
                    width=3,
                )
        elif shape == "ring":
            for r, a in ((74, 90), (54, 150), (34, 210)):
                draw.ellipse(
                    [cx - r, cy - r, cx + r, cy + r], outline=(*accent, a), width=4
                )
        else:
            for i in range(8):
                ang = math.radians(i * 45 + rng.randint(-8, 8))
                r = rng.randint(46, 86)
                draw.line(
                    [
                        (cx, cy),
                        (cx + int(r * math.cos(ang)), cy + int(r * math.sin(ang))),
                    ],
                    fill=(*accent, 165),
                    width=4,
                )
        img = img.filter(ImageFilter.GaussianBlur(radius=0.8))
        out = self.stacks[0] / f"sprite2d_{abs(hash(seed_key)) % 999999}.png"
        img.save(str(out), "PNG")
        return out

    def add_downloaded(
        self, raw_bytes: bytes, slug: str, ext: str, used_hashes: set
    ) -> Optional[Path]:
        if len(raw_bytes) < 12_000:
            return None
        h = hashlib.md5(raw_bytes).hexdigest()
        if h in used_hashes:
            return None
        out = self.stacks[0] / f"{slug}_{h[:8]}{ext}"
        try:
            out.write_bytes(raw_bytes)
            with Image.open(out) as im:
                im.verify()
            with Image.open(out) as im:
                if im.size[0] < 420 or im.size[1] < 320:
                    out.unlink(missing_ok=True)
                    return None
            used_hashes.add(h)
            return self._promote_file(out, 0)
        except Exception:
            out.unlink(missing_ok=True)
            return None


def cleanup_old_outputs(keep_last: int = KEEP_LAST_VIDEOS) -> None:
    mp4s = sorted(OUT_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old_mp4 in mp4s[keep_last:]:
        try:
            old_mp4.unlink()
        except OSError:
            pass
    for child in OUT_DIR.iterdir():
        if child.is_dir() and child.name != "sprites":
            shutil.rmtree(child, ignore_errors=True)


def ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2


def clean_topic_phrase(prompt: str) -> str:
    cleaned = sanitize_spoken_text(prompt)
    cleaned = re.sub(
        r"\s+in\s+\d+\s*(?:sec|secs|second|seconds)\b", "", cleaned, flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r"^(?:explain|tell me about|break down|create|make)\s+(?:a|an)?\s*",
        "",
        cleaned.strip(),
        flags=re.IGNORECASE,
    )
    return " ".join(cleaned.split()).strip(" .?!")


def _discover_gemini_models(api_key: str) -> List[str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    bad_tokens = (
        "tts",
        "embedding",
        "image",
        "audio",
        "aqa",
        "imagen",
        "veo",
        "whisper",
    )
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        lite_models, flash_models, other_models = [], [], []
        for m in data.get("models", []):
            methods = m.get("supportedGenerationMethods") or []
            name = (m.get("name") or "").replace("models/", "")
            if "generateContent" not in methods or any(
                tok in name.lower() for tok in bad_tokens
            ):
                continue
            low = name.lower()
            if "flash-lite" in low:
                lite_models.append(name)
            elif "flash" in low and low != "gemini-flash-latest":
                flash_models.append(name)
            elif low != "gemini-flash-latest":
                other_models.append(name)
        return (lite_models + flash_models + other_models)[:6]
    except Exception:
        return []


def _prompt_derived_beats(
    prompt: str, content_type: str, channel_seed: int = 0
) -> Dict[str, Any]:
    topic = clean_topic_phrase(prompt) or "reflection"
    short_title = " ".join(topic.split()[:4]).title()
    variants = [
        [
            {
                "narration": f"True justice never goes unnoticed in {topic}.",
                "sprite_query": "golden calligraphy arch",
                "camera": "zoom_in",
            },
            {
                "narration": "Every word carries weight beyond what the eye sees.",
                "sprite_query": "mosque dome sunlight",
                "camera": "pan_right",
            },
            {
                "narration": "Accounts are settled with complete precision and clarity.",
                "sprite_query": "night sky stars desert",
                "camera": "zoom_out",
            },
            {
                "narration": "Reflect on what you choose to carry forward.",
                "sprite_query": "lantern warm glow",
                "camera": "pan_left",
            },
        ],
        [
            {
                "narration": f"Pause for a quiet reflection on {topic}.",
                "sprite_query": "islamic geometric pattern",
                "camera": "pan_left",
            },
            {
                "narration": "Stillness opens the heart to wisdom and mercy.",
                "sprite_query": "sunrise desert dunes",
                "camera": "zoom_in",
            },
            {
                "narration": "Small sincere actions outlast loud temporary praise.",
                "sprite_query": "courtyard fountain light",
                "camera": "pan_right",
            },
            {
                "narration": "Carry this light into your day with calm resolve.",
                "sprite_query": "twilight mosque silhouette",
                "camera": "zoom_out",
            },
        ],
    ]
    beats = list(variants[channel_seed % len(variants)])
    if content_type == "video":
        beats.append(
            {
                "narration": "Patience and integrity shape the outcome of every soul.",
                "sprite_query": "sand dunes horizon",
                "camera": "zoom_in",
            }
        )
        beats.append(
            {
                "narration": "May every step ahead be guided with peace.",
                "sprite_query": "calm water reflection",
                "camera": "zoom_out",
            }
        )
    return {
        "title": short_title,
        "content_type": content_type,
        "accent_color": [250, 204, 21] if channel_seed % 2 == 0 else [125, 211, 252],
        "source": "prompt_only_offline",
        "beats": beats,
    }


def generate_beats_with_gemini(
    prompt: str,
    domain: str = "general",
    content_type: str = "short",
    channel_handle: str = "",
) -> Dict[str, Any]:
    load_env_file()
    topic = clean_topic_phrase(prompt) or prompt
    keys = get_gemini_keys()
    channel_seed = sum(ord(c) for c in (channel_handle or "default"))

    is_short = content_type == "short"
    beat_count = "5-beat" if is_short else "7-beat"
    sent_guide = "8-14 words" if is_short else "12-18 words"
    angle = (
        "reflective storytelling"
        if channel_seed % 2 == 0
        else "crisp historical & practical insight"
    )

    if keys:
        sys_prompt = (
            f"You are a viral YouTube {'Shorts' if is_short else 'Video'} scriptwriter.\n"
            f"Topic: {topic}\n"
            f"Domain: {domain}\n"
            f"Channel Style Angle: {angle} (unique seed={channel_seed})\n"
            f"Format: {content_type.upper()} ({'9:16 vertical' if is_short else '16:9 widescreen'})\n"
            f"Write a {beat_count} spoken script with NO hashtags, NO emojis, NO channel names, NO 'in this video', NO repeating sentences.\n"
            f"Each beat narration must be a distinct, natural sentence ({sent_guide}).\n"
            "Each sprite_query must be a UNIQUE, concrete 2-4 word visual search query (no repeating queries).\n"
            "Choose camera from: zoom_in, zoom_out, pan_right, pan_left.\n"
            "Return STRICT JSON:\n"
            f'{{"title": "...", "content_type": "{content_type}", "accent_color": [250, 204, 21], "beats": [{{"narration": "...", "sprite_query": "...", "camera": "zoom_in"}}]}}'
        )
        body = json.dumps(
            {
                "contents": [{"parts": [{"text": sys_prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            }
        ).encode("utf-8")

        for k_idx, api_key in enumerate(keys, start=1):
            for model in _discover_gemini_models(api_key):
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                req = urllib.request.Request(
                    url,
                    data=body,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=18) as resp:
                        raw = json.loads(resp.read().decode("utf-8"))["candidates"][0][
                            "content"
                        ]["parts"][0]["text"]
                    parsed = json.loads(raw)
                    beats = parsed.get("beats") or []
                    seen_narr = set()
                    clean_beats = []
                    for b in beats:
                        n = sanitize_spoken_text(
                            b.get("narration") or "", extra_strip=(channel_handle,)
                        )
                        if not n or n.lower() in seen_narr:
                            continue
                        seen_narr.add(n.lower())
                        clean_beats.append(
                            {
                                "narration": n,
                                "sprite_query": sanitize_spoken_text(
                                    b.get("sprite_query") or topic
                                )
                                or topic,
                                "camera": b.get("camera") or "zoom_in",
                            }
                        )
                    if clean_beats:
                        parsed["beats"] = clean_beats
                        parsed["content_type"] = content_type
                        parsed["source"] = f"gemini:{model} (key #{k_idx})"
                        return parsed
                except Exception:
                    continue

    return _prompt_derived_beats(prompt, content_type, channel_seed=channel_seed)


def _download_image_bytes(url: str) -> Optional[bytes]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=12) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "image" not in ctype and not any(
                url.lower().split("?")[0].endswith(e)
                for e in (".png", ".jpg", ".jpeg", ".webp")
            ):
                return None
            return resp.read()
    except Exception:
        return None


def _search_serper_google_images(query: str, max_results: int = 10) -> List[str]:
    api_key = os.environ.get("SERPER_API_KEY", "").strip()
    if not api_key:
        return []
    try:
        body = json.dumps({"q": query, "num": max_results}).encode("utf-8")
        req = urllib.request.Request(
            "https://google.serper.dev/images",
            data=body,
            headers={
                "X-API-KEY": api_key,
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [
            item.get("imageUrl", "")
            for item in data.get("images", [])
            if item.get("imageUrl")
        ]
    except Exception:
        return []


def _search_pixabay_images(query: str, max_results: int = 10) -> List[str]:
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        return []
    try:
        q = urllib.parse.quote(query)
        orientation = "vertical" if HEIGHT > WIDTH else "horizontal"
        url = f"https://pixabay.com/api/?key={api_key}&q={q}&image_type=all&orientation={orientation}&safesearch=true&per_page={max_results}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [
            h.get("largeImageURL") or h.get("webformatURL", "")
            for h in data.get("hits", [])
            if h.get("largeImageURL") or h.get("webformatURL")
        ]
    except Exception:
        return []


def _search_unsplash_images(query: str, max_results: int = 10) -> List[str]:
    api_key = os.environ.get("UNSPLASH_ACCESS_KEY", "").strip()
    if not api_key:
        return []
    try:
        q = urllib.parse.quote(query)
        orientation = "portrait" if HEIGHT > WIDTH else "landscape"
        url = f"https://api.unsplash.com/search/photos?query={q}&orientation={orientation}&per_page={max_results}"
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Client-ID {api_key}", "User-Agent": USER_AGENT},
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [
            r.get("urls", {}).get("regular", "")
            for r in data.get("results", [])
            if r.get("urls", {}).get("regular")
        ]
    except Exception:
        return []


def _search_openverse_images(query: str, max_results: int = 10) -> List[str]:
    try:
        q = urllib.parse.quote(query)
        api_url = f"https://api.openverse.org/v1/images/?q={q}&page_size={max_results}"
        req = urllib.request.Request(api_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [r.get("url", "") for r in data.get("results", []) if r.get("url")]
    except Exception:
        return []


def _search_wikimedia_images(query: str, max_results: int = 10) -> List[str]:
    try:
        q = urllib.parse.quote(query)
        api_url = (
            "https://commons.wikimedia.org/w/api.php"
            f"?action=query&generator=search&gsrsearch={q}&gsrnamespace=6"
            f"&gsrlimit={max_results}&prop=imageinfo&iiprop=url|mime|size&iiurlwidth=1280&format=json"
        )
        req = urllib.request.Request(api_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        urls: List[str] = []
        for p in (data.get("query") or {}).get("pages", {}).values():
            info = (p.get("imageinfo") or [{}])[0]
            mime = info.get("mime", "")
            img_url = info.get("thumburl") or info.get("url")
            if img_url and mime in ("image/jpeg", "image/png"):
                urls.append(img_url)
        return urls
    except Exception:
        return []


def get_active_image_providers() -> List[Tuple[str, Callable[[str], List[str]], str]]:
    pool: List[Tuple[str, Callable[[str], List[str]], str]] = []
    if os.environ.get("SERPER_API_KEY", "").strip():
        pool.append(("Serper", _search_serper_google_images, "anchor"))
    if os.environ.get("PIXABAY_API_KEY", "").strip():
        pool.append(("Pixabay", _search_pixabay_images, "base"))
    if os.environ.get("UNSPLASH_ACCESS_KEY", "").strip():
        pool.append(("Unsplash", _search_unsplash_images, "base"))
    pool.append(("Openverse", _search_openverse_images, "base"))
    pool.append(("Wikimedia", _search_wikimedia_images, "short"))
    return pool


def fetch_beat_visual(
    query: str,
    idx: int,
    used_hashes: set,
    topic_anchor: str,
    providers: List[Tuple[str, Callable[[str], List[str]], str]],
    stack_mgr: SpriteStackManager,
) -> Optional[Path]:
    """Downloads a fresh image into stack_0 (rotating providers per beat) or pops from the 3-tier sprite stack."""
    kws = stack_mgr.extract_keywords(query, max_words=4)
    base_q = " ".join(kws) or query
    anchor_q = (
        f"{topic_anchor} {base_q}"
        if topic_anchor.lower() not in base_q.lower()
        else base_q
    )
    short_q = kws[0] if kws else base_q
    slug = "_".join(kws)[:32] or f"scene_{idx}"
    q_map = {"anchor": anchor_q, "base": base_q, "short": short_q}

    n = len(providers)
    start = idx % n
    ordered = providers[start:] + providers[:start]

    for label, fn, q_mode in ordered:
        q_str = q_map[q_mode]
        for url in fn(q_str):
            raw = _download_image_bytes(url)
            if not raw:
                continue
            ext = ".png" if ".png" in url.lower().split("?")[0] else ".jpg"
            saved = stack_mgr.add_downloaded(raw, f"{slug}_{idx}", ext, used_hashes)
            if saved:
                print(
                    f"  [visual {idx + 1}] {label} '{q_str}' -> stack/{saved.parent.name}/{saved.name}"
                )
                return saved

    popped = stack_mgr.pop_next_background(used_hashes)
    if popped:
        print(
            f"  [visual {idx + 1}] Stack rotate -> {popped.parent.name}/{popped.name}"
        )
        return popped

    return None


def make_fullbleed_frame(
    img_path: Optional[Path], accent: Tuple[int, int, int], beat_idx: int
) -> Image.Image:
    ow = int(WIDTH * 1.18)
    oh = int(HEIGHT * 1.18)
    if img_path and img_path.exists():
        try:
            src = Image.open(img_path).convert("RGB")
            base = ImageOps.fit(src, (ow, oh), method=Image.LANCZOS)
            return ImageEnhance.Contrast(base).enhance(1.08)
        except Exception:
            pass

    base = Image.new("RGB", (ow, oh), (10, 14, 26))
    draw = ImageDraw.Draw(base)
    ar, ag, ab = accent
    shift = (beat_idx * 41) % 95
    for y in range(oh):
        t = y / float(oh)
        r = int(10 + shift * 0.35 + ar * 0.16 * (1.0 - t))
        g = int(14 + shift * 0.25 + ag * 0.14 * (1.0 - t))
        b = int(26 + shift * 0.45 + ab * 0.18 * (1.0 - t))
        draw.line(
            [(0, y), (ow, y)],
            fill=(max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b))),
        )
    return base


def build_bottom_vignette() -> Image.Image:
    vig = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(vig)
    start_y = int(HEIGHT * 0.50)
    for y in range(start_y, HEIGHT):
        t = (y - start_y) / float(HEIGHT - start_y)
        alpha = int(215 * (t**1.35))
        draw.line([(0, y), (WIDTH, y)], fill=(0, 0, 0, alpha))
    return vig


def load_font(size: int) -> ImageFont.ImageFont:
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "impact.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def load_arabic_font(size: int) -> ImageFont.ImageFont:
    for cand in AMIRI_FONT_CANDIDATES:
        if cand.exists():
            try:
                return ImageFont.truetype(str(cand), size)
            except Exception:
                continue
    return load_font(size)


def reshape_arabic(text: str) -> str:
    try:
        from PIL import features

        if features.check("raqm"):
            return text
    except Exception:
        pass
    return get_display(arabic_reshaper.reshape(text), base_dir="R")


def draw_arabic_overlay(
    draw: ImageDraw.ImageDraw, arabic_text: str, accent: Tuple[int, int, int]
) -> None:
    if not arabic_text:
        return
    max_w = int(WIDTH * 0.86)
    font_size = 70 if HEIGHT > WIDTH else 58
    while font_size >= 34:
        font = load_arabic_font(font_size)
        shaped = reshape_arabic(arabic_text)
        bbox = draw.textbbox((0, 0), shaped, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            break
        font_size -= 6
    font = load_arabic_font(font_size)
    words = arabic_text.split()
    lines, cur = [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if (
            draw.textbbox((0, 0), reshape_arabic(test), font=font)[2] <= max_w
            or not cur
        ):
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    line_h = int(font_size * 1.45)
    start_y = int(HEIGHT * (0.28 if HEIGHT > WIDTH else 0.22))
    for i, ln in enumerate(lines[:4]):
        shaped = reshape_arabic(ln)
        bbox = draw.textbbox((0, 0), shaped, font=font)
        x = (WIDTH - (bbox[2] - bbox[0])) // 2
        y = start_y + i * line_h
        draw.text(
            (x, y),
            shaped,
            font=font,
            fill=(255, 250, 235),
            stroke_width=4,
            stroke_fill=(0, 0, 0),
        )
    draw.rectangle(
        [int(WIDTH * 0.38), start_y - 24, int(WIDTH * 0.62), start_y - 18], fill=accent
    )


def draw_safe_karaoke_captions(
    draw: ImageDraw.ImageDraw,
    words: List[str],
    active_idx: int,
    accent: Tuple[int, int, int],
) -> None:
    if not words:
        return
    is_vertical = HEIGHT > WIDTH
    chunk_size = 3 if is_vertical else 6
    max_line_w = int(WIDTH * 0.84)
    chunk_start = (active_idx // chunk_size) * chunk_size
    chunk = [w.upper() for w in words[chunk_start : chunk_start + chunk_size]]
    local_active = active_idx - chunk_start

    font_size = 74 if is_vertical else 58
    space_w = 20
    while font_size >= 38:
        font = load_font(font_size)
        widths = [draw.textbbox((0, 0), w, font=font)[2] for w in chunk]
        total_w = sum(widths) + space_w * max(0, len(chunk) - 1)
        if total_w <= max_line_w:
            break
        font_size -= 6

    font = load_font(font_size)
    widths = [draw.textbbox((0, 0), w, font=font)[2] for w in chunk]
    total_w = sum(widths) + space_w * max(0, len(chunk) - 1)
    if total_w > max_line_w and len(chunk) > 2:
        mid = len(chunk) // 2
        lines = [(chunk[:mid], 0), (chunk[mid:], mid)]
    else:
        lines = [(chunk, 0)]

    base_y = int(HEIGHT * (0.73 if is_vertical else 0.79))
    line_h = font_size + 18
    for l_idx, (line_words, offset) in enumerate(lines):
        lw = [draw.textbbox((0, 0), w, font=font)[2] for w in line_words]
        ltw = sum(lw) + space_w * max(0, len(line_words) - 1)
        x = (WIDTH - ltw) // 2
        y = base_y + l_idx * line_h
        for i, word in enumerate(line_words):
            color = accent if (offset + i) == local_active else (255, 255, 255)
            draw.text(
                (x, y),
                word,
                font=font,
                fill=color,
                stroke_width=7,
                stroke_fill=(0, 0, 0),
            )
            x += lw[i] + space_w


async def synth_audio(text: str, voice: str, out_mp3: Path) -> None:
    spoken = sanitize_spoken_text(text) or "Calm reflection."
    await edge_tts.Communicate(spoken, voice).save(str(out_mp3))


def get_duration(path: Path) -> float:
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
    )
    try:
        return max(1.8, float(res.stdout.strip()))
    except Exception:
        return 3.0


def render_camera_crop(overscan: Image.Image, camera: str, bt: float) -> Image.Image:
    et = ease_in_out_cubic(bt)
    ow, oh = overscan.size
    if camera == "zoom_out":
        scale = 1.0 - 0.12 * et
        cw, ch = int(WIDTH / scale), int(HEIGHT / scale)
        cx, cy = (ow - cw) // 2, (oh - ch) // 2
    elif camera == "pan_right":
        cw, ch = WIDTH + 24, HEIGHT + 40
        cx = int((ow - cw) * et)
        cy = (oh - ch) // 2
    elif camera == "pan_left":
        cw, ch = WIDTH + 24, HEIGHT + 40
        cx = int((ow - cw) * (1.0 - et))
        cy = (oh - ch) // 2
    else:
        scale = 0.88 + 0.12 * et
        cw, ch = int(WIDTH / scale), int(HEIGHT / scale)
        cx, cy = (ow - cw) // 2, (oh - ch) // 2
    cx = max(0, min(ow - cw, cx))
    cy = max(0, min(oh - ch, cy))
    return overscan.crop((cx, cy, cx + cw, cy + ch)).resize(
        (WIDTH, HEIGHT), Image.BILINEAR
    )


def composite_moving_sprites(
    frame_rgba: Image.Image,
    sprite_imgs: List[Image.Image],
    t_sec: float,
    beat_idx: int,
) -> None:
    """Smoothly drifts and gently bobs 2 floating RGBA sprites per beat."""
    for s_i, sp in enumerate(sprite_imgs):
        phase = beat_idx * 1.7 + s_i * 2.9
        speed = 0.55 + 0.25 * s_i
        sw, sh = sp.size
        cx = int(
            WIDTH * (0.22 + 0.56 * s_i)
            + math.sin(t_sec * speed + phase) * (WIDTH * 0.16)
        )
        cy = int(
            HEIGHT * (0.22 + 0.36 * s_i)
            + math.cos(t_sec * (speed * 0.85) + phase) * (HEIGHT * 0.08)
        )
        rot_angle = math.sin(t_sec * 0.7 + phase) * 9.0
        rotated = sp.rotate(rot_angle, resample=Image.BILINEAR, expand=False)
        frame_rgba.alpha_composite(rotated, dest=(cx - sw // 2, cy - sh // 2))


def generate_media(
    prompt: str,
    content_type: str = "short",
    domain: str = "general",
    voice: str = "en-US-AndrewNeural",
    channel_handle: str = "",
    ayah_data: Optional[Dict[str, Any]] = None,
    quran_api: Any = None,
    reciter: str = "ar.mahermuaiqly",
) -> Path:
    global WIDTH, HEIGHT
    load_env_file()
    ct, fmt, WIDTH, HEIGHT = resolve_content_format(content_type)

    channel_slug = (
        re.sub(
            r"[^a-z0-9_-]+", "_", (channel_handle or "default").lstrip("@").lower()
        ).strip("_")
        or "default"
    )
    stack_mgr = SpriteStackManager(channel_slug=channel_slug)
    topic_clean = clean_topic_phrase(prompt) or prompt
    slug = re.sub(r"[^a-z0-9]+", "_", topic_clean.lower()).strip("_")[:28] or ct
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    run_id = f"{channel_slug}_{ct}_{slug}_{stamp}"
    work_dir = OUT_DIR / run_id
    work_dir.mkdir(parents=True, exist_ok=True)

    providers = get_active_image_providers()
    print(
        f"[engine-v12] Channel={channel_slug} | Type={ct.upper()} ({fmt}) | Providers={[p[0] for p in providers]}"
    )

    plan = generate_beats_with_gemini(
        prompt, domain=domain, content_type=ct, channel_handle=channel_handle
    )
    beats = list(plan.get("beats") or [])
    raw_accent = plan.get("accent_color") or [250, 204, 21]
    accent = (
        int(raw_accent[0]) if len(raw_accent) > 0 else 250,
        int(raw_accent[1]) if len(raw_accent) > 1 else 204,
        int(raw_accent[2]) if len(raw_accent) > 2 else 21,
    )

    store = AutonomyStore()
    row_id = store.log_gemini(
        domain,
        f"engine_v12_{channel_slug}_{ct}",
        prompt,
        json.dumps(plan, ensure_ascii=False),
    )
    print(f"[db] Logged to data/studio.db (gemini_history id={row_id})")

    # Insert real Arabic verse + reciter beat when ayah_data is provided
    has_arabic = bool(ayah_data and (ayah_data.get("arabic") or "").strip())
    if has_arabic and len(beats) >= 1:
        arabic_beat = {
            "narration": "",
            "arabic": str(ayah_data.get("arabic", "")).strip(),
            "surah": int(ayah_data.get("surah") or 0),
            "ayah": int(ayah_data.get("ayah") or 0),
            "sprite_query": f"{ayah_data.get('surah_name', 'mosque')} calligraphy",
            "camera": "zoom_in",
            "is_arabic_recitation": True,
        }
        beats.insert(1, arabic_beat)

    # Pre-generate 2 unique floating 2D RGBA sprites per run for smooth motion integration
    sprite_imgs: List[Image.Image] = []
    for sp_idx in range(2):
        sp_path = stack_mgr.create_2d_overlay_sprite(f"{run_id}_sp_{sp_idx}", accent)
        sp_img = Image.open(sp_path).convert("RGBA")
        sprite_imgs.append(sp_img)

    prepared, audio_files = [], []
    used_hashes: set = set()
    total_dur = 0.0

    for i, beat in enumerate(beats):
        is_ar_rec = bool(beat.get("is_arabic_recitation"))
        narration = (
            ""
            if is_ar_rec
            else (
                sanitize_spoken_text(
                    beat.get("narration") or "", extra_strip=(channel_handle,)
                )
                or f"Reflection on {topic_clean}."
            )
        )
        query = (
            sanitize_spoken_text(beat.get("sprite_query") or topic_clean) or topic_clean
        )
        camera = beat.get("camera") or ("zoom_in" if i % 2 == 0 else "pan_right")
        img_path = fetch_beat_visual(
            query,
            i,
            used_hashes,
            topic_anchor=topic_clean,
            providers=providers,
            stack_mgr=stack_mgr,
        )
        overscan = make_fullbleed_frame(img_path, accent, i)

        mp3 = work_dir / f"audio_{i:02d}.mp3"
        if (
            is_ar_rec
            and quran_api is not None
            and beat.get("surah")
            and beat.get("ayah")
        ):
            try:
                quran_api.download_ayah_audio(beat["surah"], beat["ayah"], reciter, mp3)
            except Exception as exc:
                print(f"  [reciter] Fallback silent beat ({exc})")
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-loglevel",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        "anullsrc=r=44100:cl=mono",
                        "-t",
                        "3.0",
                        str(mp3),
                    ],
                    check=True,
                )
        else:
            asyncio.run(synth_audio(narration, voice, mp3))

        dur = get_duration(mp3)
        audio_files.append(mp3)
        prepared.append(
            {
                "overscan": overscan,
                "words": narration.split() if narration else [],
                "arabic": beat.get("arabic", ""),
                "camera": camera,
                "dur": dur,
            }
        )
        total_dur += dur

    concat_txt = work_dir / "audio_concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in audio_files),
        encoding="utf-8",
    )
    full_audio = work_dir / "full_audio.m4a"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
            "-c:a",
            "aac",
            str(full_audio),
        ],
        check=True,
    )

    final_mp4 = OUT_DIR / f"{run_id}.mp4"
    ff_cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{WIDTH}x{HEIGHT}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-i",
        str(full_audio),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "19",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "copy",
        "-shortest",
        str(final_mp4),
    ]
    proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
    vignette = build_bottom_vignette()
    physics = PhysicsField25D(width=WIDTH, height=HEIGHT, num_nodes=18)
    trans_frames = max(1, int(TRANSITION_SEC * FPS))

    prev_last_frame: Optional[Image.Image] = None
    global_frame = 0
    for b_idx, item in enumerate(prepared):
        physics.trigger_beat_pulse()
        n_frames = max(1, int(item["dur"] * FPS))
        overscan, words, arabic_txt, camera = (
            item["overscan"],
            item["words"],
            item["arabic"],
            item["camera"],
        )

        for f in range(n_frames):
            bt = f / max(1, n_frames - 1)
            t_sec = global_frame / float(FPS)
            frame = render_camera_crop(overscan, camera, bt)

            if prev_last_frame is not None and f < trans_frames:
                alpha = ease_in_out_cubic(f / float(trans_frames))
                frame = Image.blend(prev_last_frame, frame, alpha)

            frame_rgba = frame.convert("RGBA")
            composite_moving_sprites(frame_rgba, sprite_imgs, t_sec, b_idx)
            frame_rgba.alpha_composite(vignette)
            canvas = frame_rgba.convert("RGB")
            draw = ImageDraw.Draw(canvas)

            if arabic_txt:
                draw_arabic_overlay(draw, arabic_txt, accent)
            if words:
                active_idx = min(len(words) - 1, int(bt * len(words)))
                draw_safe_karaoke_captions(draw, words, active_idx, accent)

            assert proc.stdin is not None
            proc.stdin.write(canvas.tobytes())
            if f == n_frames - 1:
                prev_last_frame = render_camera_crop(overscan, camera, bt)
            global_frame += 1

    assert proc.stdin is not None
    proc.stdin.close()
    proc.wait()

    shutil.rmtree(work_dir, ignore_errors=True)
    cleanup_old_outputs(keep_last=KEEP_LAST_VIDEOS)
    print(f"\n[DONE] Clean {ct.upper()} ({fmt}) saved to: {final_mp4.resolve()}")
    return final_mp4


def generate_with_fallback(
    prompt: str,
    content_type: str = "short",
    domain: str = "general",
    channel_handle: str = "",
    ayah_data: Optional[Dict[str, Any]] = None,
    quran_api: Any = None,
    reciter: str = "ar.mahermuaiqly",
) -> Path:
    ct, fmt, w, h = resolve_content_format(content_type)
    try:
        return generate_media(
            prompt=prompt,
            content_type=ct,
            domain=domain,
            channel_handle=channel_handle,
            ayah_data=ayah_data,
            quran_api=quran_api,
            reciter=reciter,
        )
    except Exception as exc:
        print(
            f"[fallback] Primary v12 engine failed ({exc}) -> legacy VideoEngine ({fmt}, {w}x{h})."
        )
        from omnicreator.production.video_engine import VideoEngine

        engine = VideoEngine()
        res = engine.entry_point(
            prompt=prompt, content_type=ct, aspect_ratio=fmt, width=w, height=h
        )
        out_path = res.get("output_path") if isinstance(res, dict) else res
        return Path(str(out_path))


def main() -> None:
    args = sys.argv[1:]
    content_type = "short"
    if "--type" in args:
        idx = args.index("--type")
        if idx + 1 < len(args):
            content_type = args[idx + 1].strip().lower()
            del args[idx : idx + 2]
    elif "--format" in args:
        idx = args.index("--format")
        if idx + 1 < len(args):
            raw_fmt = args[idx + 1].strip()
            content_type = "video" if raw_fmt == "16:9" else "short"
            del args[idx : idx + 2]

    resolve_content_format(content_type)
    prompt = " ".join(args).strip() if args else input("Enter prompt: ").strip()
    if not prompt:
        sys.exit(1)

    generate_with_fallback(prompt=prompt, content_type=content_type, domain="general")


if __name__ == "__main__":
    main()


""" [Block (1) End : Headless Multi-API Engine v12 (3-Tier Sprite Stack + 2D Motion Sprites + Real Arabic/Reciter + Channel Isolation)]"""
