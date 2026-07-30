"""Translate a customer service request into 3 SLA parameter ranges.

Sub-eval of the ``intent_to_configuration`` task family. The model receives a
multi-paragraph natural-language deployment description and must submit
``[min, max]`` ranges for latency, uplink, and downlink. Scoring is endpoint
EVi (Expected Value index) — full credit inside the ground-truth range, decay
outside.

The OTBench port is no-retrieval; the original ``optimal_sla`` in
neteng-bench shipped with a Docker-backed 3GPP RAG sandbox, which we omit to
keep the install light.
"""

from pathlib import Path

from inspect_ai import Task, task
from inspect_ai.agent import AgentSubmit, deepagent, react
from inspect_ai.dataset import Sample, json_dataset
from inspect_ai.model import ChatMessageSystem, ChatMessageUser
from inspect_ai.tool import think, tool
from inspect_ai.util import StoreModel, store_as

DATASET_PATH = Path(__file__).resolve().parent / "datasets" / "dataset_full.json"
COMPOSE_PATH = Path(__file__).resolve().parents[2] / "environment" / "compose.yaml"
MESSAGE_LIMIT = 8
# Retrieval needs turns to search and read before submitting. At 8 the agent is
# cut off mid-lookup and scored on a truncated episode rather than on an answer.
RAG_MESSAGE_LIMIT = 20

_VERBOSE_TO_SHORT = {
    "Estimated Network Max Latency (unit: ms)": "latency_ms",
    "Uplink bit rate (traffic from one device towards the network) (mbit/s)": "uplink_mbps",
    "Downlink bit rate (traffic from the network towards one device) (mbit/s)": "downlink_mbps",
}
_EXPECTED_BOUND_KEYS = frozenset({"latency_ms", "uplink_mbps", "downlink_mbps"})

SYSTEM_PROMPT = """\
You are a network engineer assisting a telecom operator in {country}. The \
customer below describes a 5G deployment in natural language. Using your \
knowledge of 3GPP service classes (eMBB, URLLC, mMTC, V2X) and typical QoS \
profiles, infer the acceptable bounds for three SLA parameters:

1. End-to-end network latency in milliseconds
2. Per-device uplink bit rate in Mbit/s
3. Per-device downlink bit rate in Mbit/s

Reason about the use case (real-time control, bulk video, sensor telemetry, \
etc.) before committing to numbers. Submit finite numeric bounds for every \
parameter; do not use open-ended values such as infinity or null. When you \
are confident, call ``submit_params`` with one string in this exact format:

latency: [min, max], uplink: [min, max], downlink: [min, max]"""


def _normalize_sample(record: dict) -> Sample:
    """Build a Sample, collapsing verbose 3GPP bound keys to short keys.

    ``dataset_full.json`` already uses short names; the collapse keeps external
    datasets passed via ``dataset_path`` working when they key bounds by full
    3GPP names. The scorer reads the short keys.
    """
    metadata = dict(record.get("metadata", {}))
    bounds = metadata.get("bounds", {})
    metadata["bounds"] = {
        _VERBOSE_TO_SHORT.get(key, key): value for key, value in bounds.items()
    }
    if set(metadata["bounds"]) != _EXPECTED_BOUND_KEYS:
        raise ValueError(
            f"Sample {record.get('id')!r} has invalid SLA bounds: "
            f"{sorted(metadata['bounds'])}"
        )

    country = metadata.get("expected_cfs", {}).get("Location (country)", "unknown")

    return Sample(
        id=record.get("id"),
        input=[
            ChatMessageSystem(content=SYSTEM_PROMPT.format(country=country)),
            ChatMessageUser(content=record["input"]),
        ],
        target=record.get("target", ""),
        metadata=metadata,
    )


class Submission(StoreModel):
    latency_ms: list[float] | None = None
    uplink_mbps: list[float] | None = None
    downlink_mbps: list[float] | None = None
    submitted: bool = False


@tool
def submit_params():
    async def execute(answer: str) -> str:
        """Submit the final SLA parameter ranges.

        Args:
            answer: Final ranges in the exact format
                ``latency: [min, max], uplink: [min, max], downlink: [min, max]``.
        """
        from optimal_sla.scorer import (  # noqa: PLC0415
            _parse_submission,
        )

        parsed = _parse_submission(answer)
        if parsed is None:
            return (
                "Error: answer must match "
                "'latency: [min, max], uplink: [min, max], downlink: [min, max]'."
            )
        for param, values in parsed.items():
            lo, hi = values
            if lo < 0 or hi < 0:
                return f"Error: {param} bounds must be non-negative."
            if lo > hi:
                return f"Error: {param} min must be <= max."

        submission = store_as(Submission)
        submission.latency_ms = parsed["latency_ms"]
        submission.uplink_mbps = parsed["uplink_mbps"]
        submission.downlink_mbps = parsed["downlink_mbps"]
        submission.submitted = True
        return (
            f"latency: {submission.latency_ms}, uplink: {submission.uplink_mbps}, "
            f"downlink: {submission.downlink_mbps}"
        )

    return execute


@task
def optimal_sla(
    dataset_path: str | None = None,
    use_rag: bool = False,
    agent: str = "react",
) -> Task:
    """Translate customer NL into latency/uplink/downlink ranges (3 KPIs).

    ``agent`` selects the solver scaffold: ``react`` (default) or ``deepagent``.
    Both submit through ``submit_params`` so scoring is identical.
    """
    from optimal_sla.scorer import ev_scorer

    path = str(dataset_path or DATASET_PATH)

    tools: list = [think()]
    sandbox = None
    if use_rag:
        from optimal_sla.retrieval import retrieval_tools

        tools.append(retrieval_tools())
        sandbox = ("docker", str(COMPOSE_PATH))

    if agent == "deepagent":
        solver = deepagent(tools=tools, submit=AgentSubmit(tool=submit_params()))
    else:
        solver = react(
            prompt=None,
            tools=tools,
            submit=AgentSubmit(tool=submit_params()),
        )

    return Task(
        dataset=json_dataset(path, _normalize_sample),
        solver=solver,
        scorer=ev_scorer(),
        sandbox=sandbox,
        message_limit=RAG_MESSAGE_LIMIT if use_rag else MESSAGE_LIMIT,
        metadata={"capability": "intent_to_configuration", "retrieval": use_rag},
    )
