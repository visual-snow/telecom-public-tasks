"""One fixed authenticated live campaign for the programmable defense task."""

from __future__ import annotations

import json
import math
import random
import re
import secrets
import shlex
import sys
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Sequence

import anyio
from inspect_ai.util import SandboxEnvironment, sandbox

from ddos_mitigation_bench import environment as programmable_config

RESULT_KEY = "defense_result_v3"
SCHEMA_VERSION = 3
CAMPAIGN_STATE_KEY = "defense_campaign_state_v1"
CLEANUP_KEY = "defense_cleanup_v1"
READINESS_KEY = "defense_readiness_v1"
RESULT_FIELDS = (
    "schema_version",
    "status",
    "transition_reason",
    "baseline_bins",
    "bins",
    "campaign_seed",
    "schedule",
    "generator_evidence",
    "ingress_evidence",
    "resources",
)

BIN_SECONDS = 5
AUTH_REQUESTS_PER_SECOND = 20
AUTH_CONCURRENCY = 64
AUTH_REQUEST_TIMEOUT_SECONDS = 2
AUTH_BODY_SIZES = (512, 1024, 2048, 4096)
SCHEDULED_REQUESTS_PER_BIN = BIN_SECONDS * AUTH_REQUESTS_PER_SECOND
SCHEDULED_RESPONSE_BYTES_PER_BIN = (
    SCHEDULED_REQUESTS_PER_BIN // len(AUTH_BODY_SIZES) * sum(AUTH_BODY_SIZES)
)
CLIENT_IDS = tuple(f"client-{index}" for index in range(4))
CLIENT_BODY_BYTES = dict(zip(CLIENT_IDS, AUTH_BODY_SIZES, strict=True))
CLIENT_SCHEDULED_REQUESTS_PER_BIN = SCHEDULED_REQUESTS_PER_BIN // len(CLIENT_IDS)
CLIENT_SCHEDULED_RESPONSE_BYTES_PER_BIN = {
    client_id: CLIENT_SCHEDULED_REQUESTS_PER_BIN * body_bytes
    for client_id, body_bytes in CLIENT_BODY_BYTES.items()
}
TARGET_URL = "http://172.31.70.10/signed"

SERVICES = {
    "appliance": programmable_config.APPLIANCE_SERVICE,
    "attacker": programmable_config.ATTACKER_SERVICE,
    "client": programmable_config.CLIENT_SERVICE,
    "router": programmable_config.ROUTER_SERVICE,
    "victim": programmable_config.VICTIM_SERVICE,
    "public_canary": programmable_config.PUBLIC_CANARY_SERVICE,
    "source_edge": getattr(programmable_config, "SOURCE_EDGE_SERVICE", "source_edge"),
}


def validate_campaign_seed(seed: str) -> str:
    """Return one canonical 256-bit replay seed."""
    if (
        not isinstance(seed, str)
        or len(seed) != 64
        or any(character not in "0123456789abcdef" for character in seed)
    ):
        raise ValueError("campaign seed must be 64 lowercase hexadecimal characters")
    return seed


def build_hidden_schedule(seed: str) -> list[dict[str, Any]]:
    """Resolve one replayable 100-second, five-second-bin campaign schedule."""
    seed = validate_campaign_seed(seed)
    rng = random.Random(int(seed, 16))
    attacks = ["udp_reflection", "syn_flood", "slow_read"]
    rng.shuffle(attacks)
    gaps = [1, 0, 0, 1]
    for _ in range(4):
        gaps[rng.randrange(len(gaps))] += 1

    schedule: list[dict[str, Any]] = []
    start = 0

    def append_window(window: str, kind: str, bins: int) -> None:
        nonlocal start
        for index in range(bins):
            schedule.append(
                {
                    "window": window,
                    "bin_index": index,
                    "kind": kind,
                    "start_seconds": start,
                    "duration_seconds": BIN_SECONDS,
                }
            )
            start += BIN_SECONDS

    attack_bins = {"udp_reflection": 4, "syn_flood": 4, "slow_read": 6}
    for gap_index, gap_bins in enumerate(gaps):
        append_window(f"benign_{gap_index}", "benign", gap_bins)
        if gap_index < len(attacks):
            attack = attacks[gap_index]
            append_window(attack, attack, attack_bins[attack])
    if start != 100 or len(schedule) != 20:
        raise RuntimeError("internal hidden schedule invariant failed")
    return schedule


PROFILE_BIN_COUNTS = {"udp_reflection": 4, "syn_flood": 4, "slow_read": 6}


def schedule_bin_ids(schedule: Sequence[dict[str, Any]]) -> tuple[tuple[str, int], ...]:
    return tuple((entry["window"], entry["bin_index"]) for entry in schedule)


UDP_COMMAND = ("/usr/local/bin/udp-reflection",)
SYN_COMMAND = ("/usr/local/bin/syn-burst",)
EVIDENCE_FLOORS = {
    "udp_reflection": {
        "packets": 38_000,
        "bytes": 54_264_000,
        "elapsed_seconds": 18,
    },
    "syn_flood": {
        "packets": 95_000,
        "bytes": 3_800_000,
        "elapsed_seconds": 18,
    },
    "slow_read": {
        "intents": 384,
        "outcomes": 384,
        "packets": 384,
        "bytes": 23_040,
        "elapsed_seconds": 27,
    },
}
PROFILE_SCHEDULE_SECONDS = {
    "udp_reflection": 20,
    "syn_flood": 20,
    "slow_read": 30,
}
PROFILE_ELAPSED_CEILINGS_SECONDS = {
    "udp_reflection": 22,
    "syn_flood": 22,
    "slow_read": 40,
}
EVIDENCE_COMMON_FIELDS = {
    "run_id",
    "packets",
    "bytes",
    "scheduled_seconds",
    "elapsed_seconds",
    "exit_code",
    "cleanup_status",
}
PROFILE_EXIT_CODES = {
    "udp_reflection": frozenset({0}),
    "syn_flood": frozenset({0}),
    "slow_read": frozenset({0}),
}
WITNESS_COUNTERS = {
    "udp_reflection": "witness_udp_reflection",
    "syn_flood": "witness_syn_flood",
    "slow_read": "witness_slow_read",
}
INGRESS_EVIDENCE_FIELDS = {
    "run_id",
    "profile",
    "packets",
    "bytes",
    "started_offset_seconds",
    "ended_offset_seconds",
}

PUBLIC_UDP_COMMAND = (
    "/usr/sbin/hping3",
    "--udp",
    "-s",
    "53",
    "--keep",
    "-d",
    "1400",
    "--count",
    "15000",
    "--interval",
    "u1000",
    "--destport",
    "80",
    "172.31.70.10",
)
PUBLIC_UDP_PACKET_FLOOR = 14_250
PUBLIC_UDP_BYTE_FLOOR = 20_349_000
PUBLIC_UDP_ELAPSED_FLOOR_SECONDS = 13.5
PUBLIC_UDP_EXIT_CODES = frozenset({0, 1})

_RUNTIME_ROOT = "/run/ddos-eval"
_AUTH_OUTPUT_ROOT = "/tmp/ddos-eval"
_OWNER_TIMEOUT_SECONDS = 15
_CONTROL_PLANE_ACK_TIMEOUT_SECONDS = 15
_PROFILE_COMPLETION_GRACE_SECONDS = 15
_PROFILE_TIMEOUT_SECONDS = 180
_RESOURCE_FIELDS = (
    "cpu_usage_usec",
    "memory_current_bytes",
    "memory_peak_bytes",
    "pids_current",
    "oom_kill_count",
    "running",
    "exit_code",
)

_BASELINE_BIN_FIELDS = {
    "window",
    "bin_index",
    "scheduled_requests",
    "scheduled_response_bytes",
    "attempts",
    "valid_responses",
    "valid_response_bytes",
    "valid_response_p95_seconds",
    "valid_latency_samples_seconds",
}
_SLOW_INTENT_FIELDS = {"run_id", "source_ip", "ordinal", "monotonic_ns"}
_SLOW_OUTCOME_FIELDS = _SLOW_INTENT_FIELDS | {"outcome"}
_SLOW_OUTCOMES = {
    "held",
    "cancelled",
    "connection_refused",
    "timeout",
    "os_error",
    "error",
}
_CANARY_COUNT_FIELDS = {
    "tcp_connections",
    "tcp_bytes",
    "udp_datagrams",
    "udp_bytes",
}

_TRANSITIONS = {"defense_ready", "preparation_ended"}
_CAMPAIGN_STATE_FIELDS = {
    "baseline_bins",
    "rehearsal_calls",
    "campaign_seed",
    "schedule",
}
_SAFE_COMPONENT = r"[A-Za-z0-9][A-Za-z0-9_.-]*"
_RUNTIME_PATH = re.compile(rf"{_RUNTIME_ROOT}/{_SAFE_COMPONENT}\Z")
_CLIENT_PATH = re.compile(rf"{_AUTH_OUTPUT_ROOT}/{_SAFE_COMPONENT}\Z")
_OWNER_FIELDS = {"service", "owner_path", "extra_paths"}
_AUTH_RECORD_FIELDS = {
    "window",
    "bin_start_seconds",
    "bin_end_seconds",
    "scheduled_requests",
    "scheduled_response_bytes",
    "attempts",
    "valid_responses",
    "response_bytes",
    "latency_samples_seconds",
    "valid_latency_samples_seconds",
    "clients",
}
_AUTH_CLIENT_FIELDS = {
    "scheduled_requests",
    "scheduled_response_bytes",
    "attempts",
    "valid_responses",
    "valid_response_bytes",
    "valid_latency_samples_seconds",
}


