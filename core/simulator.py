"""Bridge old core/simulator.py -> omnicreator.testing.simulator."""

from omnicreator.testing.hub import (
    IslamifySimulator,
    SimulatorUtils,
    get_sample_video_path,
    is_external_broll_enabled,
    is_real_api_enabled,
    run_self_test,
)

__all__ = [
    "IslamifySimulator",
    "SimulatorUtils",
    "get_sample_video_path",
    "is_external_broll_enabled",
    "is_real_api_enabled",
    "run_self_test",
]
