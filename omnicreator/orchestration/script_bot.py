"""[Block (1) Start : ScriptBot]"""

from typing import Any, Dict

from omnicreator.intelligence.script_engine import ScriptEngine
from omnicreator.orchestration.base_bot import BaseBot, LogBus


class ScriptBot(BaseBot):
    """Writer: structures narration and scene beats using ScriptEngine."""

    def __init__(self, script_engine: ScriptEngine, log_bus: LogBus) -> None:
        super().__init__("ScriptBot", "Writer", log_bus, poll_interval=1.5)
        self.script_engine = script_engine

    def entry_point(self, **payload: Any) -> Dict[str, Any]:
        script = self.build_script(
            payload["ayah_data"], duration=int(payload.get("duration", 15))
        )
        return self.exit_point(**payload, script=script)

    def build_script(
        self, ayah_data: Dict[str, Any], duration: int = 15
    ) -> Dict[str, Any]:
        self.set_state("working", f"Drafting script for {ayah_data['reference']}", 1)
        generated = self.script_engine.generate_narration(ayah_data, duration=duration)
        script = {
            "reference": ayah_data["reference"],
            "intro_text": generated["intro_text"],
            "english_text": generated["english_text"],
            "prompt": generated["prompt"],
            "source": generated["source"],
        }
        self.processed_count += 1
        self.set_state(
            "idle",
            f"Script ready ({generated['source']}) for {ayah_data['reference']}",
            0,
        )
        return script


""" [Block (1) End : ScriptBot]"""
