"""[Block (1) Start : Imports & Prompt Template]"""

import os
import re
from typing import Any, Dict, Optional
import requests

MASTER_PROMPT_TEMPLATE = """Write ONLY the spoken English voiceover line for a {duration}-second reflection Short about {title} ({ref}).

Authentic Translation / Source: "{english}"

STRICT RULES:
- Output ONLY the exact words the narrator should say out loud (15 to 22 words max).
- Do NOT include timestamps (like 0-3s), visual directions, colors, camera notes, headings, bullet points, or labels like "Voiceover:" or "Blueprint:".
- Do NOT repeat the title or reference number.
- Stay calm, warm, and faithful to the authentic meaning above.
- Output plain text only, with no quotes around it."""
""" [Block (1) End : Imports & Prompt Template]"""


""" [Block (2) Start : ScriptEngine Class with Entry/Exit]"""


class ScriptEngine:
    """Zero-API-key script generator using local Duck.ai worker with deterministic authentic fallback."""

    def __init__(self, duck_assistant: Optional[Any] = None) -> None:
        self.duck_assistant = duck_assistant
        self.gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    def entry_point(self, **payload: Any) -> Dict[str, Any]:
        """Standardized input gate (select *)."""
        ayah_data = payload["ayah_data"]
        duration = int(payload.get("duration", 15))
        res = self.generate_narration(ayah_data, duration=duration)
        return self.exit_point(**payload, **res)

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        """Standardized output gate (select *)."""
        return {
            "source_module": "omnicreator.intelligence.script_engine",
            "status": status,
            **payload,
        }

    def attach_duck(self, duck_assistant: Any) -> None:
        self.duck_assistant = duck_assistant

    def build_master_prompt(self, ayah_data: Dict[str, Any], duration: int = 15) -> str:
        return MASTER_PROMPT_TEMPLATE.format(
            title=ayah_data.get("surah_name", ""),
            ref=f"{ayah_data.get('surah', '')}:{ayah_data.get('ayah', '')}",
            english=ayah_data.get("english", ""),
            duration=duration,
        )

    @staticmethod
    def _sanitize_spoken_line(text: str, fallback: str) -> str:
        if not text:
            return fallback
        lower = text.lower()
        if any(
            bad in lower
            for bad in (
                "0–3s",
                "0-3s",
                "3–9s",
                "3-9s",
                "blueprint",
                "obsidian black",
                "voiceover:",
                "no music or instruments",
            )
        ):
            return fallback
        cleaned = re.sub(r"^\s*[-*•\d.]+\s*", "", text.strip())
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" \"'")
        return cleaned[:280] if len(cleaned) > 10 else fallback

    def generate_narration(
        self, ayah_data: Dict[str, Any], duration: int = 15
    ) -> Dict[str, str]:
        prompt = self.build_master_prompt(ayah_data, duration)
        clean_intro = "Take a moment for a calm reminder."
        fallback_line = ayah_data.get("english", "")

        if self.duck_assistant is not None and hasattr(self.duck_assistant, "ask_raw"):
            try:
                duck_text = self.duck_assistant.ask_raw(prompt, timeout=35.0)
                spoken = self._sanitize_spoken_line(duck_text, fallback_line)
                if spoken != fallback_line:
                    return {
                        "prompt": prompt,
                        "intro_text": clean_intro,
                        "english_text": spoken,
                        "source": "duck-ai-free",
                    }
            except Exception:
                pass

        if self.gemini_key:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={self.gemini_key}"
                resp = requests.post(
                    url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=12
                )
                if resp.ok:
                    text = (
                        resp.json()
                        .get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [{}])[0]
                        .get("text", "")
                    )
                    spoken = self._sanitize_spoken_line(text, fallback_line)
                    return {
                        "prompt": prompt,
                        "intro_text": clean_intro,
                        "english_text": spoken,
                        "source": "gemini-api",
                    }
            except Exception:
                pass

        return {
            "prompt": prompt,
            "intro_text": clean_intro,
            "english_text": fallback_line,
            "source": "authentic-direct",
        }


""" [Block (2) End : ScriptEngine Class with Entry/Exit]"""
