"""[Block (1) Start : StudioIntelEngine]"""

from typing import Any, Dict, List

from omnicreator.publishing.seo_engine import SEOEngine


class StudioIntelEngine:
    """Unified embedded YouTube Studio intelligence (SEO, Hooks, Auto-Tags, Signature)."""

    def __init__(self, seo_engine: SEOEngine) -> None:
        self.seo_engine = seo_engine
        self.module_status: str = "active"

    def entry_point(self, **payload: Any) -> Dict[str, Any]:
        """Standardized input gate (select *)."""
        res = self.analyze_and_optimize(
            title=str(payload.get("title", "")),
            description=str(payload.get("description", "")),
            tags=list(payload.get("tags") or []),
            content_type=str(payload.get("content_type", "short")),
        )
        return self.exit_point(**payload, **res)

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        """Standardized output gate (select *)."""
        return {
            "source": "omnicreator.intelligence.studio_intel",
            "status": status,
            **payload,
        }

    def analyze_and_optimize(
        self,
        title: str,
        description: str,
        tags: List[str],
        content_type: str = "short",
    ) -> Dict[str, Any]:
        """Auto-apply studio signature, verify hook/retention cues, and score 0-100."""
        signed_title = self.seo_engine.ensure_signature(
            title, content_type=content_type
        )
        clean_tags = [t.strip() for t in tags if t.strip()]
        sig_plain = (self.seo_engine.SIGNATURE_TAG or "").lstrip("#").strip()
        if sig_plain and sig_plain.lower() not in [t.lower() for t in clean_tags]:
            clean_tags.append(sig_plain)
        if content_type == "short" and "shorts" not in [t.lower() for t in clean_tags]:
            clean_tags.insert(0, "Shorts")

        score_data = self.seo_engine.score(
            title=signed_title,
            description=description,
            tags=clean_tags,
            content_type=content_type,
        )

        hooks_ok: List[str] = []
        if "|" in signed_title or "—" in signed_title or ":" in signed_title:
            hooks_ok.append("Separator Hook")
        if len(signed_title) <= 78:
            hooks_ok.append("Mobile CTR Fit")
        if (
            self.seo_engine.SIGNATURE_TAG
            and self.seo_engine.SIGNATURE_TAG.lower() in signed_title.lower()
        ):
            hooks_ok.append("Stealth Tag Verified")
        if len(clean_tags) >= 8:
            hooks_ok.append("Tag Density OK")

        return {
            "signed_title": signed_title,
            "tags": clean_tags,
            "score": score_data["score"],
            "notes": score_data["notes"],
            "breakdown": score_data["breakdown"],
            "hooks_ok": hooks_ok,
        }


""" [Block (1) End : StudioIntelEngine]"""
