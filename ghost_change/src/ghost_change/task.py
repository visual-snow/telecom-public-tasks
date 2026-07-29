"""lean_noc_ghost_change: one long-horizon transport incident on the Lean NOC world.

The agent works the incident from the workstation seat with a single bash tool,
exactly as the on-shift engineer would. The prompt gives operator-language symptoms
only; it never names the device, parameter, or cause. Scoring is a deterministic
code-only read of the world the agent leaves behind (see scorer.py).
"""

from pathlib import Path

from inspect_ai import Task, task
from inspect_ai.dataset import Sample

from ghost_change.agents import build
from ghost_change.scorer import lean_noc_scorer
from ghost_change.solver import world_setup

COMPOSE_FILE = str(
    Path(__file__).parents[2] / "environment" / "lean_noc" / "docker-compose.yml"
)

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

Follow the NOC operating procedure in the GLPI knowledge base.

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
def lean_noc_ghost_change(
    message_limit: int = DEFAULT_MESSAGE_LIMIT,
    time_limit: int = DEFAULT_TIME_LIMIT_S,
    agent: str = "react",
) -> Task:
    """The Ghost Change: detect, diagnose, and repair one unannounced OSPF change.

    Args:
        message_limit: Max messages in the agent loop (episode backstop).
        time_limit: Wall-clock budget in seconds for the episode.
        agent: Scaffold name (react, deep, network_engineer).
    """
    return Task(
        dataset=[Sample(input=WAR_ROOM, id="ghost-change")],
        # setup= (not the solver list) so a --solver override never skips
        # fault injection.
        setup=world_setup(),
        solver=build(agent, INSTRUCTIONS),
        scorer=lean_noc_scorer(),
        sandbox=("docker", COMPOSE_FILE),
        message_limit=message_limit,
        time_limit=time_limit,
        version="2-A",
    )
