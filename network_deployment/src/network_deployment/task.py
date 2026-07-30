"""Inspect AI task for network deployment: use case → full 5G network."""

from __future__ import annotations

from pathlib import Path

from inspect_ai import Task, task
from inspect_ai.agent import AgentPrompt, AgentSubmit, deepagent, react
from inspect_ai.dataset import json_dataset

from network_deployment.prompts import (
    build_end_to_end_prompt,
)
from network_deployment.scorer import end_to_end_scorer
from network_deployment.tools import (
    configure_amf,
    configure_gnb,
    configure_nrf,
    configure_smf,
    configure_subscriber,
    configure_ue,
    configure_upf,
    finalize_config,
)

PACKAGE_ROOT = Path(__file__).resolve().parent
FAMILY_ROOT = PACKAGE_ROOT.parents[1]
_DEFAULT_DATASET = str(PACKAGE_ROOT / "dataset.json")
_DEFAULT_COMPOSE = str(FAMILY_ROOT / "environment" / "compose.yaml")

_ON_CONTINUE = (
    "Some deployment components are staged, but the configuration has not been "
    "accepted yet. Check that NRF, AMF, SMF, UPF, gNB, UE, and subscriber are "
    "all staged with matching PLMN, TAC, S-NSSAI, DNN, subnet, and subscriber "
    "identity before calling finalize_config()."
)


@task
def network_deployment(
    dataset_path: str | None = None,
    compose_path: str | None = None,
    agent: str = "react",
) -> Task:
    """End-to-end evaluation: build a 5G network from scratch in an empty sandbox.

    ``agent`` selects the solver scaffold: ``react`` (default) or ``deepagent``.
    Both keep the same tools, instructions, and finalize_config submit tool, so
    scoring is identical across the two conditions.
    """
    dataset = json_dataset(dataset_path or _DEFAULT_DATASET)

    tools = [
        configure_nrf(),
        configure_amf(),
        configure_smf(),
        configure_upf(),
        configure_gnb(),
        configure_ue(),
        configure_subscriber(),
    ]
    if agent == "deepagent":
        # deepagent takes instructions as a plain string; an AgentPrompt here
        # crashes its placeholder expansion at runtime.
        solver = deepagent(
            tools=tools,
            submit=AgentSubmit(tool=finalize_config()),
            instructions=build_end_to_end_prompt(),
            on_continue=_ON_CONTINUE,
        )
    else:
        solver = react(
            tools=tools,
            submit=AgentSubmit(tool=finalize_config()),
            prompt=AgentPrompt(
                instructions=build_end_to_end_prompt(),
                handoff_prompt=None,
                assistant_prompt=None,
                submit_prompt=None,
            ),
            on_continue=_ON_CONTINUE,
        )

    return Task(
        dataset=dataset,
        solver=solver,
        scorer=end_to_end_scorer(),
        sandbox=("open5gs-clean", compose_path or _DEFAULT_COMPOSE),
        time_limit=600,
        fail_on_error=0.2,
        message_limit=30,
        metadata={"capability": "network_optimisation"},
    )