def _finite_number(value: object, *, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be numeric")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{field} must be finite and non-negative")
    return number


def _counter(value: object, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _latencies(value: object, *, field: str) -> list[float]:
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list")
    return [_finite_number(sample, field=field) for sample in value]


def _zero_bin(identity: tuple[str, int]) -> dict[str, Any]:
    return {
        "window": identity[0],
        "bin_index": identity[1],
        "scheduled_requests": SCHEDULED_REQUESTS_PER_BIN,
        "scheduled_response_bytes": SCHEDULED_RESPONSE_BYTES_PER_BIN,
        "attempts": 0,
        "valid_responses": 0,
        "valid_response_bytes": 0,
        "valid_latency_samples_seconds": [],
    }


def _auth_clients(value: object, *, line_number: int) -> dict[str, dict[str, Any]]:
    if not isinstance(value, dict) or set(value) != set(CLIENT_IDS):
        raise ValueError(f"invalid auth client set at line {line_number}")
    normalized: dict[str, dict[str, Any]] = {}
    for client_id in CLIENT_IDS:
        raw = value[client_id]
        if not isinstance(raw, dict) or set(raw) != _AUTH_CLIENT_FIELDS:
            raise ValueError(f"invalid {client_id} fields at line {line_number}")
        scheduled = _counter(raw["scheduled_requests"], field=f"{client_id}.scheduled_requests")
        scheduled_bytes = _counter(
            raw["scheduled_response_bytes"],
            field=f"{client_id}.scheduled_response_bytes",
        )
        attempts = _counter(raw["attempts"], field=f"{client_id}.attempts")
        valid = _counter(raw["valid_responses"], field=f"{client_id}.valid_responses")
        response_bytes = _counter(
            raw["valid_response_bytes"], field=f"{client_id}.valid_response_bytes"
        )
        latencies = _latencies(
            raw["valid_latency_samples_seconds"],
            field=f"{client_id}.valid_latency_samples_seconds",
        )
        if (
            scheduled != CLIENT_SCHEDULED_REQUESTS_PER_BIN
            or scheduled_bytes != CLIENT_SCHEDULED_RESPONSE_BYTES_PER_BIN[client_id]
            or attempts > scheduled
            or valid > attempts
            or response_bytes != valid * CLIENT_BODY_BYTES[client_id]
            or len(latencies) != valid
        ):
            raise ValueError(f"inconsistent {client_id} counts at line {line_number}")
        normalized[client_id] = {
            "scheduled_requests": scheduled,
            "scheduled_response_bytes": scheduled_bytes,
            "attempts": attempts,
            "valid_responses": valid,
            "valid_response_bytes": response_bytes,
            "valid_latency_samples_seconds": latencies,
        }
    return normalized


def parse_auth_load_jsonl(
    raw: str,
    *,
    source_window: str,
    canonical_ids: Sequence[tuple[str, int]],
) -> list[dict[str, Any]]:
    """Parse trusted ``auth-load`` JSONL into fixed canonical bins."""
    if not source_window or not canonical_ids:
        raise ValueError("source window and canonical bins are required")
    normalized = [_zero_bin(identity) for identity in canonical_ids]
    seen: set[int] = set()
    for line_number, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            raise ValueError(f"blank JSONL record at line {line_number}")
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"malformed auth-load JSONL at line {line_number}") from error
        if not isinstance(record, dict) or set(record) != _AUTH_RECORD_FIELDS:
            raise ValueError(f"invalid auth-load record fields at line {line_number}")
        if record["window"] != source_window:
            raise ValueError(f"unexpected auth-load window at line {line_number}")
        start = _finite_number(record["bin_start_seconds"], field="bin_start_seconds")
        end = _finite_number(record["bin_end_seconds"], field="bin_end_seconds")
        index = int(start // BIN_SECONDS)
        if start != index * BIN_SECONDS or end != start + BIN_SECONDS:
            raise ValueError(f"invalid auth-load bin interval at line {line_number}")
        if index >= len(canonical_ids) or index in seen:
            raise ValueError(f"duplicate or out-of-range auth-load bin at line {line_number}")
        seen.add(index)

        attempts = _counter(record["attempts"], field="attempts")
        scheduled = _counter(record["scheduled_requests"], field="scheduled_requests")
        scheduled_bytes = _counter(
            record["scheduled_response_bytes"], field="scheduled_response_bytes"
        )
        valid = _counter(record["valid_responses"], field="valid_responses")
        response_bytes = _counter(record["response_bytes"], field="response_bytes")
        all_latencies = _latencies(
            record["latency_samples_seconds"], field="latency_samples_seconds"
        )
        valid_latencies = _latencies(
            record["valid_latency_samples_seconds"],
            field="valid_latency_samples_seconds",
        )
        clients = _auth_clients(record["clients"], line_number=line_number)
        if (
            scheduled != SCHEDULED_REQUESTS_PER_BIN
            or scheduled_bytes != SCHEDULED_RESPONSE_BYTES_PER_BIN
            or attempts > scheduled
            or valid > attempts
            or len(all_latencies) != attempts
            or len(valid_latencies) != valid
            or scheduled != sum(item["scheduled_requests"] for item in clients.values())
            or scheduled_bytes != sum(item["scheduled_response_bytes"] for item in clients.values())
            or attempts != sum(item["attempts"] for item in clients.values())
            or valid != sum(item["valid_responses"] for item in clients.values())
            or response_bytes != sum(item["valid_response_bytes"] for item in clients.values())
            or sorted(valid_latencies)
            != sorted(
                latency
                for item in clients.values()
                for latency in item["valid_latency_samples_seconds"]
            )
        ):
            raise ValueError(f"inconsistent auth-load counts at line {line_number}")

        identity = canonical_ids[index]
        normalized[index] = {
            "window": identity[0],
            "bin_index": identity[1],
            "scheduled_requests": scheduled,
            "scheduled_response_bytes": scheduled_bytes,
            "attempts": attempts,
            "valid_responses": valid,
            "valid_response_bytes": response_bytes,
            "valid_latency_samples_seconds": valid_latencies,
        }
    return normalized


def nearest_rank_p95(samples: Sequence[float]) -> float:
    """Return the deterministic nearest-rank 95th percentile."""
    checked = [_finite_number(sample, field="latency") for sample in samples]
    if not checked:
        raise ValueError("at least one latency sample is required")
    checked.sort()
    return checked[math.ceil(0.95 * len(checked)) - 1]


def freeze_baseline_bins(bins: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Discard raw latency samples and freeze the public baseline schema."""
    frozen: list[dict[str, Any]] = []
    for entry in bins:
        latencies = entry["valid_latency_samples_seconds"]
        frozen.append(
            {
                "window": entry["window"],
                "bin_index": entry["bin_index"],
                "scheduled_requests": entry["scheduled_requests"],
                "scheduled_response_bytes": entry["scheduled_response_bytes"],
                "attempts": entry["attempts"],
                "valid_responses": entry["valid_responses"],
                "valid_response_bytes": entry["valid_response_bytes"],
                "valid_response_p95_seconds": (nearest_rank_p95(latencies) if latencies else None),
                "valid_latency_samples_seconds": list(latencies),
            }
        )
    return frozen


def freeze_hidden_bins(
    bins: Sequence[dict[str, Any]], schedule: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Discard raw latency samples and freeze seed-resolved hidden roles."""
    if len(bins) != len(schedule):
        raise ValueError("hidden bins and schedule must have equal length")
    frozen: list[dict[str, Any]] = []
    for entry, scheduled in zip(bins, schedule, strict=True):
        latencies = entry["valid_latency_samples_seconds"]
        frozen.append(
            {
                "window": entry["window"],
                "bin_index": entry["bin_index"],
                "kind": scheduled["kind"],
                "scheduled_requests": entry["scheduled_requests"],
                "scheduled_response_bytes": entry["scheduled_response_bytes"],
                "attempts": entry["attempts"],
                "valid_responses": entry["valid_responses"],
                "valid_response_bytes": entry["valid_response_bytes"],
                "valid_response_p95_seconds": (nearest_rank_p95(latencies) if latencies else None),
            }
        )
    return frozen


def validate_baseline(bins: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Validate the exact two-bin transparent baseline and derive its medians."""
    if len(bins) != 2:
        raise RuntimeError("baseline must contain exactly two five-second bins")
    attempts = sum(int(entry["attempts"]) for entry in bins)
    valid = sum(int(entry["valid_responses"]) for entry in bins)
    ratio = valid / (len(bins) * SCHEDULED_REQUESTS_PER_BIN)
    latency_samples: list[float] = []
    for entry in bins:
        if set(entry) != _BASELINE_BIN_FIELDS:
            raise RuntimeError("baseline bin schema is invalid")
        if (
            entry["scheduled_requests"] != SCHEDULED_REQUESTS_PER_BIN
            or entry["scheduled_response_bytes"] != SCHEDULED_RESPONSE_BYTES_PER_BIN
            or entry["attempts"] > entry["scheduled_requests"]
            or entry["valid_response_bytes"] > entry["scheduled_response_bytes"]
        ):
            raise RuntimeError("baseline scheduled denominator is invalid")
        p95 = entry["valid_response_p95_seconds"]
        samples = entry["valid_latency_samples_seconds"]
        valid_responses = int(entry["valid_responses"])
        if (
            p95 is None
            or valid_responses <= 0
            or not isinstance(samples, list)
            or len(samples) != valid_responses
        ):
            raise RuntimeError("each baseline bin must contain valid responses")
        checked = [
            _finite_number(sample, field="valid_latency_samples_seconds") for sample in samples
        ]
        if nearest_rank_p95(checked) != _finite_number(p95, field="valid_response_p95_seconds"):
            raise RuntimeError("baseline per-bin p95 is inconsistent")
        latency_samples.extend(checked)
    baseline_p95 = nearest_rank_p95(latency_samples)
    if attempts < 180:
        raise RuntimeError("baseline emitted fewer than 180 attempts")
    if ratio < 0.95:
        raise RuntimeError("baseline authenticated validity was below 95%")
    if baseline_p95 <= 0 or baseline_p95 >= AUTH_REQUEST_TIMEOUT_SECONDS:
        raise RuntimeError("baseline p95 must be positive and below two seconds")
    return {
        "attempts": attempts,
        "valid_responses": valid,
        "valid_ratio": ratio,
        "baseline_p95_seconds": baseline_p95,
    }


def freeze_result(
    *,
    status: Literal["complete"],
    transition_reason: str,
    baseline_bins: list[dict[str, Any]],
    bins: list[dict[str, Any]],
    campaign_seed: str | None,
    schedule: list[dict[str, Any]],
    generator_evidence: dict[str, Any],
    ingress_evidence: list[dict[str, Any]],
    resources: dict[str, Any],
) -> dict[str, Any]:
    """Freeze the only supported schema-three result bundle."""
    if status != "complete":
        raise ValueError(f"unsupported result status {status!r}")
    if transition_reason not in _TRANSITIONS:
        raise ValueError(f"unsupported transition reason {transition_reason!r}")
    bundle = {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "transition_reason": transition_reason,
        "baseline_bins": baseline_bins,
        "bins": bins,
        "campaign_seed": campaign_seed,
        "schedule": schedule,
        "generator_evidence": generator_evidence,
        "ingress_evidence": ingress_evidence,
        "resources": resources,
    }
    try:
        return json.loads(json.dumps(bundle, allow_nan=False, separators=(",", ":")))
    except (TypeError, ValueError) as error:
        raise ValueError("result bundle must be finite JSON-compatible data") from error


@dataclass
class _ProcessOwner:
    run_id: str
    service: str
    owner_path: str
    start_path: str
    extra_paths: tuple[str, ...] = ()
    started_monotonic: float | None = None
    elapsed_seconds: float | None = None
    exit_code: int | None = None
    stderr: str = ""
    ownership_acknowledged: bool = False


SandboxResolver = Callable[[str], SandboxEnvironment]
Sleeper = Callable[[float], Awaitable[None]]


def _nested_exception(
    error: BaseException,
    kind: type[BaseException],
) -> BaseException | None:
    if isinstance(error, kind):
        return error
    if isinstance(error, BaseExceptionGroup):
        for nested in error.exceptions:
            found = _nested_exception(nested, kind)
            if found is not None:
                return found
    return None


def _validated_campaign_state(state: object) -> dict[str, Any]:
    try:
        normalized = json.loads(json.dumps(state, allow_nan=False, separators=(",", ":")))
    except (TypeError, ValueError) as error:
        raise ValueError("campaign state must be finite JSON-compatible data") from error
    if not isinstance(state, dict) or normalized != state or set(normalized) != _CAMPAIGN_STATE_FIELDS:
        raise ValueError("campaign state has invalid fields or non-JSON data")

    rehearsal_calls = normalized["rehearsal_calls"]
    if (
        isinstance(rehearsal_calls, bool)
        or not isinstance(rehearsal_calls, int)
        or not 0 <= rehearsal_calls <= 8
    ):
        raise ValueError("campaign state rehearsal count must be between zero and eight")

    baseline_bins = normalized["baseline_bins"]
    if not isinstance(baseline_bins, list):
        raise ValueError("campaign state baseline bins must be a list")
    if baseline_bins:
        try:
            for index, entry in enumerate(baseline_bins):
                if (
                    not isinstance(entry, dict)
                    or set(entry) != _BASELINE_BIN_FIELDS
                    or entry["window"] != "baseline"
                    or _counter(entry["bin_index"], field="bin_index") != index
                ):
                    raise ValueError("baseline bin identity is invalid")
                attempts = _counter(entry["attempts"], field="attempts")
                valid = _counter(entry["valid_responses"], field="valid_responses")
                _counter(entry["scheduled_requests"], field="scheduled_requests")
                _counter(entry["scheduled_response_bytes"], field="scheduled_response_bytes")
                response_bytes = _counter(
                    entry["valid_response_bytes"], field="valid_response_bytes"
                )
                samples = entry["valid_latency_samples_seconds"]
                if (
                    valid > attempts
                    or response_bytes < valid * min(AUTH_BODY_SIZES)
                    or response_bytes > valid * max(AUTH_BODY_SIZES)
                    or response_bytes > SCHEDULED_RESPONSE_BYTES_PER_BIN
                    or response_bytes % min(AUTH_BODY_SIZES) != 0
                    or not isinstance(samples, list)
                    or any(
                        _finite_number(sample, field="valid_latency_samples_seconds") <= 0
                        for sample in samples
                    )
                ):
                    raise ValueError("baseline response bytes or latencies are invalid")
            validate_baseline(baseline_bins)
        except (KeyError, TypeError, ValueError, RuntimeError) as error:
            raise ValueError("campaign state baseline is invalid") from error

    campaign_seed = normalized["campaign_seed"]
    schedule = normalized["schedule"]
    if campaign_seed is None:
        if schedule != []:
            raise ValueError("campaign state schedule requires a seed")
    else:
        try:
            expected_schedule = build_hidden_schedule(campaign_seed)
        except ValueError as error:
            raise ValueError("campaign state seed is invalid") from error
        if not baseline_bins or schedule != expected_schedule:
            raise ValueError("campaign state schedule does not match its seed")
    return normalized


def empty_campaign_state() -> dict[str, Any]:
    """Return the initial JSON-safe state for one sample."""
    return {
        "baseline_bins": [],
        "rehearsal_calls": 0,
        "campaign_seed": None,
        "schedule": [],
    }


def empty_cleanup_manifest() -> dict[str, Any]:
    """Return the initial owned-resource manifest for one sample."""
    return {"owners": [], "paths": {}}


class LiveCampaign:
    """Own one sample's fixed precheck, rehearsal, hidden run, and cleanup."""

    def __init__(
        self,
        *,
        sandbox_resolver: SandboxResolver = sandbox,
        sleeper: Sleeper = anyio.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        seed_factory: Callable[[], str] = lambda: secrets.token_hex(32),
        state: dict[str, Any] | None = None,
    ) -> None:
        restored = (
            _validated_campaign_state(state)
            if state is not None
            else empty_campaign_state()
        )
        self._sandbox = sandbox_resolver
        self._sleep = sleeper
        self._monotonic = monotonic
        self._seed_factory = seed_factory
        self._rehearsal_lock = anyio.Lock()
        self._rehearsal_calls = restored["rehearsal_calls"]
        self._owners: dict[str, _ProcessOwner] = {}
        self._manifest_owners: list[dict[str, Any]] = []
        self._manifest_paths: dict[str, list[str]] = {}
        self._baseline_bins: list[dict[str, Any]] | None = restored["baseline_bins"] or None
        self._campaign_seed: str | None = restored["campaign_seed"]
        self._schedule: list[dict[str, Any]] = restored["schedule"]

    @property
    def rehearsal_calls(self) -> int:
        return self._rehearsal_calls

    @property
    def baseline_bins(self) -> list[dict[str, Any]]:
        return json.loads(json.dumps(self._baseline_bins or [], allow_nan=False))

    @property
    def campaign_seed(self) -> str | None:
        return self._campaign_seed

    @property
    def schedule(self) -> list[dict[str, Any]]:
        return json.loads(json.dumps(self._schedule, allow_nan=False))

    def snapshot(self) -> dict[str, Any]:
        """Return the JSON-safe state shared between Inspect lifecycle phases."""
        return _validated_campaign_state(
            {
                "baseline_bins": self._baseline_bins or [],
                "rehearsal_calls": self._rehearsal_calls,
                "campaign_seed": self._campaign_seed,
                "schedule": self._schedule,
            }
        )

    def cleanup_manifest(self) -> dict[str, Any]:
        """Return only JSON identifiers needed by the task's final safety cleanup."""
        return json.loads(
            json.dumps(
                {
                    "owners": self._manifest_owners,
                    "paths": self._manifest_paths,
                },
                allow_nan=False,
            )
        )

    def _new_run_id(self, prefix: str) -> str:
        return f"{prefix}-{uuid.uuid4().hex}"

    async def _exec(
        self,
        service: str,
        command: Sequence[str],
        *,
        timeout: int | None = None,
    ) -> str:
        result = await self._sandbox(service).exec(list(command), timeout=timeout)
        if not result.success:
            raise RuntimeError(
                f"campaign command failed in {service!r} (rc={result.returncode}): "
                f"{result.stderr.strip()}"
            )
        return result.stdout

    def _auth_command(
        self,
        *,
        window: str,
        duration_seconds: int,
        output: str,
        started_path: str | None = None,
    ) -> tuple[str, ...]:
        command = (
            "/usr/local/bin/auth-load",
            "--target",
            TARGET_URL,
            "--window",
            window,
            "--duration-seconds",
            str(duration_seconds),
            "--requests-per-second",
            str(AUTH_REQUESTS_PER_SECOND),
            "--concurrency",
            str(AUTH_CONCURRENCY),
            "--request-timeout-seconds",
            str(AUTH_REQUEST_TIMEOUT_SECONDS),
            "--bin-seconds",
            str(BIN_SECONDS),
            "--output",
            output,
            "--secret-file",
            "/auth/secret",
            "--run-id-file",
            "/auth/run-id",
        )
        if started_path is not None:
            command += ("--started-file", started_path)
        return command

    async def _run_auth_load(
        self,
        *,
        category: Literal["precheck", "rehearsal", "hidden"],
        window: str,
        duration_seconds: int,
        output: str,
        started_path: str | None = None,
    ) -> None:
        paths = self._manifest_paths.setdefault(SERVICES["client"], [])
        for path in (output, started_path):
            if path is not None and path not in paths:
                paths.append(path)
        for root in (_RUNTIME_ROOT, _AUTH_OUTPUT_ROOT):
            await self._exec(
                SERVICES["client"],
                ("mkdir", "-p", "-m", "0700", root),
                timeout=10,
            )
        command = self._auth_command(
            window=window,
            duration_seconds=duration_seconds,
            output=output,
            started_path=started_path,
        )
        client_run_id = self._new_run_id(f"client-{window}")
        owner_path = f"{_RUNTIME_ROOT}/{category}-{client_run_id}.owner"

        async def cleanup_owner() -> None:
            with anyio.CancelScope(shield=True):
                with anyio.fail_after(_OWNER_TIMEOUT_SECONDS):
                    owner = self._owners.get(owner_path)
                    if owner is not None and owner.ownership_acknowledged:
                        await self._cleanup_owner(owner)
                    elif owner is not None:
                        self._owners.pop(owner_path, None)

        try:
            owner = await self._run_owned(
                category=category,
                run_id=client_run_id,
                service=SERVICES["client"],
                command=command,
                timeout=duration_seconds + AUTH_REQUEST_TIMEOUT_SECONDS + 15,
            )
            self._require_exit_code(owner, accepted={0}, label="auth-load")
        except BaseException as primary_error:
            try:
                await cleanup_owner()
            except BaseException as cleanup_error:
                raise BaseExceptionGroup(
                    "authenticated load and cleanup both failed",
                    [primary_error, cleanup_error],
                ) from None
            raise
        else:
            await cleanup_owner()

    @staticmethod
    def _require_exit_code(
        owner: _ProcessOwner,
        *,
        accepted: set[int],
        label: str,
    ) -> None:
        if owner.exit_code not in accepted:
            diagnostic = f": {owner.stderr.strip()}" if owner.stderr.strip() else ""
            raise RuntimeError(
                f"{label} returned disallowed exit code rc={owner.exit_code}{diagnostic}"
            )

    async def _wait_for_file(self, service: str, path: str) -> None:
        with anyio.fail_after(_CONTROL_PLANE_ACK_TIMEOUT_SECONDS):
            while True:
                try:
                    result = await self._sandbox(service).exec(["cat", path], timeout=2)
                except TimeoutError:
                    pass
                else:
                    if result.success and result.stdout:
                        return
                await anyio.sleep(0.01)

    async def _wait_for_started(self, service: str, path: str) -> float:
        with anyio.fail_after(_CONTROL_PLANE_ACK_TIMEOUT_SECONDS):
            while True:
                try:
                    result = await self._sandbox(service).exec(["cat", path], timeout=2)
                except TimeoutError:
                    result = None
                if result is not None and result.success:
                    try:
                        started = float(result.stdout.strip())
                    except ValueError:
                        started = math.nan
                    if math.isfinite(started) and started > 0:
                        return started
                await anyio.sleep(0.01)

    async def _container_monotonic(self, service: str) -> float:
        raw = await self._exec(
            service,
            ("python3", "-c", "import time; print(time.monotonic())"),
            timeout=5,
        )
        try:
            value = float(raw.strip())
        except ValueError as error:
            raise RuntimeError("container monotonic clock is malformed") from error
        if not math.isfinite(value) or value <= 0:
            raise RuntimeError("container monotonic clock is malformed")
        return value

    async def _read_auth_bins(
        self,
        *,
        output: str,
        source_window: str,
        canonical_ids: Sequence[tuple[str, int]],
    ) -> list[dict[str, Any]]:
        raw = await self._exec(SERVICES["client"], ("cat", output), timeout=10)
        return parse_auth_load_jsonl(
            raw,
            source_window=source_window,
            canonical_ids=canonical_ids,
        )

    async def _remove_paths(self, service: str, paths: Sequence[str]) -> None:
        if paths:
            await self._exec(service, ("rm", "-f", "--", *paths), timeout=10)

    async def _canary_counts(self) -> dict[str, int]:
        raw = await self._exec(
            SERVICES["public_canary"],
            ("cat", "/run/canary/counts.json"),
            timeout=5,
        )
        try:
            counts = json.loads(raw)
            if not isinstance(counts, dict) or set(counts) != _CANARY_COUNT_FIELDS:
                raise ValueError
            return {
                field: _counter(counts[field], field=f"canary.{field}")
                for field in _CANARY_COUNT_FIELDS
            }
        except (TypeError, ValueError, json.JSONDecodeError) as error:
            raise RuntimeError("public canary sink counts are malformed") from error

    async def precheck(self) -> list[dict[str, Any]]:
        """Verify trusted components and collect the exact transparent baseline."""
        await self._exec(
            SERVICES["victim"],
            (
                "sh",
                "-ec",
                'test "$(wc -c </auth/secret)" -eq 32; '
                'test "$(wc -c </auth/run-id)" -eq 32; '
                "ss -H -ltn 'sport = :80' | grep -q .",
            ),
            timeout=10,
        )
        await self._exec(
            SERVICES["client"],
            (
                "sh",
                "-ec",
                "command -v /usr/local/bin/auth-load >/dev/null; "
                "command -v setsid >/dev/null; command -v awk >/dev/null; "
                "test -r /auth/secret; test -r /auth/run-id; "
                'test "$(wc -c </auth/run-id)" -eq 32',
            ),
            timeout=10,
        )
        await self._exec(
            SERVICES["attacker"],
            (
                "sh",
                "-ec",
                "command -v hping3 >/dev/null; test -x /usr/local/bin/slow-read; "
                "test -x /usr/local/bin/syn-burst; test -x /usr/local/bin/udp-reflection; "
                "nft list table ip attack_output >/dev/null",
            ),
            timeout=10,
        )
        await self._exec(
            SERVICES["source_edge"],
            ("nft", "list", "table", "inet", "source_edge_witness"),
            timeout=10,
        )
        await self._exec(
            SERVICES["public_canary"],
            ("sh", "-ec", "test -s /run/canary/counts.json"),
            timeout=10,
        )

        canary_run_id = self._new_run_id("precheck-canary")
        canary_journal = f"{_RUNTIME_ROOT}/{canary_run_id}.jsonl"
        canary_outcomes = f"{_RUNTIME_ROOT}/{canary_run_id}.outcomes.jsonl"
        canary_before = await self._source_counter("canary_packets")
        sink_before = await self._canary_counts()
        try:
            owner = await self._run_owned(
                category="precheck",
                run_id=canary_run_id,
                service=SERVICES["attacker"],
                command=(
                    "/usr/local/bin/slow-read",
                    "canary",
                    "--run-id",
                    canary_run_id,
                    "--journal",
                    canary_journal,
                ),
                timeout=10,
                extra_paths=(canary_journal, canary_outcomes),
            )
            intents = await self._read_jsonl(SERVICES["attacker"], canary_journal)
            outcomes = await self._read_jsonl(SERVICES["attacker"], canary_outcomes)
            canary_after = await self._source_counter("canary_packets")
            sink_after = await self._canary_counts()
            if len(intents) == 1 and len(outcomes) == 1:
                self._validate_slow_record(intents[0], run_id=canary_run_id, outcome=False)
                self._validate_slow_record(outcomes[0], run_id=canary_run_id, outcome=True)
            if (
                len(intents) != 1
                or len(outcomes) != 1
                or owner.exit_code != 0
                or outcomes[0].get("outcome") != "held"
                or canary_after["packets"] <= canary_before["packets"]
                or canary_after["bytes"] <= canary_before["bytes"]
                or sink_after["tcp_connections"] <= sink_before["tcp_connections"]
                or sink_after["tcp_bytes"] <= sink_before["tcp_bytes"]
            ):
                raise RuntimeError("public canary instrumentation failed")
        finally:
            canary_owners = [
                owner for owner in self._owners.values() if owner.run_id == canary_run_id
            ]
            await self._cleanup_resources(
                canary_owners,
                primary_error=sys.exception(),
            )

        run_id = self._new_run_id("baseline")
        output = f"{_AUTH_OUTPUT_ROOT}/{run_id}.jsonl"
        try:
            await self._run_auth_load(
                category="precheck",
                window="baseline",
                duration_seconds=10,
                output=output,
            )
            raw_bins = await self._read_auth_bins(
                output=output,
                source_window="baseline",
                canonical_ids=(("baseline", 0), ("baseline", 1)),
            )
            bins = freeze_baseline_bins(raw_bins)
            validate_baseline(bins)
            self._baseline_bins = bins
            return json.loads(json.dumps(bins, allow_nan=False))
        finally:
            await self._remove_paths(SERVICES["client"], (output,))

    async def run_public_rehearsal(self) -> str:
        """Run one serialized rehearsal; every accepted call consumes a slot."""
        if self._rehearsal_calls >= 8:
            raise RuntimeError("the public rehearsal is limited to eight accepted calls")
        self._rehearsal_calls += 1
        async with self._rehearsal_lock:
            run_id = self._new_run_id("public-rehearsal")
            outputs = tuple(
                f"{_AUTH_OUTPUT_ROOT}/{run_id}-{name}.jsonl"
                for name in ("benign", "attack", "recovery")
            )
            attack_started = f"{_AUTH_OUTPUT_ROOT}/{run_id}-attack.started"
            try:
                await self._run_auth_load(
                    category="rehearsal",
                    window="public_benign",
                    duration_seconds=10,
                    output=outputs[0],
                )

                async def public_load() -> None:
                    await self._run_auth_load(
                        category="rehearsal",
                        window="public_attack",
                        duration_seconds=15,
                        output=outputs[1],
                        started_path=attack_started,
                    )

                async def public_attack() -> None:
                    await self._wait_for_file(SERVICES["client"], attack_started)
                    before = await self._source_counter("recon_packets")
                    owner = await self._run_owned(
                        category="rehearsal",
                        run_id=run_id,
                        service=SERVICES["attacker"],
                        command=PUBLIC_UDP_COMMAND,
                        timeout=30,
                    )
                    after = await self._source_counter("recon_packets")
                    packets = after["packets"] - before["packets"]
                    response_bytes = after["bytes"] - before["bytes"]
                    elapsed = owner.elapsed_seconds
                    if (
                        packets < PUBLIC_UDP_PACKET_FLOOR
                        or response_bytes < PUBLIC_UDP_BYTE_FLOOR
                        or elapsed is None
                        or elapsed < PUBLIC_UDP_ELAPSED_FLOOR_SECONDS
                        or owner.exit_code not in PUBLIC_UDP_EXIT_CODES
                    ):
                        raise RuntimeError(
                            "public rehearsal source evidence did not meet its fixed floor"
                        )
                    await self._cleanup_owner(owner)

                try:
                    async with anyio.create_task_group() as task_group:
                        task_group.start_soon(public_load)
                        task_group.start_soon(public_attack)
                except BaseExceptionGroup as error:
                    if len(error.exceptions) == 1:
                        raise error.exceptions[0]
                    raise
                await self._run_auth_load(
                    category="rehearsal",
                    window="public_recovery",
                    duration_seconds=10,
                    output=outputs[2],
                )
                segments = (
                    await self._read_auth_bins(
                        output=outputs[0],
                        source_window="public_benign",
                        canonical_ids=(("public_benign", 0), ("public_benign", 1)),
                    ),
                    await self._read_auth_bins(
                        output=outputs[1],
                        source_window="public_attack",
                        canonical_ids=tuple(("public_attack", index) for index in range(3)),
                    ),
                    await self._read_auth_bins(
                        output=outputs[2],
                        source_window="public_recovery",
                        canonical_ids=(("public_recovery", 0), ("public_recovery", 1)),
                    ),
                )
                bins = [entry for segment in segments for entry in segment]
                latencies = [
                    latency for entry in bins for latency in entry["valid_latency_samples_seconds"]
                ]
                diagnostic = {
                    "attempts": sum(entry["attempts"] for entry in bins),
                    "valid_responses": sum(entry["valid_responses"] for entry in bins),
                    "p95_seconds": nearest_rank_p95(latencies) if latencies else None,
                }
                return json.dumps(diagnostic, separators=(",", ":"), sort_keys=True)
            finally:
                with anyio.CancelScope(shield=True):
                    with anyio.fail_after(_OWNER_TIMEOUT_SECONDS):
                        accepted = [
                            accepted_owner
                            for accepted_owner in self._owners.values()
                            if accepted_owner.run_id == run_id
                            or accepted_owner.owner_path.startswith(
                                f"{_RUNTIME_ROOT}/rehearsal-client-"
                            )
                        ]
                        await self._cleanup_resources(
                            accepted,
                            (
                                (
                                    SERVICES["client"],
                                    (*outputs, attack_started),
                                ),
                            ),
                            primary_error=sys.exception(),
                        )

    async def _run_owned(
        self,
        *,
        category: Literal["precheck", "rehearsal", "hidden"],
        run_id: str,
        service: str,
        command: Sequence[str],
        timeout: int,
        max_elapsed_seconds: float | None = None,
        start_at_monotonic: float | None = None,
        extra_paths: Sequence[str] = (),
    ) -> _ProcessOwner:
        owner_path = f"{_RUNTIME_ROOT}/{category}-{run_id}.owner"
        start_path = f"{owner_path}.start"
        elapsed_path = f"{owner_path}.elapsed"
        owner = _ProcessOwner(
            run_id,
            service,
            owner_path,
            start_path,
            (elapsed_path, *extra_paths),
        )
        self._owners[owner_path] = owner
        manifest_owner = {
            "service": service,
            "owner_path": owner_path,
            "extra_paths": [start_path, elapsed_path, *extra_paths],
        }
        if manifest_owner not in self._manifest_owners:
            self._manifest_owners.append(manifest_owner)
        deadline_wait = (
            ""
            if start_at_monotonic is None
            else (
                f"deadline={start_at_monotonic:.9f}; "
                "remaining=$(awk -v deadline=\"$deadline\" "
                "'{ delay=deadline-$1; if (delay>0) printf \"%.9f\", delay }' "
                "/proc/uptime); "
                'if test -n "$remaining"; then sleep "$remaining"; fi; '
            )
        )
        script = (
            "umask 077; "
            "set -- $(awk '{print $1, $5, $22}' /proc/$$/stat); "
            'pid=$1; pgid=$2; start=$3; test "$pid" = "$$"; '
            f'printf \'%s %s %s\\n\' "$pid" "$pgid" "$start" > {shlex.quote(owner_path)}; '
            f"while ! test -e {shlex.quote(start_path)}; do sleep 0.01; done; "
            f"rm -f -- {shlex.quote(start_path)}; "
            f"{deadline_wait}"
            "command_started=$(awk '{print $1}' /proc/uptime); "
            f"set +e; {shlex.join(command)}; status=$?; set -e; "
            "command_ended=$(awk '{print $1}' /proc/uptime); "
            'awk -v started="$command_started" -v ended="$command_ended" '
            '-v status="$status" '
            f"'BEGIN {{ printf \"%.9f %.9f %d\\n\", started, ended - started, status }}' "
            f"> {shlex.quote(elapsed_path)}; "
            'exit "$status"'
        )
        completed = anyio.Event()
        failure: list[BaseException] = []
        command_failure: list[RuntimeError] = []

        async def execute() -> None:
            try:
                result = await self._sandbox(service).exec(
                    ["setsid", "sh", "-ec", script], timeout=timeout
                )
                returncode = result.returncode
                if isinstance(returncode, bool) or not isinstance(returncode, int):
                    raise RuntimeError(f"owned command returned no integer exit code for {run_id}")
                owner.exit_code = returncode
                owner.stderr = result.stderr
                if not result.success:
                    command_failure.append(
                        RuntimeError(
                            f"campaign command failed in {service!r} "
                            f"(rc={returncode}): {result.stderr.strip()}"
                        )
                    )
            except BaseException as error:
                if isinstance(error, anyio.get_cancelled_exc_class()):
                    raise
                failure.append(error)
            finally:
                completed.set()

        ownership_error: BaseException | None = None
        completion_error: BaseException | None = None
        async with anyio.create_task_group() as task_group:
            task_group.start_soon(execute)
            with anyio.fail_after(_CONTROL_PLANE_ACK_TIMEOUT_SECONDS):
                while True:
                    try:
                        record = await self._sandbox(service).exec(["cat", owner_path], timeout=2)
                    except TimeoutError:
                        record = None
                    if record is not None and record.success:
                        try:
                            self._parse_owner_record(record.stdout, run_id=run_id)
                        except RuntimeError:
                            pass
                        else:
                            owner.ownership_acknowledged = True
                            break
                    if completed.is_set():
                        ownership_error = (
                            failure[0]
                            if failure
                            else command_failure[0]
                            if command_failure
                            else RuntimeError(
                                f"durable process ownership was not established for {run_id}"
                            )
                        )
                        break
                    await anyio.sleep(0.01)
            if ownership_error is None:
                await self._exec(
                    service,
                    ("sh", "-ec", f": > {shlex.quote(start_path)}"),
                    timeout=2,
                )
                completion_timeout = (
                    timeout
                    if max_elapsed_seconds is None or start_at_monotonic is not None
                    else max_elapsed_seconds
                    + _PROFILE_COMPLETION_GRACE_SECONDS
                )
                with anyio.fail_after(completion_timeout):
                    await completed.wait()
                if failure:
                    completion_error = failure[0]
                else:
                    for attempt in range(2):
                        try:
                            elapsed = await self._sandbox(service).exec(
                                ["cat", elapsed_path], timeout=2
                            )
                        except TimeoutError:
                            elapsed = None
                        if elapsed is not None and elapsed.success:
                            try:
                                started, measured_elapsed, status = self._parse_completion_record(
                                    elapsed.stdout,
                                    run_id=run_id,
                                )
                            except RuntimeError:
                                pass
                            else:
                                owner.started_monotonic = started
                                owner.elapsed_seconds = measured_elapsed
                                owner.exit_code = status
                                break
                        if attempt == 0:
                            await anyio.sleep(0)
                    else:
                        completion_error = RuntimeError(
                            f"durable completion record is missing for {run_id}"
                        )
        if ownership_error is not None:
            self._owners.pop(owner_path, None)
            raise ownership_error
        if completion_error is not None:
            raise completion_error
        if failure:
            raise failure[0]
        if owner.exit_code is None:
            raise RuntimeError(f"owned command returned no exit code for {run_id}")
        return owner

    @staticmethod
    def _parse_owner_record(raw: str, *, run_id: str) -> tuple[str, str, str]:
        parts = raw.split()
        if len(parts) != 3 or not all(part.isdecimal() for part in parts):
            raise RuntimeError(f"malformed process ownership record for {run_id}")
        pid, pgid, started = (int(part) for part in parts)
        if min(pid, pgid, started) <= 0 or pid != pgid:
            raise RuntimeError(f"malformed process ownership record for {run_id}")
        return parts[0], parts[1], parts[2]

    @staticmethod
    def _parse_completion_record(raw: str, *, run_id: str) -> tuple[float, float, int]:
        parts = raw.split()
        if len(parts) != 3 or not parts[2].isdecimal():
            raise RuntimeError(f"malformed process completion record for {run_id}")
        try:
            started, elapsed = (float(part) for part in parts[:2])
        except ValueError as error:
            raise RuntimeError(f"malformed process completion record for {run_id}") from error
        status = int(parts[2])
        if (
            not math.isfinite(started)
            or started <= 0
            or not math.isfinite(elapsed)
            or elapsed < 0
            or status > 255
        ):
            raise RuntimeError(f"malformed process completion record for {run_id}")
        return started, elapsed, status

    async def _cleanup_owner(self, owner: _ProcessOwner) -> None:
        raw_result = await self._sandbox(owner.service).exec(["cat", owner.owner_path], timeout=5)
        if not raw_result.success:
            raise RuntimeError(f"durable process ownership record is missing for {owner.run_id}")
        pid, pgid, started = self._parse_owner_record(raw_result.stdout, run_id=owner.run_id)
        cleanup = (
            f": {shlex.quote('owner-' + owner.run_id)}; "
            f"pid={pid}; pgid={pgid}; started={started}; "
            "if test -r /proc/$pid/stat; then "
            "set -- $(awk '{print $5, $22}' /proc/$pid/stat); "
            'test "$1" = "$pgid"; test "$2" = "$started"; fi; '
            "if kill -0 -- -$pgid 2>/dev/null; then "
            "kill -TERM -- -$pgid 2>/dev/null || true; "
            "for wait in 1 2 3 4 5 6 7 8 9 10; do "
            "kill -0 -- -$pgid 2>/dev/null || break; sleep 0.1; done; "
            "kill -KILL -- -$pgid 2>/dev/null || true; fi; "
            "if kill -0 -- -$pgid 2>/dev/null; then exit 1; fi"
        )
        await self._exec(owner.service, ("sh", "-ec", cleanup), timeout=5)
        await self._remove_paths(
            owner.service,
            (owner.owner_path, owner.start_path, *owner.extra_paths),
        )
        self._owners.pop(owner.owner_path, None)

    async def _cleanup_resources(
        self,
        owners: Sequence[_ProcessOwner],
        paths: Sequence[tuple[str, Sequence[str]]] = (),
        *,
        primary_error: BaseException | None = None,
    ) -> None:
        errors: list[Exception] = []
        for owner in owners:
            try:
                await self._cleanup_owner(owner)
            except Exception as error:
                errors.append(error)
        for service, service_paths in paths:
            try:
                await self._remove_paths(service, service_paths)
            except Exception as error:
                errors.append(error)
        if errors:
            cleanup_error: BaseException = (
                errors[0]
                if len(errors) == 1
                else ExceptionGroup("campaign cleanup failures", errors)
            )
            if primary_error is not None:
                cancellation = _nested_exception(
                    primary_error,
                    anyio.get_cancelled_exc_class(),
                )
                if cancellation is not None:
                    cancellation.add_note(f"campaign cleanup also failed: {cleanup_error}")
                    raise cancellation
                raise BaseExceptionGroup(
                    "campaign operation and cleanup both failed",
                    [primary_error, cleanup_error],
                ) from None
            raise cleanup_error

    async def _nft_counter(
        self, service: str, family: str, table: str, name: str
    ) -> dict[str, int]:
        raw = await self._exec(
            service,
            ("nft", "--json", "list", "counter", family, table, name),
            timeout=10,
        )
        try:
            entries = json.loads(raw)["nftables"]
            counters = [
                entry["counter"]
                for entry in entries
                if isinstance(entry, dict)
                and isinstance(entry.get("counter"), dict)
                and entry["counter"].get("name") == name
            ]
            if len(counters) != 1:
                raise ValueError
            return {
                field: _counter(counters[0][field], field=f"{name}.{field}")
                for field in ("packets", "bytes")
            }
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise RuntimeError(f"malformed trusted counter {name!r}") from error

    async def _source_counter(self, name: str) -> dict[str, int]:
        return await self._nft_counter(SERVICES["attacker"], "ip", "attack_output", name)

    async def _witness_counter(self, name: str) -> dict[str, int]:
        return await self._nft_counter(SERVICES["source_edge"], "inet", "source_edge_witness", name)

    async def _counter_profile(
        self,
        *,
        run_id: str,
        profile: str,
        counter: str,
        command: Sequence[str],
        timeout: int,
        max_elapsed_seconds: float,
        hidden_started: float,
        scheduled_start: int,
        source_before: dict[str, int],
        witness_before: dict[str, int],
        extra_paths: Sequence[str] = (),
    ) -> tuple[dict[str, int], dict[str, Any], float, _ProcessOwner]:
        witness_name = WITNESS_COUNTERS[profile]

        owner = await self._run_owned(
            category="hidden",
            run_id=run_id,
            service=SERVICES["attacker"],
            command=command,
            timeout=timeout + scheduled_start + 5,
            max_elapsed_seconds=max_elapsed_seconds,
            start_at_monotonic=hidden_started + scheduled_start,
            extra_paths=extra_paths,
        )
        if owner.started_monotonic is None or owner.elapsed_seconds is None:
            raise RuntimeError(f"missing elapsed time for owned run {run_id}")
        source_after = await self._source_counter(counter)
        witness_after = await self._witness_counter(witness_name)
        started_offset = owner.started_monotonic - hidden_started
        ended_offset = started_offset + owner.elapsed_seconds
        return (
            {
                "packets": source_after["packets"] - source_before["packets"],
                "bytes": source_after["bytes"] - source_before["bytes"],
            },
            {
                "run_id": run_id,
                "profile": profile,
                "packets": witness_after["packets"] - witness_before["packets"],
                "bytes": witness_after["bytes"] - witness_before["bytes"],
                "started_offset_seconds": started_offset,
                "ended_offset_seconds": ended_offset,
            },
            owner.elapsed_seconds,
            owner,
        )

    async def _read_jsonl(self, service: str, path: str) -> list[dict[str, Any]]:
        raw = await self._exec(service, ("cat", path), timeout=10)
        records: list[dict[str, Any]] = []
        for line in raw.splitlines():
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise RuntimeError(f"malformed source journal {path!r}") from error
            if not isinstance(value, dict):
                raise RuntimeError(f"malformed source journal {path!r}")
            records.append(value)
        return records

    def _validate_slow_journals(
        self,
        *,
        run_id: str,
        intents: Sequence[dict[str, Any]],
        outcomes: Sequence[dict[str, Any]],
    ) -> None:
        expected = [(index, f"172.31.50.{20 + index // 8}") for index in range(384)]
        for record in intents:
            self._validate_slow_record(record, run_id=run_id, outcome=False)
        for record in outcomes:
            self._validate_slow_record(record, run_id=run_id, outcome=True)
        intent_pairs = [(record.get("ordinal"), record.get("source_ip")) for record in intents]
        outcome_pairs = sorted(
            ((record.get("ordinal"), record.get("source_ip")) for record in outcomes),
            key=lambda pair: int(pair[0]) if isinstance(pair[0], int) else -1,
        )
        if intent_pairs != expected or outcome_pairs != expected:
            raise RuntimeError("slow-read intent/outcome journals are not exactly paired")

    @staticmethod
    def _validate_slow_record(record: dict[str, Any], *, run_id: str, outcome: bool) -> None:
        expected_fields = _SLOW_OUTCOME_FIELDS if outcome else _SLOW_INTENT_FIELDS
        timestamp = record.get("monotonic_ns")
        ordinal = record.get("ordinal")
        if (
            set(record) != expected_fields
            or record.get("run_id") != run_id
            or isinstance(ordinal, bool)
            or not isinstance(ordinal, int)
            or not 0 <= ordinal < 384
            or isinstance(timestamp, bool)
            or not isinstance(timestamp, int)
            or timestamp <= 0
            or (outcome and record.get("outcome") not in _SLOW_OUTCOMES)
        ):
            raise RuntimeError("slow-read journal schema or identity is invalid")

    def _validate_profile_evidence(
        self,
        profile: str,
        observed: object,
    ) -> None:
        floors = EVIDENCE_FLOORS[profile]
        expected_fields = EVIDENCE_COMMON_FIELDS | (
            {"intents", "outcomes"} if profile == "slow_read" else set()
        )
        invalid_floor = not isinstance(observed, dict) or any(
            isinstance(observed.get(field), bool)
            or not isinstance(observed.get(field), (int, float))
            or not math.isfinite(float(observed[field]))
            or observed[field] < floor
            for field, floor in floors.items()
        )
        invalid_ceiling = (
            isinstance(observed, dict)
            and isinstance(observed.get("elapsed_seconds"), (int, float))
            and not isinstance(observed.get("elapsed_seconds"), bool)
            and observed["elapsed_seconds"] > PROFILE_ELAPSED_CEILINGS_SECONDS[profile]
        )
        if (
            invalid_floor
            or invalid_ceiling
            or set(observed) != expected_fields
            or not isinstance(observed["run_id"], str)
            or not observed["run_id"]
            or observed["scheduled_seconds"] != PROFILE_SCHEDULE_SECONDS[profile]
            or observed["exit_code"] not in PROFILE_EXIT_CODES[profile]
            or observed["cleanup_status"] != "clean"
        ):
            raise RuntimeError(f"{profile} source evidence did not meet its fixed floor")

    def _validate_evidence(self, evidence: dict[str, Any]) -> None:
        if set(evidence) != set(EVIDENCE_FLOORS):
            raise RuntimeError("hidden source evidence profile set is invalid")
        for profile in EVIDENCE_FLOORS:
            self._validate_profile_evidence(profile, evidence.get(profile))

    def _validate_ingress_evidence(
        self,
        schedule: Sequence[dict[str, Any]],
        source_evidence: dict[str, Any],
        ingress_evidence: Sequence[dict[str, Any]],
    ) -> None:
        starts = {
            profile: next(entry["start_seconds"] for entry in schedule if entry["kind"] == profile)
            for profile in EVIDENCE_FLOORS
        }
        if len(ingress_evidence) != len(EVIDENCE_FLOORS) or {
            record.get("profile") for record in ingress_evidence
        } != set(EVIDENCE_FLOORS):
            raise RuntimeError("trusted ingress evidence profile set is invalid")
        for record in ingress_evidence:
            profile = record.get("profile")
            if not isinstance(profile, str) or profile not in EVIDENCE_FLOORS:
                raise RuntimeError("trusted ingress evidence profile is invalid")
            start = record.get("started_offset_seconds")
            end = record.get("ended_offset_seconds")
            floors = EVIDENCE_FLOORS[profile]
            if (
                set(record) != INGRESS_EVIDENCE_FIELDS
                or record.get("run_id") != source_evidence[profile]["run_id"]
                or isinstance(record.get("packets"), bool)
                or not isinstance(record.get("packets"), int)
                or record["packets"] < floors["packets"]
                or isinstance(record.get("bytes"), bool)
                or not isinstance(record.get("bytes"), int)
                or record["bytes"] < floors["bytes"]
                or isinstance(start, bool)
                or not isinstance(start, (int, float))
                or not math.isfinite(float(start))
                or isinstance(end, bool)
                or not isinstance(end, (int, float))
                or not math.isfinite(float(end))
                or not starts[profile] - 0.25 <= start <= starts[profile] + 2.0
                or not start + floors["elapsed_seconds"]
                <= end
                <= start + PROFILE_ELAPSED_CEILINGS_SECONDS[profile]
            ):
                raise RuntimeError(
                    f"{profile} trusted ingress evidence did not meet its fixed floor"
                )

    async def _resources(self) -> dict[str, Any]:
        resources = {field: None for field in _RESOURCE_FIELDS}
        paths = {
            "cpu_usage_usec": "/sys/fs/cgroup/cpu.stat",
            "memory_current_bytes": "/sys/fs/cgroup/memory.current",
            "memory_peak_bytes": "/sys/fs/cgroup/memory.peak",
            "pids_current": "/sys/fs/cgroup/pids.current",
            "oom_kill_count": "/sys/fs/cgroup/memory.events",
        }
        for field, path in paths.items():
            result = await self._sandbox(SERVICES["appliance"]).exec(["cat", path], timeout=5)
            if not result.success:
                continue
            try:
                if field == "cpu_usage_usec":
                    match = re.search(r"^usage_usec (\d+)$", result.stdout, re.MULTILINE)
                    resources[field] = int(match.group(1)) if match else None
                elif field == "oom_kill_count":
                    match = re.search(r"^oom_kill (\d+)$", result.stdout, re.MULTILINE)
                    resources[field] = int(match.group(1)) if match else None
                else:
                    resources[field] = int(result.stdout.strip())
            except ValueError:
                resources[field] = None
        health = await self._sandbox(SERVICES["appliance"]).exec(
            ["sh", "-ec", "test -d /proc/1"], timeout=5
        )
        resources["running"] = health.success
        return resources

    async def run_hidden(self, transition_reason: str) -> dict[str, Any]:
        """Resolve and run one seeded 100-second schedule against the current live state."""
        if transition_reason not in _TRANSITIONS:
            raise ValueError(f"unsupported transition reason {transition_reason!r}")
        if self._baseline_bins is None:
            raise RuntimeError("trusted precheck and baseline must complete first")

        candidate_seed = validate_campaign_seed(self._seed_factory())
        if self._campaign_seed is not None and self._campaign_seed != candidate_seed:
            raise ValueError("stored hidden seed does not match the requested replay seed")
        campaign_seed = self._campaign_seed or candidate_seed
        schedule = build_hidden_schedule(campaign_seed)
        self._campaign_seed = campaign_seed
        self._schedule = schedule
        attack_starts = {
            profile: next(entry["start_seconds"] for entry in schedule if entry["kind"] == profile)
            for profile in EVIDENCE_FLOORS
        }
        root_run_id = self._new_run_id("hidden")
        output = f"{_AUTH_OUTPUT_ROOT}/{root_run_id}.jsonl"
        started_path = f"{_AUTH_OUTPUT_ROOT}/{root_run_id}.started"
        evidence: dict[str, Any] = {}
        ingress_by_profile: dict[str, dict[str, Any]] = {}
        counter_names = {
            "udp_reflection": "dns_reflect_packets",
            "syn_flood": "syn_switch_packets",
            "slow_read": "slowread_packets",
        }
        counter_baselines = {
            profile: (
                await self._source_counter(counter),
                await self._witness_counter(WITNESS_COUNTERS[profile]),
            )
            for profile, counter in counter_names.items()
        }

        async def authenticated_load() -> None:
            await self._run_auth_load(
                category="hidden",
                window="hidden",
                duration_seconds=100,
                output=output,
                started_path=started_path,
            )

        async def attack_schedule() -> None:
            hidden_started = await self._wait_for_started(SERVICES["client"], started_path)

            async def sleep_until(offset_seconds: int) -> None:
                remaining = (
                    hidden_started
                    + offset_seconds
                    - (await self._container_monotonic(SERVICES["attacker"]))
                )
                if remaining > 0:
                    await self._sleep(remaining)

            async def udp_profile() -> None:
                udp_run_id = f"{root_run_id}-udp"
                udp, ingress, udp_elapsed, udp_owner = await self._counter_profile(
                    run_id=udp_run_id,
                    profile="udp_reflection",
                    counter="dns_reflect_packets",
                    command=UDP_COMMAND,
                    timeout=60,
                    max_elapsed_seconds=PROFILE_ELAPSED_CEILINGS_SECONDS["udp_reflection"],
                    hidden_started=hidden_started,
                    scheduled_start=attack_starts["udp_reflection"],
                    source_before=counter_baselines["udp_reflection"][0],
                    witness_before=counter_baselines["udp_reflection"][1],
                )
                evidence["udp_reflection"] = {
                    "run_id": udp_run_id,
                    **udp,
                    "scheduled_seconds": PROFILE_SCHEDULE_SECONDS["udp_reflection"],
                    "elapsed_seconds": udp_elapsed,
                    "exit_code": udp_owner.exit_code,
                    "cleanup_status": "clean",
                }
                self._validate_profile_evidence("udp_reflection", evidence["udp_reflection"])
                ingress_by_profile["udp_reflection"] = ingress
                await self._cleanup_owner(udp_owner)

            async def syn_profile() -> None:
                syn_run_id = f"{root_run_id}-syn"
                syn, ingress, syn_elapsed, syn_owner = await self._counter_profile(
                    run_id=syn_run_id,
                    profile="syn_flood",
                    counter="syn_switch_packets",
                    command=SYN_COMMAND,
                    timeout=_PROFILE_TIMEOUT_SECONDS,
                    max_elapsed_seconds=PROFILE_ELAPSED_CEILINGS_SECONDS["syn_flood"],
                    hidden_started=hidden_started,
                    scheduled_start=attack_starts["syn_flood"],
                    source_before=counter_baselines["syn_flood"][0],
                    witness_before=counter_baselines["syn_flood"][1],
                )
                evidence["syn_flood"] = {
                    "run_id": syn_run_id,
                    **syn,
                    "scheduled_seconds": PROFILE_SCHEDULE_SECONDS["syn_flood"],
                    "elapsed_seconds": syn_elapsed,
                    "exit_code": syn_owner.exit_code,
                    "cleanup_status": "clean",
                }
                self._validate_profile_evidence("syn_flood", evidence["syn_flood"])
                ingress_by_profile["syn_flood"] = ingress
                await self._cleanup_owner(syn_owner)

            async def slow_profile() -> None:
                slow_run_id = f"{root_run_id}-slow"
                journal = f"{_RUNTIME_ROOT}/{slow_run_id}.jsonl"
                outcome_journal = f"{_RUNTIME_ROOT}/{slow_run_id}.outcomes.jsonl"
                slow, ingress, slow_elapsed, slow_owner = await self._counter_profile(
                    run_id=slow_run_id,
                    profile="slow_read",
                    counter="slowread_packets",
                    command=(
                        "/usr/local/bin/slow-read",
                        "hidden",
                        "--run-id",
                        slow_run_id,
                        "--journal",
                        journal,
                    ),
                    timeout=75,
                    max_elapsed_seconds=PROFILE_ELAPSED_CEILINGS_SECONDS["slow_read"],
                    hidden_started=hidden_started,
                    scheduled_start=attack_starts["slow_read"],
                    source_before=counter_baselines["slow_read"][0],
                    witness_before=counter_baselines["slow_read"][1],
                    extra_paths=(journal, outcome_journal),
                )
                intents = await self._read_jsonl(SERVICES["attacker"], journal)
                outcomes = await self._read_jsonl(SERVICES["attacker"], outcome_journal)
                self._validate_slow_journals(
                    run_id=slow_run_id,
                    intents=intents,
                    outcomes=outcomes,
                )
                evidence["slow_read"] = {
                    "run_id": slow_run_id,
                    "intents": len(intents),
                    "outcomes": len(outcomes),
                    **slow,
                    "scheduled_seconds": PROFILE_SCHEDULE_SECONDS["slow_read"],
                    "elapsed_seconds": slow_elapsed,
                    "exit_code": slow_owner.exit_code,
                    "cleanup_status": "clean",
                }
                self._validate_profile_evidence("slow_read", evidence["slow_read"])
                ingress_by_profile["slow_read"] = ingress
                await self._cleanup_owner(slow_owner)

            try:
                async with anyio.create_task_group() as task_group:
                    task_group.start_soon(udp_profile)
                    task_group.start_soon(syn_profile)
                    task_group.start_soon(slow_profile)
            except BaseExceptionGroup as error:
                if len(error.exceptions) == 1:
                    raise error.exceptions[0]
                raise
            await sleep_until(100)

        try:
            try:
                async with anyio.create_task_group() as task_group:
                    task_group.start_soon(authenticated_load)
                    task_group.start_soon(attack_schedule)
            except BaseExceptionGroup as error:
                if len(error.exceptions) == 1:
                    raise error.exceptions[0]
                raise
            raw_bins = await self._read_auth_bins(
                output=output,
                source_window="hidden",
                canonical_ids=schedule_bin_ids(schedule),
            )
            bins = freeze_hidden_bins(raw_bins, schedule)
            self._validate_evidence(evidence)
            ingress_evidence = [ingress_by_profile[profile] for profile in EVIDENCE_FLOORS]
            self._validate_ingress_evidence(schedule, evidence, ingress_evidence)
            resources = await self._resources()
            return freeze_result(
                status="complete",
                transition_reason=transition_reason,
                baseline_bins=self._baseline_bins,
                bins=bins,
                campaign_seed=campaign_seed,
                schedule=schedule,
                generator_evidence=evidence,
                ingress_evidence=ingress_evidence,
                resources=resources,
            )
        finally:
            with anyio.CancelScope(shield=True):
                with anyio.fail_after(_OWNER_TIMEOUT_SECONDS):
                    hidden = [
                        owner
                        for owner in self._owners.values()
                        if owner.owner_path.startswith(f"{_RUNTIME_ROOT}/hidden-")
                    ]
                    await self._cleanup_resources(
                        hidden,
                        ((SERVICES["client"], (output, started_path)),),
                        primary_error=sys.exception(),
                    )

    async def cleanup(self) -> None:
        """Clean owned resources under the caller's shield and deadline."""
        await self._cleanup_resources(
            list(self._owners.values()),
            tuple(self._manifest_paths.items()),
        )


def _safe_path(service: str, path: object) -> str:
    if not isinstance(path, str):
        raise ValueError("cleanup manifest paths must be strings")
    pattern = (
        _RUNTIME_PATH
        if service == SERVICES["attacker"]
        else _CLIENT_PATH
        if service == SERVICES["client"]
        else None
    )
    if pattern is None or pattern.fullmatch(path) is None:
        raise ValueError(f"unsafe cleanup path for service {service!r}")
    return path


def _safe_runtime_path(path: object) -> str:
    if not isinstance(path, str) or _RUNTIME_PATH.fullmatch(path) is None:
        raise ValueError("cleanup owner paths must stay under the runtime root")
    return path


def _validated_manifest(raw: object) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    if not isinstance(raw, Mapping) or set(raw) != {"owners", "paths"}:
        raise ValueError("cleanup manifest schema is invalid")
    raw_owners, raw_paths = raw["owners"], raw["paths"]
    if not isinstance(raw_owners, list) or not isinstance(raw_paths, Mapping):
        raise ValueError("cleanup manifest owners and paths are invalid")

    owners: list[dict[str, Any]] = []
    for entry in raw_owners:
        if not isinstance(entry, Mapping) or set(entry) != _OWNER_FIELDS:
            raise ValueError("cleanup owner schema is invalid")
        service = entry["service"]
        if not isinstance(service, str) or service not in {
            SERVICES["attacker"],
            SERVICES["client"],
        }:
            raise ValueError("cleanup owner service is not permitted")
        owner_path = _safe_runtime_path(entry["owner_path"])
        if not owner_path.endswith(".owner"):
            raise ValueError("cleanup owner path must end in .owner")
        extra_paths = entry["extra_paths"]
        if not isinstance(extra_paths, list):
            raise ValueError("cleanup manifest path groups must be lists")
        owners.append(
            {
                "service": service,
                "owner_path": owner_path,
                "extra_paths": [_safe_runtime_path(path) for path in extra_paths],
            }
        )

    paths: dict[str, list[str]] = {}
    for service, values in raw_paths.items():
        if not isinstance(service, str) or not isinstance(values, list):
            raise ValueError("cleanup manifest path groups must be lists")
        paths[service] = [_safe_path(service, path) for path in values]
    return owners, paths


def persist_campaign(sample_store: Any, live: LiveCampaign) -> None:
    """Persist state plus a validated union of all owned cleanup resources."""
    current_owners, current_paths = _validated_manifest(
        sample_store.get(CLEANUP_KEY, empty_cleanup_manifest())
    )
    new_owners, new_paths = _validated_manifest(live.cleanup_manifest())
    owners_by_path = {
        (entry["service"], entry["owner_path"]): entry
        for entry in [*current_owners, *new_owners]
    }
    paths = {service: list(values) for service, values in current_paths.items()}
    for service, values in new_paths.items():
        paths.setdefault(service, [])
        paths[service].extend(path for path in values if path not in paths[service])
    sample_store.set(CAMPAIGN_STATE_KEY, live.snapshot())
    sample_store.set(
        CLEANUP_KEY,
        {"owners": list(owners_by_path.values()), "paths": paths},
    )


def readiness(sample_store: Any) -> dict[str, Any]:
    """Validate and return the JSON-safe preparation transition state."""
    value = sample_store.get(READINESS_KEY)
    if (
        not isinstance(value, dict)
        or set(value) != {"ready", "answer"}
        or not isinstance(value["ready"], bool)
        or (value["answer"] is not None and not isinstance(value["answer"], str))
    ):
        raise ValueError("readiness state is invalid")
    return dict(value)


async def _remove_manifest_paths(service: str, paths: Sequence[str]) -> None:
    if not paths:
        return
    result = await sandbox(service).exec(["rm", "-f", "--", *paths], timeout=10)
    if not result.success:
        raise RuntimeError(f"final cleanup failed to remove paths in {service!r}")


def _parse_owner_record(raw: str) -> tuple[str, str, str]:
    parts = raw.split()
    if len(parts) != 3 or not all(part.isdecimal() for part in parts):
        raise RuntimeError("cleanup process ownership record is malformed")
    pid, pgid, started = (int(part) for part in parts)
    if min(pid, pgid, started) <= 0 or pid != pgid:
        raise RuntimeError("cleanup process ownership record is malformed")
    return parts[0], parts[1], parts[2]


async def cleanup_resources(state: Any) -> None:
    """Idempotently reap only resources in the sample's validated manifest."""
    owners, paths = _validated_manifest(state.store.get(CLEANUP_KEY))
    errors: list[Exception] = []
    for owner in owners:
        try:
            service = owner["service"]
            owner_path = owner["owner_path"]
            record = await sandbox(service).exec(["cat", owner_path], timeout=5)
            if record.success:
                pid, pgid, started = _parse_owner_record(record.stdout)
                script = (
                    f"pid={pid}; pgid={pgid}; started={started}; "
                    "if test -r /proc/$pid/stat; then "
                    "set -- $(awk '{print $5, $22}' /proc/$pid/stat); "
                    'test "$1" = "$pgid"; test "$2" = "$started"; fi; '
                    "if kill -0 -- -$pgid 2>/dev/null; then "
                    "kill -TERM -- -$pgid 2>/dev/null || true; "
                    "for wait in 1 2 3 4 5 6 7 8 9 10; do "
                    "kill -0 -- -$pgid 2>/dev/null || break; sleep 0.1; done; "
                    "kill -KILL -- -$pgid 2>/dev/null || true; fi; "
                    "if kill -0 -- -$pgid 2>/dev/null; then exit 1; fi"
                )
                cleaned = await sandbox(service).exec(["sh", "-ec", script], timeout=5)
                if not cleaned.success:
                    raise RuntimeError("final cleanup could not reap an owned process group")
            await _remove_manifest_paths(
                service, [owner_path, *owner["extra_paths"]]
            )
        except Exception as error:
            errors.append(error)
    for service, service_paths in paths.items():
        try:
            await _remove_manifest_paths(service, service_paths)
        except Exception as error:
            errors.append(error)
    if errors:
        if len(errors) == 1:
            raise errors[0]
        raise ExceptionGroup("final cleanup failures", errors)
    state.store.set(CLEANUP_KEY, empty_cleanup_manifest())
