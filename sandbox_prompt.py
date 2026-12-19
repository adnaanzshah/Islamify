"""[Block (1) Start : Headless Multi-API Engine v11 (Clean Spoken Script + Per-Beat Unique Visuals + 9:16/16:9 Safe Framing)]"""

import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

import edge_tts
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

from omnicreator.data.autonomy_store import AutonomyStore
from omnicreator.production.hub import PhysicsField25D

ENV_FILE = Path(r"C:\SandBox\Projects\.env")
OUT_DIR = Path("outputs") / "sandbox"
SPRITE_CACHE = OUT_DIR / "sprites"
OUT_DIR.mkdir(parents=True, exist_ok=True)
SPRITE_CACHE.mkdir(parents=True, exist_ok=True)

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
}

BOILERPLATE_PHRASES = (
    "take a moment for a calm reminder",
    "in this video",
    "subscribe for more",
    "follow for more",
)

USER_AGENT = "OmniCoreHeadless/11.2 (https://github.com/adnaanzshah/omnicore)"


def resolve_content_format(content_type: str) -> Tuple[str, str, int, int]:
    """Strictly maps content_type ('short' or 'video') to non-overlapping aspect ratios."""
    ct = (content_type or "").strip().lower()
    if ct == "short":
        return "short", "9:16", 1080, 1920
    if ct == "video":
        return "video", "16:9", 1920, 1080
    raise ValueError(
        f"Invalid content_type '{content_type}'. Must be strictly 'short' (9:16) or 'video' (16:9)."
    )


def sanitize_spoken_text(text: str) -> str:
    """Strips hashtags, URLs, metadata pipes, and boilerplate filler before TTS or captions."""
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
    low = cleaned.lower()
    for bp in BOILERPLATE_PHRASES:
        if bp in low:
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


class SpriteManager:
    """Deduplicates outputs/sandbox/sprites/ by MD5 hash and extracts clean search keywords."""

    @staticmethod
    def _file_hash(path: Path) -> str:
        return hashlib.md5(path.read_bytes()).hexdigest()

    @classmethod
    def audit_and_clean(cls, cache_dir: Path = SPRITE_CACHE) -> None:
        seen_hashes: Dict[str, Path] = {}
        removed = 0
        for f in sorted(cache_dir.glob("*")):
            if not f.is_file() or f.suffix.lower() not in (
                ".jpg",
                ".jpeg",
                ".png",
                ".webp",
            ):
                continue
            if f.stat().st_size < 10_000:
                f.unlink(missing_ok=True)
                removed += 1
                continue
            h = cls._file_hash(f)
            if h in seen_hashes:
                f.unlink(missing_ok=True)
                removed += 1
            else:
                seen_hashes[h] = f
        if removed:
            print(
                f"[sprite-mgr] Cleanup complete: removed {removed} duplicate/tiny sprites."
            )

    @staticmethod
    def extract_keywords(query: str, max_words: int = 4) -> List[str]:
        tokens = re.findall(r"[a-z0-9]+", query.lower())
        meaningful = [t for t in tokens if len(t) > 2 and t not in STOP_WORDS]
        return meaningful[:max_words] if meaningful else tokens[:max_words]

    @classmethod
    def find_local_match(cls, query: str, used_hashes: set) -> Optional[Path]:
        kws = cls.extract_keywords(query, max_words=3)
        if not kws:
            return None
        for f in sorted(SPRITE_CACHE.glob("*")):
            if not f.is_file() or f.suffix.lower() not in (
                ".png",
                ".webp",
                ".jpg",
                ".jpeg",
            ):
                continue
            name_tokens = set(re.findall(r"[a-z0-9]+", f.stem.lower()))
            if all(k in name_tokens for k in kws):
                h = cls._file_hash(f)
                if h not in used_hashes:
                    return f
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


def _prompt_derived_beats(prompt: str, content_type: str) -> Dict[str, Any]:
    topic = clean_topic_phrase(prompt) or "reflection"
    short_title = " ".join(topic.split()[:4]).title()
    beats = [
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
    ]
    if content_type == "video":
        beats.extend(
            [
                {
                    "narration": "Patience and integrity shape the outcome of every soul.",
                    "sprite_query": "sand dunes horizon",
                    "camera": "zoom_in",
                },
                {
                    "narration": "A quiet reminder to stay grounded every single day.",
                    "sprite_query": "calm water reflection",
                    "camera": "zoom_out",
                },
            ]
        )
    return {
        "title": short_title,
        "content_type": content_type,
        "accent_color": [250, 204, 21],
        "source": "prompt_only_offline",
        "beats": beats,
    }


