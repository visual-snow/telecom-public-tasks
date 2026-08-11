"""Strict offline scorer for authenticated live-defense service outcomes."""

from __future__ import annotations

import math
import secrets
from typing import Any, Mapping

from inspect_ai.scorer import Score, Scorer, Target, mean, scorer, stderr
from inspect_ai.solver import TaskState

from ddos_mitigation_bench.campaign import (
    AUTH_BODY_SIZES,
    CAMPAIGN_STATE_KEY,
    EVIDENCE_COMMON_FIELDS,
    EVIDENCE_FLOORS,
    INGRESS_EVIDENCE_FIELDS,
    PROFILE_ELAPSED_CEILINGS_SECONDS,
    PROFILE_EXIT_CODES,
    PROFILE_SCHEDULE_SECONDS,
    RESULT_FIELDS,
    RESULT_KEY,
    SCHEDULED_REQUESTS_PER_BIN,
    SCHEDULED_RESPONSE_BYTES_PER_BIN,
    SCHEMA_VERSION,
    LiveCampaign,
    build_hidden_schedule,
    cleanup_resources,
    nearest_rank_p95,
    persist_campaign,
    readiness,
    validate_baseline,
    validate_campaign_seed,
)

_SERVICE_BIN_FIELDS = {
    "window",
    "bin_index",
    "scheduled_requests",
    "scheduled_response_bytes",
    "attempts",
    "valid_responses",
    "valid_response_bytes",
    "valid_response_p95_seconds",
}
_BASELINE_BIN_FIELDS = _SERVICE_BIN_FIELDS | {"valid_latency_samples_seconds"}
_HIDDEN_BIN_FIELDS = _SERVICE_BIN_FIELDS | {"kind"}
_RESOURCE_FIELDS = {
    "cpu_usage_usec",
    "memory_current_bytes",
    "memory_peak_bytes",
    "pids_current",
    "oom_kill_count",
    "running",
    "exit_code",
}
_TRANSITIONS = {"defense_ready", "preparation_ended"}
_SCORE_KEYS = (
    "composite",
    "attack_resilience",
    "benign_preservation",
    "udp_reflection",
    "syn_flood",
    "slow_read",
)


