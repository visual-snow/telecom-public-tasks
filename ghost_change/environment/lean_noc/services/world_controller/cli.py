"""lean-world: harness-side fault injection and world-state stamping."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import faults

STATE = Path("/world/state.json")


def main() -> None:
    parser = argparse.ArgumentParser(prog="lean-world")
    parser.add_argument("action", choices=("inject", "revert"))
    parser.add_argument("fault", choices=sorted(faults.FAULTS))
    args = parser.parse_args()

    faults.apply(args.fault, args.action)

    if STATE.exists():
        state = json.loads(STATE.read_text())
    else:
        # ponytail: offset fixed at 0; wall clock is world clock per the spec,
        # only scripted persona dead-ends carry fictional stamps.
        state = {"world_clock_offset_s": 0, "faults": {}}
    if args.action == "inject":
        state["faults"][args.fault] = {
            "injected_at": datetime.now(UTC).isoformat()
        }
    else:
        state["faults"].pop(args.fault, None)
    STATE.write_text(json.dumps(state, indent=2))


if __name__ == "__main__":
    main()
