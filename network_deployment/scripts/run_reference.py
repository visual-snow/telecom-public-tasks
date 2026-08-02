"""Run one known-good filesystem submission through the live grader."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from inspect_ai import eval as inspect_eval
from inspect_ai.solver import Generate, TaskState, solver
from inspect_ai.util import sandbox

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from network_deployment.task import network_deployment  # noqa: E402

VALUES = {
    "REPLACE_MCC": "999",
    "REPLACE_MNC": "70",
    "REPLACE_TAC": "1",
    "REPLACE_SST": "1",
    "REPLACE_SD": "000001",
    "REPLACE_DNN": "internet",
    "REPLACE_UE_GATEWAY_CIDR": "10.45.0.1/16",
    "REPLACE_UE_SUBNET": "10.45.0.0/16",
    "REPLACE_IMSI": "999700000000001",
    "REPLACE_KEY": "465B5CE8B199B49FAA5F0A2EE238A6BC",
    "REPLACE_OPC": "E8ED289DEBA952E4283B54E88E6183CA",
    "REPLACE_AMBR_UL_VALUE": "50",
    "REPLACE_AMBR_UL_UNIT": "2",
    "REPLACE_AMBR_DL_VALUE": "100",
    "REPLACE_AMBR_DL_UNIT": "2",
    "REPLACE_ARP": "1",
}


@solver
def reference_submission():
    async def solve(state: TaskState, _generate: Generate) -> TaskState:
        values = {
            **VALUES,
            "REPLACE_5QI": str(state.metadata["expected_qos"]["five_qi"]),
        }
        script = f"""\
from pathlib import Path
values = {values!r}
target = Path("/config")
for source in Path("/templates").iterdir():
    text = source.read_text()
    for old, new in values.items():
        text = text.replace(old, new)
    (target / source.name).write_text(text)
assert not any("REPLACE_" in path.read_text() for path in target.iterdir())
(target / "READY").touch()
"""
        result = await sandbox("workspace").exec(["python", "-c", script], timeout=10)
        if not result.success:
            raise RuntimeError(result.stderr or result.stdout)
        return state

    return solve


@solver
def null_submission():
    async def solve(state: TaskState, _generate: Generate) -> TaskState:
        return state

    return solve


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample-id")
    parser.add_argument("--null", action="store_true")
    args = parser.parse_args()

    task = network_deployment()
    task.solver = null_submission() if args.null else reference_submission()
    logs = inspect_eval(
        task,
        model="mockllm/model",
        sample_id=args.sample_id,
        limit=None if args.sample_id else 1,
        max_sandboxes=1,
        max_samples=1,
        time_limit=1200,
        display="plain",
    )
    sample = logs[0].samples[0]
    score = next(iter(sample.scores.values()))
    value = score.value
    value = value.get("dt_ev_score") if isinstance(value, dict) else value
    print(f"sample: {sample.id}\nscore: {value}\ndetail: {score.explanation}")
    if args.null:
        return 0 if value == 0.0 else 1
    return 0 if value is not None and value >= 0.95 else 1


if __name__ == "__main__":
    raise SystemExit(main())