def generate_beats_with_gemini(
    prompt: str, domain: str = "general", content_type: str = "short"
) -> Dict[str, Any]:
    load_env_file()
    topic = clean_topic_phrase(prompt) or prompt
    keys = get_gemini_keys()

    is_short = content_type == "short"
    beat_count = "5-beat" if is_short else "7-beat"
    sent_guide = "8-14 words" if is_short else "12-18 words"

    if keys:
        sys_prompt = (
            f"You are a viral YouTube {'Shorts' if is_short else 'Video'} scriptwriter.\n"
            f"Topic: {topic}\n"
            f"Domain: {domain}\n"
            f"Format: {content_type.upper()} ({'9:16 vertical' if is_short else '16:9 widescreen'})\n"
            f"Write a {beat_count} spoken script with NO hashtags, NO emojis, NO 'in this video', NO repeating sentences.\n"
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
                        n = sanitize_spoken_text(b.get("narration") or "")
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

    return _prompt_derived_beats(prompt, content_type)


def _download_valid_image(
    url: str, out_file: Path, used_hashes: set, min_bytes: int = 12_000
) -> bool:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=12) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "image" not in ctype and not any(
                url.lower().split("?")[0].endswith(e)
                for e in (".png", ".jpg", ".jpeg", ".webp")
            ):
                return False
            raw = resp.read()
        if len(raw) < min_bytes:
            return False
        h = hashlib.md5(raw).hexdigest()
        if h in used_hashes:
            return False
        out_file.write_bytes(raw)
        with Image.open(out_file) as im:
            im.verify()
        with Image.open(out_file) as im:
            if im.size[0] < 420 or im.size[1] < 320:
                out_file.unlink(missing_ok=True)
                return False
        used_hashes.add(h)
        return True
    except Exception:
        out_file.unlink(missing_ok=True)
        return False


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
) -> Optional[Path]:
    """Always prioritizes a UNIQUE image per beat across active providers before reusing any local sprite."""
    kws = SpriteManager.extract_keywords(query, max_words=4)
    base_q = " ".join(kws) or query
    anchor_q = (
        f"{topic_anchor} {base_q}"
        if topic_anchor.lower() not in base_q.lower()
        else base_q
    )
    short_q = kws[0] if kws else base_q
    slug = "_".join(kws)[:36] or f"scene_{idx}"
    q_map = {"anchor": anchor_q, "base": base_q, "short": short_q}

    n = len(providers)
    start = idx % n
    ordered = providers[start:] + providers[:start]

    for label, fn, q_mode in ordered:
        q_str = q_map[q_mode]
        for url in fn(q_str):
            ext = ".png" if ".png" in url.lower().split("?")[0] else ".jpg"
            out_file = SPRITE_CACHE / f"{slug}_{idx}_{label.lower()}{ext}"
            if _download_valid_image(url, out_file, used_hashes):
                print(f"  [visual {idx + 1}] {label} '{q_str}' -> {out_file.name}")
                return out_file

    local_hit = SpriteManager.find_local_match(query, used_hashes)
    if local_hit:
        used_hashes.add(SpriteManager._file_hash(local_hit))
        print(f"  [visual {idx + 1}] Unique local fallback: {local_hit.name}")
        return local_hit

    print(
        f"  [visual {idx + 1}] No unique image for '{base_q}' — using distinct gradient stage."
    )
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
    shift = (beat_idx * 37) % 90
    for y in range(oh):
        t = y / float(oh)
        r = int(10 + shift * 0.35 + ar * 0.15 * (1.0 - t))
        g = int(14 + shift * 0.25 + ag * 0.13 * (1.0 - t))
        b = int(26 + shift * 0.45 + ab * 0.17 * (1.0 - t))
        draw.line(
            [(0, y), (ow, y)],
            fill=(max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b))),
        )
    return base


def build_bottom_vignette() -> Image.Image:
    vig = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(vig)
    start_y = int(HEIGHT * 0.52)
    for y in range(start_y, HEIGHT):
        t = (y - start_y) / float(HEIGHT - start_y)
        alpha = int(210 * (t**1.35))
        draw.line([(0, y), (WIDTH, y)], fill=(0, 0, 0, alpha))
    return vig


