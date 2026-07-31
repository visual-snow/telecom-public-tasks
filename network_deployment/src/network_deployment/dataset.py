"""Build the Inspect dataset from operator-supplied data plus benchmark annotations.

The ``operator/`` folder at the family root holds everything a real operator
would supply (service requests with SLA bounds, provisioned SIM credentials);
``annotations.json`` in this package holds the benchmark-side answer key for
each request. See ``operator/README.md`` for the partner-facing contract.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from inspect_ai.dataset import MemoryDataset, Sample

PACKAGE_ROOT = Path(__file__).resolve().parent
FAMILY_ROOT = PACKAGE_ROOT.parents[1]
DEFAULT_OPERATOR_DIR = FAMILY_ROOT / "operator"
_ANNOTATIONS_PATH = PACKAGE_ROOT / "annotations.json"


def _target(bounds: dict[str, dict[str, float]]) -> str:
    lat, ul, dl = bounds["latency_ms"], bounds["uplink_mbps"], bounds["downlink_mbps"]
    return (
        f"Latency {lat['min']}-{lat['max']}ms, "
        f"Uplink {ul['min']}-{ul['max']}Mbps, "
        f"Downlink {dl['min']}-{dl['max']}Mbps"
    )


def load_subscriber(operator_dir: str | Path | None = None) -> dict[str, str]:
    """Return the first provisioned subscriber from the operator folder."""
    root = Path(operator_dir or DEFAULT_OPERATOR_DIR)
    return json.loads((root / "subscribers.json").read_text())[0]


def load_dataset(operator_dir: str | Path | None = None) -> MemoryDataset:
    """Join operator service requests with benchmark annotations into samples."""
    root = Path(operator_dir or DEFAULT_OPERATOR_DIR)
    operator_data = json.loads((root / "service_requests.json").read_text())
    annotations: dict[str, Any] = json.loads(_ANNOTATIONS_PATH.read_text())

    samples = []
    for request in operator_data["requests"]:
        bounds = request["sla_bounds"]
        samples.append(
            Sample(
                id=request["id"],
                input=request["work_order"],
                target=_target(bounds),
                metadata={
                    "family": "network_deployment",
                    "domain": request["domain"],
                    "bounds": bounds,
                    "traffic": request["traffic"],
                    **annotations.get(request["id"], {}),
                },
            )
        )
    return MemoryDataset(samples, name="network_deployment")
