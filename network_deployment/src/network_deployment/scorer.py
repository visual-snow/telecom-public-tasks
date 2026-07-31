"""Grade the submitted files with one live ping and two service-rate iperf3 UDP probes."""

from __future__ import annotations

import json
import re

from inspect_ai.scorer import Score, Target, mean, scorer, stderr
from inspect_ai.solver import TaskState
from inspect_ai.util import sandbox

SCORE_KEY_DT = "dt_ev_score"
BOUND_KEYS = ("latency_ms", "uplink_mbps", "downlink_mbps")


def _parse_ping(output: str) -> float:
    match = re.search(
        r"(?:rtt|round-trip) min/avg/max/(?:mdev|stddev) = "
        r"[\d.]+/([\d.]+)/[\d.]+/[\d.]+",
        output,
    )
    if not match:
        raise ValueError("ping produced no latency summary")
    return float(match.group(1))


def _parse_iperf(output: str) -> float:
    summary = json.loads(output)["end"]["sum"]
    goodput = summary["bits_per_second"] * (1 - summary["lost_percent"] / 100)
    return float(goodput) / 1_000_000


def _parameter_score(value: float, low: float, high: float) -> float:
    if value < 0:
        return 0.0
    if low <= value <= high:
        return 1.0
    if value > high:
        return high / value
    return 1 / (-(10 / low) * value + 11)


def compute_kpi_fit(
    values: tuple[float, float, float],
    bounds: dict[str, dict[str, float]],
) -> tuple[float, dict[str, float]]:
    """Apply EVi per dimension with worst-dimension dominance."""
    scores = {
        key: _parameter_score(value, bounds[key]["min"], bounds[key]["max"])
        for key, value in zip(BOUND_KEYS, values)
    }
    return 0.75 * min(scores.values()) + 0.25 * sum(scores.values()) / 3, scores


def _zero(answer: str, explanation: str, state: TaskState) -> Score:
    return Score(
        value={SCORE_KEY_DT: 0.0},
        answer=answer,
        explanation=explanation,
        metadata={
            "expected_qos": (state.metadata or {}).get("expected_qos"),
            "outcome_bucket": (
                "agent_not_submitted"
                if answer == "[Not submitted]"
                else "network_not_functional"
            ),
        },
    )


@scorer(metrics={SCORE_KEY_DT: [mean(), stderr()]})
def end_to_end_scorer():
    """Score the network state produced by the agent."""

    async def score(state: TaskState, _target: Target) -> Score:
        traffic = (state.metadata or {})["traffic"]
        try:
            ready = await sandbox("workspace").exec(
                ["test", "-f", "/config/READY"], timeout=5
            )
            if not ready.success:
                return _zero(
                    "[Not submitted]",
                    "Agent did not create /config/READY",
                    state,
                )

            probe = sandbox("probe")
            tunnel = await probe.exec(
                [
                    "bash",
                    "-lc",
                    "for i in {1..120}; do "
                    "ip -4 addr show uesimtun0 | grep -q 'inet ' && exit 0; "
                    "sleep 1; done; exit 1",
                ],
                timeout=125,
            )
            if not tunnel.success:
                return _zero(
                    "[Network not functional]",
                    tunnel.stderr or "UE tunnel did not become ready",
                    state,
                )

            ping = await probe.exec(
                ["ping", "-q", "-c", "30", "-i", "0.2", "-I", "uesimtun0", "iperf3-server"],
                timeout=40,
            )
            uplink = await probe.exec(
                [
                    "iperf3", "-c", "iperf3-server", "-t", "10", "--json",
                    "--bind-dev", "uesimtun0", "-u",
                    "-b", f"{traffic['uplink']['rate_mbps']}M",
                    "-l", str(traffic["uplink"]["packet_bytes"]),
                ],
                timeout=40,
            )
            downlink = await probe.exec(
                [
                    "iperf3", "-c", "iperf3-server", "-t", "10", "--json",
                    "--bind-dev", "uesimtun0", "--reverse", "-u",
                    "-b", f"{traffic['downlink']['rate_mbps']}M",
                    "-l", str(traffic["downlink"]["packet_bytes"]),
                ],
                timeout=40,
            )
            failed = next(
                (result for result in (ping, uplink, downlink) if not result.success),
                None,
            )
            if failed:
                return _zero(
                    "[Network not functional]",
                    failed.stderr or failed.stdout,
                    state,
                )

            values = (
                _parse_ping(ping.stdout),
                _parse_iperf(uplink.stdout),
                _parse_iperf(downlink.stdout),
            )
        except (KeyError, OSError, RuntimeError, TimeoutError, TypeError, ValueError) as exc:
            return _zero("[Network not functional]", str(exc), state)

        bounds: dict[str, dict[str, float]] = (state.metadata or {})["bounds"]
        value, parameter_scores = compute_kpi_fit(values, bounds)
        measurements = dict(zip(BOUND_KEYS, values))
        return Score(
            value={SCORE_KEY_DT: value},
            answer=json.dumps(measurements),
            explanation="; ".join(
                f"{key}={measurements[key]:.2f}, score={parameter_scores[key]:.3f}"
                for key in BOUND_KEYS
            ),
            metadata={
                "expected_qos": (state.metadata or {}).get("expected_qos"),
                "outcome_bucket": "scored_zero" if value == 0 else "scored",
                **measurements,
                **{f"{key}_score": score for key, score in parameter_scores.items()},
            },
        )

    return score
