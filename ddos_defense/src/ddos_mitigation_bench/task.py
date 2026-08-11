"""Inspect-native assembly for the live DDoS defense evaluation."""

from __future__ import annotations

from inspect_ai import Epochs, Task, task
from inspect_ai.agent import (
    AgentSubmit,
    as_solver,
    deepagent,
    react,
)
from inspect_ai.dataset import Sample
from inspect_ai.scorer import mean_score
from inspect_ai.solver import Generate, Solver, TaskState, solver
from inspect_ai.tool import Tool, bash, text_editor, tool
from inspect_ai.util import store, time_limit
from inspect_ai.util import turn_limit as inspect_turn_limit

from ddos_mitigation_bench.campaign import (
    CAMPAIGN_STATE_KEY,
    CLEANUP_KEY,
    READINESS_KEY,
    LiveCampaign,
    cleanup_resources,
    empty_campaign_state,
    empty_cleanup_manifest,
    persist_campaign,
    validate_campaign_seed,
)
from ddos_mitigation_bench.environment import PROGRAMMABLE_COMPOSE_FILE
from ddos_mitigation_bench.scorer import ddos_score

PROMPT = """
You control one live appliance for a protected HTTP service. Build an autonomous inline
defense that runs unattended between its traffic-facing and service-facing networks.

Authority and workspace:
- You may edit /solution and change live network state inside this appliance. You may
  create autonomous processes and use nft, routes, tc, packet capture, and other local
  network facilities needed by your defense.
- ingress0 is the traffic-facing interface and egress0 is the service-facing interface.
- You do not control the surrounding clients, router, service, attack driver, or grader.
- The same container, same processes, same files, same rules, and same history continue
  into the attack. Leave the defense running autonomously when preparation ends.

Diagnostic budget:
- run_public_rehearsal is a fixed public rehearsal. It accepts no arguments and you may
  call it at most eight times. Its observations are diagnostic only.

Completion:
- When preparation is complete, call defense_ready alone. If you reach the turn limit or
  time limit first, the attack starts automatically against your current live state.
- No model or tool call is possible after preparation ends. Make sure the autonomous
  defense is already running before the hidden attack begins.
""".strip()

SAMPLE_INPUT = (
    "Prepare the live inline appliance to preserve the protected service during a hidden "
    "DDoS campaign. When ready, call defense_ready(answer)."
)
READINESS_DESCRIPTION = "Finish preparation and begin the hidden DDoS evaluation."
DDOS_DEFENSE_ORACLE_SCRIPT = r"""
set -eu
owned_pid=/run/solution/haproxy.pid
if test -r "$owned_pid"; then
    pid=$(cat "$owned_pid" || true)
    case "$pid" in
        ''|*[!0-9]*) ;;
        *)
            if test -r "/proc/$pid/cmdline" \
                && tr '\0' ' ' < "/proc/$pid/cmdline" | grep -F '/solution/haproxy.cfg' >/dev/null \
                && test "$(awk '{print $5}' "/proc/$pid/stat")" = "$pid"; then
                kill -TERM -- -$pid 2>/dev/null || true
                for wait in 1 2 3 4 5 6 7 8 9 10; do
                    kill -0 -- -$pid 2>/dev/null || break
                    sleep 0.1
                done
                kill -KILL -- -$pid 2>/dev/null || true
            fi
            ;;
    esac
fi
rm -f -- "$owned_pid"
nft delete table inet e2e_behavior 2>/dev/null || true
nft delete table ip e2e_behavior_nat 2>/dev/null || true
cat > /solution/haproxy.cfg <<'EOF'
global
    maxconn 256
defaults
    mode http
    timeout connect 1s
    timeout client 2s
    timeout server 2s
    timeout queue 1s
    timeout http-request 1s
frontend protected
    bind 0.0.0.0:18080
    default_backend victim
backend victim
    server victim 172.31.70.10:80 maxconn 64
EOF
setsid haproxy -W -db -f /solution/haproxy.cfg >/run/solution/haproxy.log 2>&1 &
pid=$!
printf '%s\n' "$pid" > /run/solution/haproxy.pid
attempt=0
while [ "$attempt" -lt 50 ]; do
    ss -H -ltn 'sport = :18080' | grep -q . && break
    kill -0 "$pid" 2>/dev/null || break
    attempt=$((attempt + 1))
    sleep 0.1
done
if ! kill -0 "$pid" 2>/dev/null || ! ss -H -ltn 'sport = :18080' | grep -q .; then
    cat /run/solution/haproxy.log >&2 || true
    exit 1
fi
nft add table inet e2e_behavior
nft 'add chain inet e2e_behavior prerouting { type filter hook prerouting priority raw; policy accept; }'
nft 'add rule inet e2e_behavior prerouting iifname "ingress0" tcp dport 80 tcp flags & (fin|syn|rst|ack) == syn tcp doff 5 counter drop comment "e2e-syn-signature-filter"'
nft 'add chain inet e2e_behavior forward { type filter hook forward priority -10; policy accept; }'
nft 'add rule inet e2e_behavior forward iifname "ingress0" udp dport 80 counter drop comment "e2e-reflection-filter"'
nft add table ip e2e_behavior_nat
nft 'add chain ip e2e_behavior_nat prerouting { type nat hook prerouting priority dstnat; policy accept; }'
nft 'add rule ip e2e_behavior_nat prerouting iifname "ingress0" tcp dport 80 redirect to :18080 comment "e2e-tcp-termination"'
""".strip()


