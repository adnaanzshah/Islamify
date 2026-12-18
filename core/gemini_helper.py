"""Bridge old core/gemini_helper.py -> omnicreator.integrations.gemini_helper."""

from omnicreator.integrations.gemini_helper import (
    GEMINI_MODE,
    entry_point,
    exit_point,
    generate_batch_ideas_and_broll_prompts,
)

__all__ = [
    "GEMINI_MODE",
    "entry_point",
    "exit_point",
    "generate_batch_ideas_and_broll_prompts",
]
