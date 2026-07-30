"""Inspect task for configuring a live private 5G network."""

from __future__ import annotations

from pathlib import Path

from inspect_ai import Task, task
from inspect_ai.agent import AgentPrompt, react
from inspect_ai.tool import bash, python

from network_deployment.dataset import load_dataset, load_subscriber
from network_deployment.scorer import end_to_end_scorer

FAMILY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_COMPOSE = str(FAMILY_ROOT / "environment" / "compose.yaml")
FILES = (
    "nrf.yaml",
    "amf.yaml",
    "smf.yaml",
    "upf.yaml",
    "gnb.yaml",
    "ue.yaml",
    "subscriber.js",
    "upf-network.sh",
)


def build_prompt(operator_dir: str | Path | None = None) -> str:
    """Describe the portable filesystem contract exposed to the agent."""
    subscriber = load_subscriber(operator_dir)
    files = "\n".join(f"- /config/{name}" for name in FILES)
    return f"""\
You are configuring a private 5G standalone network using Open5GS and UERANSIM.
You will receive an operator work order. Infer its QoS requirements and produce
a coherent, bootable network configuration.

Use only the Bash and Python tools. Starter files are available read-only in
/templates. Copy and edit them in /config. Produce all of these files:

{files}

Use this provisioned subscriber consistently:
- IMSI {subscriber["imsi"]}
- key {subscriber["key"]}
- OPc {subscriber["opc"]}

PLMN, TAC, S-NSSAI, DNN, UE subnet, and subscriber identity must agree across
the files. Replace every REPLACE_* placeholder. Only after every file is
complete, atomically signal completion with:

    touch /config/READY

Then submit a short summary. Service logs and measurements are intentionally
hidden; judge the work order and configuration yourself.
""".strip()


@task
def network_deployment(
    operator_dir: str | None = None,
    compose_path: str | None = None,
) -> Task:
    """Configure a 5G network through a portable filesystem contract."""
    solver = react(
        tools=[bash(timeout=300), python(timeout=300)],
        submit=True,
        prompt=AgentPrompt(
            instructions=build_prompt(operator_dir),
            handoff_prompt=None,
            assistant_prompt=None,
            submit_prompt=None,
        ),
        on_continue="Finish the files, create /config/READY, then submit.",
    )
    return Task(
        dataset=load_dataset(operator_dir),
        solver=solver,
        scorer=end_to_end_scorer(),
        sandbox=("docker", compose_path or DEFAULT_COMPOSE),
        time_limit=600,
        fail_on_error=0.2,
        message_limit=50,
        metadata={"capability": "network_optimisation"},
        version="3.0.0",
    )
