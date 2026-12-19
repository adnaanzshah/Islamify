"""[Block (1) Start : Integrations Hub]"""

from typing import Any, Dict

from omnicreator.integrations import discord_reporter, gemini_helper

REGISTRY: Dict[str, Any] = {
    "discord_reporter": discord_reporter,
    "gemini_helper": gemini_helper,
    "build_publish_timing_text": discord_reporter.build_publish_timing_text,
    "format_discord_message": discord_reporter.format_discord_message,
    "send_discord": discord_reporter.send_discord,
    "update_section": discord_reporter.update_section,
    "GEMINI_MODE": gemini_helper.GEMINI_MODE,
    "generate_batch_ideas_and_broll_prompts": gemini_helper.generate_batch_ideas_and_broll_prompts,
}


def entry_point(target: str = "discord", **payload: Any) -> Dict[str, Any]:
    if target == "gemini":
        return gemini_helper.entry_point(**payload)
    return discord_reporter.entry_point(**payload)


def exit_point(status: str = "ok", **payload: Any) -> Dict[str, Any]:
    return {"source": "omnicreator.integrations.hub", "status": status, **payload}


""" [Block (1) End : Integrations Hub]"""
