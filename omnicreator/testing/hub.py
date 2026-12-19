"""[Block (1) Start : Testing Hub]"""

from typing import Any, Dict

from omnicreator.testing.simulator import (
    IslamifySimulator,
    SimulatorUtils,
    get_sample_video_path,
    is_external_broll_enabled,
    is_real_api_enabled,
    run_self_test,
)

REGISTRY: Dict[str, Any] = {
    "IslamifySimulator": IslamifySimulator,
    "SimulatorUtils": SimulatorUtils,
    "get_sample_video_path": get_sample_video_path,
    "is_external_broll_enabled": is_external_broll_enabled,
    "is_real_api_enabled": is_real_api_enabled,
    "run_self_test": run_self_test,
}


def entry_point(simulator: IslamifySimulator, **payload: Any) -> Dict[str, Any]:
    return simulator.entry_point(**payload)


def exit_point(status: str = "ok", **payload: Any) -> Dict[str, Any]:
    return {"source": "omnicreator.testing.hub", "status": status, **payload}


""" [Block (1) End : Testing Hub]"""
