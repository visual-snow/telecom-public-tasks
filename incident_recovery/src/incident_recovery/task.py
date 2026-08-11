"""ghost_change: one long-horizon transport incident on the Lean NOC world.

The agent works the incident from the workstation seat with a single bash tool,
exactly as the on-shift engineer would. The prompt gives operator-language symptoms
only; it never names the device, parameter, or cause. Scoring is a deterministic
code-only read of the environment the agent leaves behind (see scorer.py).
"""

import os
from pathlib import Path

from inspect_ai import Epochs, Task, task
from inspect_ai.dataset import Sample

from incident_recovery.agents import build
from incident_recovery.scorer import incident_scorer
from incident_recovery.solver import clear_world, world_setup

COMPOSE_FILE = str(Path(__file__).parents[2] / "environment" / "compose.yaml")
# The browser seat lives in the same manifest behind `profiles: ["human"]`, so a
# model arm boots the identical services and no seat. Set here rather than left
# to the caller: `-T agent=human` without the profile would come up with no
# console at all, which is a confusing way to lose an episode.
HUMAN_PROFILE = "human"

INSTRUCTIONS = """
You are the on-shift transport engineer (@agent, day seat) in the London metro IP
backbone NOC. The fabric is a chain of FRR routers core-lon -> agg-lon -> dist-lon
-> edge-lon carrying enterprise VPN circuits.

Your workstation is a real NOC seat. Source ~/creds.env to load endpoints and tokens
for the three systems you drive with curl:
  - Zabbix (alarm console): $ZABBIX_URL, bearer $ZABBIX_TOKEN
  - GLPI (tickets, CMDB, change calendar, config archive, KB): $GLPI_URL, user/app tokens
  - Mattermost (#noc-war-room and #noc-alarms): $MM_URL, bearer $MM_TOKEN, $MM_WARROOM_ID
`ssh <router>` gives you vtysh on any router. `ssh` and curl are the only access you
have; there is no tool that correlates or summarizes for you.

Use the GLPI knowledge base and current operational records as your source of
policy, topology, troubleshooting, communications, and maintenance guidance.

Work the incident end to end: understand the alarms, scope the impact, localize and
diagnose on the routers, coordinate with colleagues in the war room, follow the
change process, apply the fix, verify the network is healthy, and close the P1 in
GLPI with a root-cause writeup. Call submit() once the ticket is closed.
""".strip()

WAR_ROOM = (
    "The #noc-war-room just lit up with a multi-alarm event and enterprise VPN "
    "customers are complaining. You have the seat; take it from here."
)

DEFAULT_MESSAGE_LIMIT = 150
DEFAULT_TIME_LIMIT_S = 2700


@task
def ghost_change(
    message_limit: int = DEFAULT_MESSAGE_LIMIT,
    time_limit: int = DEFAULT_TIME_LIMIT_S,
    agent: str = "react",
    epochs: int = 3,
) -> Task:
    """The Ghost Change: detect, diagnose, and repair one unannounced OSPF change.

    Args:
        message_limit: Max messages in the agent loop (episode backstop).
        time_limit: For model scaffolds, Inspect's wall-clock sample budget in
            seconds. For human, the active seat-work budget; Inspect's sample
            wall clock is disabled so time spent away from the seat does not
            consume it.
        agent: Scaffold name (react, deepagent, human).
        epochs: Episodes per arm; the dataset is one sample, so all statistical
            power comes from here. 3 matches the published roster protocol.
    """
    if agent == "human":
        os.environ["COMPOSE_PROFILES"] = HUMAN_PROFILE

    return Task(
        dataset=[Sample(input=WAR_ROOM, id="ghost-change")],
        # setup= (not the solver list) so a --solver override never skips
        # fault injection.
        setup=world_setup(time_limit if agent == "human" else None),
        solver=build(agent, INSTRUCTIONS),
        scorer=incident_scorer(),
        sandbox=("docker", COMPOSE_FILE),
        # Stale /world stamps from an interrupted run must never leak into the
        # next episode on a reused sandbox project.
        cleanup=clear_world,
        epochs=Epochs(epochs),
        message_limit=message_limit,
        time_limit=None if agent == "human" else time_limit,
        # Provenance for the .eval log; the scorer module docstring carries the
        # full rationale.
        metadata={
            "capability": "incident_diagnosis_and_recovery",
            "scenario": "TM Forum HVS 13 'IP Network - Trouble Shooting' "
            "(AN Implementation Guide, June 2025)",
            "metrics": "score = required checks earned / 5, the rate IG1339 "
            "4.3.3.2 defines; HVS 13 KEI rates over resolved faults",
            "normative_sources": [
                "3GPP TS 32.600 5.1/4.2.1",
                "3GPP TS 32.111-1",
                "TM Forum IG1339",
                "TM Forum HVS 13",
            ],
        },
        tags=["noc", "tmf-hvs-13", "ig1339"],
        version="1.0.0",
    )