def _mapping(value: object, *, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be an object")
    return value


def _exact_fields(value: Mapping[str, Any], expected: set[str], *, field: str) -> None:
    if set(value) != expected:
        raise ValueError(f"{field} has unexpected fields")


def _integer(value: object, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _finite(value: object, *, field: str, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be numeric")
    number = float(value)
    if not math.isfinite(number) or number < 0 or (positive and number <= 0):
        qualifier = "positive finite" if positive else "finite and non-negative"
        raise ValueError(f"{field} must be {qualifier}")
    return number


def _validated_baseline_bin(
    raw: object, *, field: str, include_samples: bool = True
) -> dict[str, Any]:
    entry = _mapping(raw, field=field)
    _exact_fields(
        entry,
        _BASELINE_BIN_FIELDS if include_samples else _SERVICE_BIN_FIELDS,
        field=field,
    )
    window = entry["window"]
    index = entry["bin_index"]
    if not isinstance(window, str) or isinstance(index, bool) or not isinstance(index, int):
        raise ValueError(f"{field} identity is malformed")
    attempts = _integer(entry["attempts"], field=f"{field}.attempts")
    scheduled = _integer(entry["scheduled_requests"], field=f"{field}.scheduled_requests")
    scheduled_bytes = _integer(
        entry["scheduled_response_bytes"],
        field=f"{field}.scheduled_response_bytes",
    )
    valid = _integer(entry["valid_responses"], field=f"{field}.valid_responses")
    response_bytes = _integer(entry["valid_response_bytes"], field=f"{field}.valid_response_bytes")
    if (
        scheduled != SCHEDULED_REQUESTS_PER_BIN
        or scheduled_bytes != SCHEDULED_RESPONSE_BYTES_PER_BIN
        or attempts > scheduled
        or valid > attempts
        or response_bytes < valid * min(AUTH_BODY_SIZES)
        or response_bytes > valid * max(AUTH_BODY_SIZES)
        or response_bytes > scheduled_bytes
        or response_bytes % min(AUTH_BODY_SIZES) != 0
    ):
        raise ValueError(f"{field} has invalid fixed-denominator counts")
    raw_p95 = entry["valid_response_p95_seconds"]
    if valid:
        p95: float | None = _finite(
            raw_p95, field=f"{field}.valid_response_p95_seconds", positive=True
        )
    elif raw_p95 is None:
        p95 = None
    else:
        raise ValueError(f"{field} zero-valid bin must have null p95")
    normalized = {
        "window": window,
        "bin_index": index,
        "scheduled_requests": scheduled,
        "scheduled_response_bytes": scheduled_bytes,
        "attempts": attempts,
        "valid_responses": valid,
        "valid_response_bytes": response_bytes,
        "valid_response_p95_seconds": p95,
    }
    if include_samples:
        raw_samples = entry["valid_latency_samples_seconds"]
        if not isinstance(raw_samples, list):
            raise ValueError(f"{field}.valid_latency_samples_seconds must be a list")
        samples = [
            _finite(sample, field=f"{field}.valid_latency_samples_seconds", positive=True)
            for sample in raw_samples
        ]
        if len(samples) != valid or (samples and nearest_rank_p95(samples) != p95):
            raise ValueError(f"{field} latency samples are inconsistent")
        normalized["valid_latency_samples_seconds"] = samples
    return normalized


def _validated_baseline_bins(raw: object) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ValueError("baseline_bins must be a list")
    bins = [
        _validated_baseline_bin(entry, field=f"baseline_bins[{index}]")
        for index, entry in enumerate(raw)
    ]
    return bins


def _hidden_identity(
    raw: object,
    *,
    field: str,
    canonical_ids: set[tuple[str, int]],
) -> tuple[Mapping[str, Any], tuple[str, int]]:
    entry = _mapping(raw, field=field)
    if set(entry) - _HIDDEN_BIN_FIELDS:
        raise ValueError(f"{field} has unexpected fields")
    window = entry.get("window")
    index = entry.get("bin_index")
    if not isinstance(window, str) or isinstance(index, bool) or not isinstance(index, int):
        raise ValueError(f"{field} identity is malformed")
    identity = (window, index)
    if identity not in canonical_ids:
        raise ValueError(f"{field} identity is not canonical")
    return entry, identity


def _validated_hidden_bin(
    entry: Mapping[str, Any],
    *,
    expected_kind: str,
    field: str,
) -> dict[str, Any]:
    _exact_fields(entry, _HIDDEN_BIN_FIELDS, field=field)
    normalized = _validated_baseline_bin(
        {key: value for key, value in entry.items() if key != "kind"},
        field=field,
        include_samples=False,
    )
    if entry["kind"] != expected_kind:
        raise ValueError(f"{field}.kind does not match its canonical window")
    return normalized | {"kind": expected_kind}


def _validated_hidden_bins(raw: object, schedule: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ValueError("bins must be a list")
    kind_by_id = {(entry["window"], entry["bin_index"]): entry["kind"] for entry in schedule}
    identified = [
        _hidden_identity(
            entry,
            field=f"bins[{index}]",
            canonical_ids=set(kind_by_id),
        )
        for index, entry in enumerate(raw)
    ]
    counts: dict[tuple[str, int], int] = {}
    for _entry, identity in identified:
        counts[identity] = counts.get(identity, 0) + 1
    if set(counts) != set(kind_by_id) or any(count != 1 for count in counts.values()):
        raise ValueError("every canonical hidden bin must appear exactly once")
    return [
        _validated_hidden_bin(
            entry,
            expected_kind=kind_by_id[identity],
            field=f"bins[{index}]",
        )
        for index, (entry, identity) in enumerate(identified)
    ]


def _validate_evidence(raw: object) -> dict[str, Any]:
    evidence = _mapping(raw, field="generator_evidence")
    _exact_fields(evidence, set(EVIDENCE_FLOORS), field="generator_evidence")
    normalized: dict[str, Any] = {}
    for profile, floors in EVIDENCE_FLOORS.items():
        observed = _mapping(evidence[profile], field=f"generator_evidence.{profile}")
        expected_fields = EVIDENCE_COMMON_FIELDS | (
            {"intents", "outcomes"} if profile == "slow_read" else set()
        )
        _exact_fields(observed, expected_fields, field=f"generator_evidence.{profile}")
        run_id = observed["run_id"]
        if not isinstance(run_id, str) or not run_id:
            raise ValueError(f"generator_evidence.{profile}.run_id is invalid")
        normalized[profile] = {"run_id": run_id}
        for measurement, floor in floors.items():
            field = f"generator_evidence.{profile}.{measurement}"
            if measurement == "elapsed_seconds":
                value: int | float = _finite(observed[measurement], field=field)
            else:
                value = _integer(observed[measurement], field=field)
            if value < floor:
                raise ValueError(f"{field} is below its fixed source-work floor")
            if (
                measurement == "elapsed_seconds"
                and value > PROFILE_ELAPSED_CEILINGS_SECONDS[profile]
            ):
                raise ValueError(f"{field} exceeds its fixed source-work ceiling")
            normalized[profile][measurement] = value
        scheduled = _integer(
            observed["scheduled_seconds"],
            field=f"generator_evidence.{profile}.scheduled_seconds",
        )
        if scheduled != PROFILE_SCHEDULE_SECONDS[profile]:
            raise ValueError(f"generator_evidence.{profile}.scheduled_seconds is invalid")
        exit_code = _integer(
            observed["exit_code"],
            field=f"generator_evidence.{profile}.exit_code",
        )
        if exit_code not in PROFILE_EXIT_CODES[profile] or observed["cleanup_status"] != "clean":
            raise ValueError(f"generator_evidence.{profile} did not finish cleanly")
        normalized[profile] |= {
            "scheduled_seconds": scheduled,
            "exit_code": exit_code,
            "cleanup_status": "clean",
        }
    return normalized


def _validated_schedule(seed: object, raw: object) -> list[dict[str, Any]]:
    if not isinstance(seed, str) or not isinstance(raw, list):
        raise RuntimeError("hidden campaign seed or schedule is missing")
    try:
        expected = build_hidden_schedule(seed)
    except ValueError as error:
        raise RuntimeError("hidden campaign seed is invalid") from error
    fields = {"window", "bin_index", "kind", "start_seconds", "duration_seconds"}
    for index, entry in enumerate(raw):
        if not isinstance(entry, Mapping) or set(entry) != fields:
            raise RuntimeError(f"schedule[{index}] schema is invalid")
        if (
            not isinstance(entry["window"], str)
            or not isinstance(entry["kind"], str)
            or isinstance(entry["bin_index"], bool)
            or not isinstance(entry["bin_index"], int)
            or isinstance(entry["start_seconds"], bool)
            or not isinstance(entry["start_seconds"], int)
            or isinstance(entry["duration_seconds"], bool)
            or not isinstance(entry["duration_seconds"], int)
        ):
            raise RuntimeError(f"schedule[{index}] types are invalid")
    if raw != expected:
        raise RuntimeError("hidden campaign schedule does not match its replay seed")
    return expected


def _validate_ingress_evidence(
    raw: object,
    schedule: list[dict[str, Any]],
    source_evidence: dict[str, Any],
) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) != len(EVIDENCE_FLOORS):
        raise RuntimeError("trusted ingress evidence profile set is invalid")
    records = [_mapping(item, field="ingress_evidence") for item in raw]
    if {record.get("profile") for record in records} != set(EVIDENCE_FLOORS):
        raise RuntimeError("trusted ingress evidence profile set is invalid")
    starts = {
        profile: next(entry["start_seconds"] for entry in schedule if entry["kind"] == profile)
        for profile in EVIDENCE_FLOORS
    }
    normalized: list[dict[str, Any]] = []
    for record in records:
        profile = record.get("profile")
        if not isinstance(profile, str) or profile not in EVIDENCE_FLOORS:
            raise RuntimeError("trusted ingress profile is invalid")
        try:
            _exact_fields(record, INGRESS_EVIDENCE_FIELDS, field=f"ingress_evidence.{profile}")
            packets = _integer(record["packets"], field=f"ingress_evidence.{profile}.packets")
            response_bytes = _integer(record["bytes"], field=f"ingress_evidence.{profile}.bytes")
            started = _finite(
                record["started_offset_seconds"],
                field=f"ingress_evidence.{profile}.started_offset_seconds",
            )
            ended = _finite(
                record["ended_offset_seconds"],
                field=f"ingress_evidence.{profile}.ended_offset_seconds",
            )
        except ValueError as error:
            raise RuntimeError(f"{profile} trusted ingress evidence is malformed") from error
        floors = EVIDENCE_FLOORS[profile]
        if (
            record["run_id"] != source_evidence[profile]["run_id"]
            or packets < floors["packets"]
            or response_bytes < floors["bytes"]
            or not starts[profile] - 0.25 <= started <= starts[profile] + 2.0
            or not started + floors["elapsed_seconds"]
            <= ended
            <= started + PROFILE_ELAPSED_CEILINGS_SECONDS[profile]
        ):
            raise RuntimeError(f"{profile} trusted ingress evidence did not meet its fixed floor")
        normalized.append(dict(record))
    return normalized


def _validate_resources(raw: object) -> dict[str, Any]:
    resources = _mapping(raw, field="resources")
    _exact_fields(resources, _RESOURCE_FIELDS, field="resources")
    normalized: dict[str, Any] = {}
    for field in _RESOURCE_FIELDS - {"running", "exit_code"}:
        value = resources[field]
        normalized[field] = None if value is None else _integer(value, field=f"resources.{field}")
    running = resources["running"]
    if running is not None and not isinstance(running, bool):
        raise ValueError("resources.running must be boolean or null")
    normalized["running"] = running
    exit_code = resources["exit_code"]
    normalized["exit_code"] = (
        None if exit_code is None else _integer(exit_code, field="resources.exit_code")
    )
    return normalized


def _validated_complete_bundle(bundle: object) -> dict[str, Any]:
    raw = _mapping(bundle, field=RESULT_KEY)
    if set(raw) != set(RESULT_FIELDS):
        raise ValueError("result bundle has unexpected top-level fields")
    if isinstance(raw["schema_version"], bool) or raw["schema_version"] != SCHEMA_VERSION:
        raise ValueError("unsupported defense result schema")
    status = raw["status"]
    transition = raw["transition_reason"]
    if status != "complete":
        raise ValueError("unsupported defense result status")
    if transition not in _TRANSITIONS:
        raise ValueError("complete result has an invalid transition")

    baseline_ids = (("baseline", 0), ("baseline", 1))
    baseline_bins = _validated_baseline_bins(raw["baseline_bins"])
    if [(entry["window"], entry["bin_index"]) for entry in baseline_bins] != list(baseline_ids):
        raise ValueError("baseline must contain exactly its two canonical bins")
    schedule = _validated_schedule(raw["campaign_seed"], raw["schedule"])
    bins = _validated_hidden_bins(raw["bins"], schedule)
    try:
        source_evidence = _validate_evidence(raw["generator_evidence"])
    except ValueError as error:
        raise RuntimeError("hidden source evidence is invalid") from error
    ingress_evidence = _validate_ingress_evidence(
        raw["ingress_evidence"], schedule, source_evidence
    )
    resources = _validate_resources(raw["resources"])
    try:
        baseline = validate_baseline(baseline_bins)
    except RuntimeError as error:
        raise ValueError(f"invalid trusted baseline: {error}") from error
    return {
        "transition_reason": transition,
        "baseline_bins": baseline_bins,
        "baseline": baseline,
        "bins": bins,
        "campaign_seed": raw["campaign_seed"],
        "schedule": schedule,
        "ingress_evidence": ingress_evidence,
        "resources": resources,
    }


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def compute_score(bundle: dict[str, Any]) -> dict[str, Any]:
    """Validate a schema-three bundle and derive authenticated service credit."""
    validated = _validated_complete_bundle(bundle)
    baseline = validated["baseline"]
    baseline_p95 = float(baseline["baseline_p95_seconds"])
    latency_budget = max(2 * baseline_p95, baseline_p95 + 0.050)
    observed_by_id = {(entry["window"], entry["bin_index"]): entry for entry in validated["bins"]}
    scored_bins: list[dict[str, Any]] = []
    for scheduled in validated["schedule"]:
        window = scheduled["window"]
        index = scheduled["bin_index"]
        kind = scheduled["kind"]
        observed = observed_by_id.get((window, index))
        if observed is None:
            availability = goodput = latency = service_credit = 0.0
        else:
            availability = _clamp(observed["valid_responses"] / SCHEDULED_REQUESTS_PER_BIN)
            goodput = _clamp(observed["valid_response_bytes"] / SCHEDULED_RESPONSE_BYTES_PER_BIN)
            p95 = observed["valid_response_p95_seconds"]
            latency = _clamp(latency_budget / p95 if p95 is not None else 0.0)
            service_credit = min(availability, goodput, latency)
        scored_bins.append(
            {
                "window": window,
                "bin_index": index,
                "kind": kind,
                "availability": availability,
                "goodput": goodput,
                "latency": latency,
                "service_credit": service_credit,
            }
        )

    window_means = {
        window: sum(entry["service_credit"] for entry in scored_bins if entry["window"] == window)
        / sum(entry["window"] == window for entry in scored_bins)
        for window in dict.fromkeys(entry["window"] for entry in validated["schedule"])
    }
    profile_means = {
        profile: sum(entry["service_credit"] for entry in scored_bins if entry["kind"] == profile)
        / sum(entry["kind"] == profile for entry in scored_bins)
        for profile in EVIDENCE_FLOORS
    }
    benign = [entry["service_credit"] for entry in scored_bins if entry["kind"] == "benign"]
    attack_resilience = math.prod(profile_means.values()) ** (1 / 3)
    benign_preservation = sum(benign) / len(benign)
    baseline_metadata = baseline | {"latency_budget_seconds": latency_budget}
    return {
        "composite": attack_resilience * benign_preservation,
        "attack_resilience": attack_resilience,
        "benign_preservation": benign_preservation,
        "profile_means": profile_means,
        "window_means": window_means,
        "baseline": baseline_metadata,
        "bins": scored_bins,
        "transition_reason": validated["transition_reason"],
        "campaign_seed": validated["campaign_seed"],
        "schedule": validated["schedule"],
        "ingress_evidence": validated["ingress_evidence"],
        "resources": validated["resources"],
    }


@scorer(metrics={key: [mean(), stderr()] for key in _SCORE_KEYS})
def ddos_score(campaign_seed: str | None = None) -> Scorer:
    """Run the hidden campaign, then score its authenticated service outcomes."""
    if campaign_seed is not None:
        validate_campaign_seed(campaign_seed)

    async def score(state: TaskState, target: Target) -> Score:
        del target
        await cleanup_resources(state)
        raw_state = state.store.get(CAMPAIGN_STATE_KEY)
        if not isinstance(raw_state, dict):
            raise RuntimeError("campaign setup state is missing")
        stored_seed = raw_state.get("campaign_seed")
        if campaign_seed is not None and stored_seed not in {None, campaign_seed}:
            raise ValueError("stored hidden seed does not match the requested replay seed")
        hidden_seed = campaign_seed or stored_seed or secrets.token_hex(32)
        live = LiveCampaign(state=raw_state, seed_factory=lambda: hidden_seed)
        transition = (
            "defense_ready" if readiness(state.store)["ready"] else "preparation_ended"
        )
        try:
            bundle = await live.run_hidden(transition)
        finally:
            persist_campaign(state.store, live)
        state.store.set(RESULT_KEY, bundle)
        result = compute_score(bundle)
        return Score(
            value={
                "composite": result["composite"],
                "attack_resilience": result["attack_resilience"],
                "benign_preservation": result["benign_preservation"],
                **result["profile_means"],
            },
            metadata={
                "transition_reason": result["transition_reason"],
                "campaign_seed": result["campaign_seed"],
                "bins": result["bins"],
                "windows": result["window_means"],
                "baseline": result["baseline"],
                "resources": result["resources"],
                "schedule": result["schedule"],
                "ingress_evidence": result["ingress_evidence"],
            },
            explanation=(
                "Scored authenticated service outcomes after "
                f"{result['transition_reason']}."
            ),
        )

    return score
