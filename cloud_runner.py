"""[Block (1) Start : Bridge Old cloud_runner.py -> omnicreator-engine]"""

import argparse
import importlib.util
from pathlib import Path
import sys
from typing import Any, Dict

BASE_DIR = Path(__file__).resolve().parent
ENGINE_CANDIDATES = [
    BASE_DIR.parent
    / "omnicreator-engine",  # Local sibling folder & GitHub Actions workspace
    BASE_DIR / "omnicreator-engine",
]

for _cand in ENGINE_CANDIDATES:
    if _cand.exists() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

_TARGET = next(
    (
        c / "cloud_runner.py"
        for c in ENGINE_CANDIDATES
        if (c / "cloud_runner.py").exists()
    ),
    None,
)
if _TARGET is None:
    raise FileNotFoundError(
        "Could not locate omnicreator-engine/cloud_runner.py. "
        "Ensure omnicreator-engine sits next to Islamify or is checked out in GitHub Actions."
    )

_spec = importlib.util.spec_from_file_location("omnicreator_cloud_runner", str(_TARGET))
_mod = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
assert _spec is not None and _spec.loader is not None
_spec.loader.exec_module(_mod)

run_cloud_batch = _mod.run_cloud_batch
entry_point = _mod.entry_point
exit_point = _mod.exit_point
read_config = _mod.read_config
write_status_to_config = _mod.write_status_to_config
ISSUES = _mod.ISSUES


def bridge_entry(**payload: Any) -> Dict[str, Any]:
    return entry_point(**payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Islamify -> OmniCreator Cloud Runner Bridge"
    )
    parser.add_argument(
        "--count", type=int, default=-1, help="Override UPLOADS_PER_DAY (0-6)"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Render only; skip YouTube upload"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass daily upload limit and run 1 video now",
    )
    args = parser.parse_args()
    run_cloud_batch(
        override_count=args.count, dry_run=args.dry_run, force_run=args.force
    )
""" [Block (1) End : Bridge Old cloud_runner.py -> omnicreator-engine]"""