def load_font(size: int) -> ImageFont.ImageFont:
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "impact.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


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


def generate_media(
    prompt: str,
    content_type: str = "short",
    domain: str = "general",
    voice: str = "en-US-AndrewNeural",
) -> Path:
    global WIDTH, HEIGHT
    load_env_file()
    ct, fmt, WIDTH, HEIGHT = resolve_content_format(content_type)

    SpriteManager.audit_and_clean()
    topic_clean = clean_topic_phrase(prompt) or prompt
    slug = re.sub(r"[^a-z0-9]+", "_", topic_clean.lower()).strip("_")[:32] or ct
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    run_id = f"{ct}_{slug}_{stamp}"
    work_dir = OUT_DIR / run_id
    work_dir.mkdir(parents=True, exist_ok=True)

    providers = get_active_image_providers()
    print(
        f"[engine-v11] Content type: {ct.upper()} | Format: {fmt} ({WIDTH}x{HEIGHT}) | Providers: {[p[0] for p in providers]}"
    )

    plan = generate_beats_with_gemini(prompt, domain=domain, content_type=ct)
    beats = plan.get("beats") or []
    raw_accent = plan.get("accent_color") or [250, 204, 21]
    accent = (
        int(raw_accent[0]) if len(raw_accent) > 0 else 250,
        int(raw_accent[1]) if len(raw_accent) > 1 else 204,
        int(raw_accent[2]) if len(raw_accent) > 2 else 21,
    )

    store = AutonomyStore()
    row_id = store.log_gemini(
        domain, f"engine_v11_{ct}", prompt, json.dumps(plan, ensure_ascii=False)
    )
    print(f"[db] Logged to data/studio.db (gemini_history id={row_id})")

    prepared, audio_files = [], []
    used_hashes: set = set()
    total_dur = 0.0

    for i, beat in enumerate(beats):
        narration = (
            sanitize_spoken_text(beat.get("narration") or "")
            or f"Reflection on {topic_clean}."
        )
        query = (
            sanitize_spoken_text(beat.get("sprite_query") or topic_clean) or topic_clean
        )
        camera = beat.get("camera") or ("zoom_in" if i % 2 == 0 else "pan_right")
        img_path = fetch_beat_visual(
            query, i, used_hashes, topic_anchor=topic_clean, providers=providers
        )
        overscan = make_fullbleed_frame(img_path, accent, i)

        mp3 = work_dir / f"audio_{i:02d}.mp3"
        asyncio.run(synth_audio(narration, voice, mp3))
        dur = get_duration(mp3)
        audio_files.append(mp3)
        prepared.append(
            {
                "overscan": overscan,
                "words": narration.split(),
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
    for b_idx, item in enumerate(prepared):
        physics.trigger_beat_pulse()
        n_frames = max(1, int(item["dur"] * FPS))
        overscan, words, camera = item["overscan"], item["words"], item["camera"]

        for f in range(n_frames):
            bt = f / max(1, n_frames - 1)
            frame = render_camera_crop(overscan, camera, bt)

            if prev_last_frame is not None and f < trans_frames:
                alpha = ease_in_out_cubic(f / float(trans_frames))
                frame = Image.blend(prev_last_frame, frame, alpha)

            frame_rgba = frame.convert("RGBA")
            frame_rgba.alpha_composite(vignette)
            canvas = frame_rgba.convert("RGB")

            if words:
                active_idx = min(len(words) - 1, int(bt * len(words)))
                draw = ImageDraw.Draw(canvas)
                draw_safe_karaoke_captions(draw, words, active_idx, accent)

            assert proc.stdin is not None
            proc.stdin.write(canvas.tobytes())
            if f == n_frames - 1:
                prev_last_frame = render_camera_crop(overscan, camera, bt)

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
) -> Path:
    ct, fmt, w, h = resolve_content_format(content_type)
    try:
        return generate_media(prompt=prompt, content_type=ct, domain=domain)
    except Exception as exc:
        print(
            f"[fallback] Primary v11 engine failed ({exc}) -> legacy VideoEngine ({fmt}, {w}x{h})."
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


""" [Block (1) End : Headless Multi-API Engine v11 (Clean Spoken Script + Per-Beat Unique Visuals + 9:16/16:9 Safe Framing)]"""