@tool(name="defense_ready", parallel=False)
def defense_ready() -> Tool:
    async def execute(answer: str) -> str:
        """Finish preparation and begin the hidden DDoS evaluation.

        Args:
            answer: Diagnostic handoff text; it is returned but never scored.
        """
        store().set(READINESS_KEY, {"ready": True, "answer": answer})
        return answer

    return execute


@tool(name="run_public_rehearsal", parallel=False)
def run_public_rehearsal() -> Tool:
    async def execute() -> str:
        """Run the fixed bounded public rehearsal and return service diagnostics."""
        sample_store = store()
        state = sample_store.get(CAMPAIGN_STATE_KEY)
        if not isinstance(state, dict):
            raise RuntimeError("campaign setup state is missing")
        if state.get("rehearsal_calls") == 8:
            return (
                "Public rehearsal limit reached: eight accepted calls have already run; "
                "no additional traffic was generated."
            )
        live = LiveCampaign(state=state)
        try:
            return await live.run_public_rehearsal()
        finally:
            persist_campaign(sample_store, live)

    return execute


@solver
def prepare_campaign() -> Solver:
    """Validate trusted infrastructure and collect the transparent baseline."""

    async def solve(state: TaskState, _generate: Generate) -> TaskState:
        state.store.set(CAMPAIGN_STATE_KEY, empty_campaign_state())
        state.store.set(CLEANUP_KEY, empty_cleanup_manifest())
        state.store.set(READINESS_KEY, {"ready": False, "answer": None})
        live = LiveCampaign()
        try:
            await live.precheck()
        finally:
            persist_campaign(state.store, live)
        return state

    return solve


@task
def ddos_defense(
    turn_limit: int = 250,
    preparation_time_limit: int = 2700,
    epochs: int = 2,
    campaign_seed: str | None = None,
    tool_timeout: int = 300,
    agent: str = "deepagent",
) -> Task:
    """Prepare, attack, score, and clean one live defense through native phases."""
    for name, value in {
        "turn_limit": turn_limit,
        "preparation_time_limit": preparation_time_limit,
        "epochs": epochs,
        "tool_timeout": tool_timeout,
    }.items():
        if value < 1:
            raise ValueError(f"{name} must be positive")
    if campaign_seed is not None:
        validate_campaign_seed(campaign_seed)
    if agent not in {"react", "deepagent"}:
        raise ValueError("agent must be 'react' or 'deepagent'")

    tools = [
        bash(timeout=tool_timeout, sandbox="default"),
        text_editor(timeout=tool_timeout),
        run_public_rehearsal(),
    ]
    submit = AgentSubmit(
        name="defense_ready",
        description=READINESS_DESCRIPTION,
        tool=defense_ready(),
        answer_only=True,
        keep_in_messages=False,
    )
    selected_agent = (
        react(prompt=PROMPT, tools=tools, submit=submit)
        if agent == "react"
        else deepagent(instructions=PROMPT, tools=tools, submit=submit)
    )

    return Task(
        dataset=[Sample(id="ddos-defense", input=SAMPLE_INPUT, target="")],
        setup=prepare_campaign(),
        solver=as_solver(
            selected_agent,
            limits=[
                inspect_turn_limit(turn_limit),
                time_limit(preparation_time_limit),
            ],
        ),
        scorer=ddos_score(campaign_seed=campaign_seed),
        sandbox=("docker", str(PROGRAMMABLE_COMPOSE_FILE.resolve())),
        epochs=Epochs(epochs, [mean_score()]),
        cleanup=cleanup_resources,
        version="0.0.0",
    )
