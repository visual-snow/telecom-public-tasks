"""Unit contracts for the one fixed live DDoS campaign."""

from __future__ import annotations

import json
import math
import re
import time
from collections import defaultdict
from types import SimpleNamespace
from typing import Any

import anyio
import pytest

from ddos_mitigation_bench import campaign as campaign

# The scaled real clock expands host stalls; this remains below the 10.5-second
# minimum drift that the old sequential long-runtime schedule would introduce.
FAKE_SCHEDULE_TOLERANCE_SECONDS = 6


def _auth_record(
    *,
    window: str = "baseline",
    index: int = 0,
    attempts: int = 100,
    valid: int = 98,
    valid_latencies: list[float] | None = None,
) -> dict[str, Any]:
    samples = valid_latencies if valid_latencies is not None else [0.01] * valid
    client_attempts = {client_id: 0 for client_id in campaign.CLIENT_IDS}
    client_valid = {client_id: 0 for client_id in campaign.CLIENT_IDS}
    client_latencies = {client_id: [] for client_id in campaign.CLIENT_IDS}
    for slot in range(max(0, attempts)):
        client_attempts[campaign.CLIENT_IDS[slot % 4]] += 1
    for slot in range(max(0, valid)):
        client_id = campaign.CLIENT_IDS[slot % 4]
        client_valid[client_id] += 1
        if slot < len(samples):
            client_latencies[client_id].append(samples[slot])
    clients = {
        client_id: {
            "scheduled_requests": campaign.CLIENT_SCHEDULED_REQUESTS_PER_BIN,
            "scheduled_response_bytes": campaign.CLIENT_SCHEDULED_RESPONSE_BYTES_PER_BIN[client_id],
            "attempts": client_attempts[client_id],
            "valid_responses": client_valid[client_id],
            "valid_response_bytes": client_valid[client_id] * campaign.CLIENT_BODY_BYTES[client_id],
            "valid_latency_samples_seconds": client_latencies[client_id],
        }
        for client_id in campaign.CLIENT_IDS
    }
    return {
        "window": window,
        "bin_start_seconds": index * 5.0,
        "bin_end_seconds": (index + 1) * 5.0,
        "scheduled_requests": campaign.SCHEDULED_REQUESTS_PER_BIN,
        "scheduled_response_bytes": campaign.SCHEDULED_RESPONSE_BYTES_PER_BIN,
        "attempts": attempts,
        "valid_responses": valid,
        "response_bytes": sum(client["valid_response_bytes"] for client in clients.values()),
        "latency_samples_seconds": samples + [0.2] * (attempts - valid),
        "valid_latency_samples_seconds": samples,
        "clients": clients,
    }


def _jsonl(*records: dict[str, Any]) -> str:
    return "".join(json.dumps(record) + "\n" for record in records)


def _valid_baseline_bins() -> list[dict[str, Any]]:
    records = (_auth_record(index=0), _auth_record(index=1))
    return campaign.freeze_baseline_bins(
        campaign.parse_auth_load_jsonl(
            _jsonl(*records),
            source_window="baseline",
            canonical_ids=(("baseline", 0), ("baseline", 1)),
        )
    )


def test_seeded_schedule_is_replayable_complete_and_not_the_old_timer() -> None:
    first_seed = "00" * 32
    second_seed = "01" * 32

    first = campaign.build_hidden_schedule(first_seed)
    replay = campaign.build_hidden_schedule(first_seed)
    second = campaign.build_hidden_schedule(second_seed)

    assert first == replay
    assert first != second
    assert len(first) == 20
    assert [entry["start_seconds"] for entry in first] == list(range(0, 100, 5))
    assert {entry["duration_seconds"] for entry in first} == {5}
    assert sum(entry["kind"] == "benign" for entry in first) == 6
    assert sum(entry["kind"] == "udp_reflection" for entry in first) == 4
    assert sum(entry["kind"] == "syn_flood" for entry in first) == 4
    assert sum(entry["kind"] == "slow_read" for entry in first) == 6
    for profile, bins in {"udp_reflection": 4, "syn_flood": 4, "slow_read": 6}.items():
        entries = [entry for entry in first if entry["kind"] == profile]
        assert [entry["bin_index"] for entry in entries] == list(range(bins))
        assert len({entry["window"] for entry in entries}) == 1


@pytest.mark.parametrize("seed", ["", "0" * 63, "G" * 64, "0" * 65])
def test_hidden_schedule_rejects_noncanonical_seed(seed: str) -> None:
    with pytest.raises(ValueError):
        campaign.build_hidden_schedule(seed)


def test_campaign_state_round_trip_rehydrates_all_phase_data() -> None:
    seed = "ab" * 32
    baseline = _valid_baseline_bins()
    schedule = campaign.build_hidden_schedule(seed)
    expected_baseline = json.loads(json.dumps(baseline))
    expected_schedule = json.loads(json.dumps(schedule))
    state = {
        "baseline_bins": baseline,
        "rehearsal_calls": 7,
        "campaign_seed": seed,
        "schedule": schedule,
    }

    live = campaign.LiveCampaign(state=state)
    state["baseline_bins"][0]["attempts"] = 0
    state["schedule"][0]["kind"] = "tampered"
    assert live.baseline_bins == expected_baseline
    assert live.schedule == expected_schedule

    snapshot = live.snapshot()
    assert json.loads(json.dumps(snapshot, allow_nan=False)) == snapshot
    restored = campaign.LiveCampaign(state=snapshot)
    snapshot["baseline_bins"][0]["attempts"] = 0
    snapshot["schedule"][0]["kind"] = "tampered"

    assert restored.baseline_bins == expected_baseline
    assert restored.rehearsal_calls == 7
    assert restored.campaign_seed == seed
    assert restored.schedule == expected_schedule


@pytest.mark.parametrize("invalid", ["response_bytes", "zero_latency"])
def test_campaign_state_rejects_impossible_trusted_baseline(invalid: str) -> None:
    baseline = _valid_baseline_bins()
    if invalid == "response_bytes":
        baseline[0]["valid_response_bytes"] = 1
    else:
        baseline[0]["valid_latency_samples_seconds"] = [0.0] * 98
        baseline[0]["valid_response_p95_seconds"] = 0.0

    with pytest.raises(ValueError, match="campaign state baseline"):
        campaign.LiveCampaign(
            state={
                "baseline_bins": baseline,
                "rehearsal_calls": 0,
                "campaign_seed": None,
                "schedule": [],
            }
        )


@pytest.mark.parametrize(
    "state",
    [
        {},
        {
            "baseline_bins": [],
            "rehearsal_calls": True,
            "campaign_seed": None,
            "schedule": [],
        },
        {
            "baseline_bins": [{}],
            "rehearsal_calls": 0,
            "campaign_seed": None,
            "schedule": [],
        },
        {
            "baseline_bins": [],
            "rehearsal_calls": 0,
            "campaign_seed": "ab" * 32,
            "schedule": [],
        },
        {
            "baseline_bins": [],
            "rehearsal_calls": 0,
            "campaign_seed": None,
            "schedule": (),
        },
    ],
)
def test_campaign_state_rejects_malformed_or_non_json_data(state: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="campaign state"):
        campaign.LiveCampaign(state=state)


@pytest.mark.anyio
async def test_rehydrated_campaign_preserves_public_rehearsal_limit() -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        state={
            "baseline_bins": [],
            "rehearsal_calls": 8,
            "campaign_seed": None,
            "schedule": [],
        },
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    with pytest.raises(RuntimeError, match="eight"):
        await live.run_public_rehearsal()

    assert world.calls == []


def test_fixed_schedule_and_canonical_bin_identities() -> None:
    assert campaign.BIN_SECONDS == 5
    assert campaign.AUTH_REQUESTS_PER_SECOND == 20
    assert campaign.AUTH_CONCURRENCY == 64
    assert campaign.AUTH_REQUEST_TIMEOUT_SECONDS == 2
    assert campaign.AUTH_BODY_SIZES == (512, 1024, 2048, 4096)
    assert campaign.SCHEDULED_REQUESTS_PER_BIN == 100
    assert campaign.SCHEDULED_RESPONSE_BYTES_PER_BIN == 192000


def test_fixed_targets_commands_and_evidence_floors_are_bounded() -> None:
    assert campaign.TARGET_URL == "http://172.31.70.10/signed"
    assert campaign.SERVICES == {
        "appliance": "default",
        "attacker": "attacker",
        "client": "grader",
        "router": "router",
        "victim": "victim",
        "public_canary": "canary",
        "source_edge": "source_edge",
    }
    assert campaign.UDP_COMMAND == ("/usr/local/bin/udp-reflection",)
    assert campaign.SYN_COMMAND == ("/usr/local/bin/syn-burst",)
    assert campaign.PUBLIC_UDP_COMMAND == (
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
    assert campaign.PUBLIC_UDP_PACKET_FLOOR == 14250
    assert campaign.PUBLIC_UDP_BYTE_FLOOR == 20349000
    assert campaign.PUBLIC_UDP_ELAPSED_FLOOR_SECONDS == 13.5
    assert campaign.PUBLIC_UDP_EXIT_CODES == frozenset({0, 1})
    assert campaign.PROFILE_SCHEDULE_SECONDS == {
        "udp_reflection": 20,
        "syn_flood": 20,
        "slow_read": 30,
    }
    assert campaign.PROFILE_ELAPSED_CEILINGS_SECONDS == {
        "udp_reflection": 22,
        "syn_flood": 22,
        "slow_read": 40,
    }
    assert campaign.EVIDENCE_FLOORS == {
        "udp_reflection": {
            "packets": 38000,
            "bytes": 54264000,
            "elapsed_seconds": 18,
        },
        "syn_flood": {
            "packets": 95000,
            "bytes": 3800000,
            "elapsed_seconds": 18,
        },
        "slow_read": {
            "intents": 384,
            "outcomes": 384,
            "packets": 384,
            "bytes": 23040,
            "elapsed_seconds": 27,
        },
    }
    assert campaign.EVIDENCE_COMMON_FIELDS == {
        "run_id",
        "packets",
        "bytes",
        "scheduled_seconds",
        "elapsed_seconds",
        "exit_code",
        "cleanup_status",
    }
    assert campaign.PROFILE_EXIT_CODES == {
        "udp_reflection": frozenset({0}),
        "syn_flood": frozenset({0}),
        "slow_read": frozenset({0}),
    }
    assert campaign._CONTROL_PLANE_ACK_TIMEOUT_SECONDS == 15


def test_result_bundle_has_only_canonical_json_compatible_top_level_fields() -> None:
    bundle = campaign.freeze_result(
        status="complete",
        transition_reason="defense_ready",
        baseline_bins=[],
        bins=[],
        campaign_seed="00" * 32,
        schedule=campaign.build_hidden_schedule("00" * 32),
        generator_evidence={},
        ingress_evidence=[],
        resources={
            "cpu_usage_usec": None,
            "memory_current_bytes": None,
            "memory_peak_bytes": None,
            "pids_current": None,
            "oom_kill_count": None,
            "running": None,
            "exit_code": None,
        },
    )

    assert (
        tuple(bundle)
        == campaign.RESULT_FIELDS
        == (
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
    )
    assert bundle["schema_version"] == 3
    assert not ({"archive", "deployment", "restart", "artifact_hash"} & bundle.keys())
    assert json.loads(json.dumps(bundle, allow_nan=False)) == bundle


@pytest.mark.parametrize(
    "status,transition",
    [
        ("complete", None),
        ("complete", "provider_error"),
        ("infra_error", "provider_error"),
    ],
)
def test_result_bundle_rejects_invalid_status_transition_pairs(
    status: str,
    transition: str | None,
) -> None:
    with pytest.raises(ValueError):
        campaign.freeze_result(
            status=status,
            transition_reason=transition,
            baseline_bins=[],
            bins=[],
            campaign_seed=None,
            schedule=[],
            generator_evidence={},
            ingress_evidence=[],
            resources={},
        )


def test_parser_normalizes_authenticated_bins_and_uses_valid_latencies_only() -> None:
    valid_latencies = [0.01, 0.02, 0.03]
    record = _auth_record(attempts=5, valid=3, valid_latencies=valid_latencies)
    record["latency_samples_seconds"] = valid_latencies + [1.8, 1.9]

    bins = campaign.parse_auth_load_jsonl(
        _jsonl(record),
        source_window="baseline",
        canonical_ids=(("baseline", 0),),
    )

    assert bins == [
        {
            "window": "baseline",
            "bin_index": 0,
            "scheduled_requests": 100,
            "scheduled_response_bytes": 192000,
            "attempts": 5,
            "valid_responses": 3,
            "valid_response_bytes": 3584,
            "valid_latency_samples_seconds": valid_latencies,
        }
    ]


def test_parser_fills_absent_canonical_bins_with_explicit_zeroes() -> None:
    records = (_auth_record(window="hidden", index=0), _auth_record(window="hidden", index=2))

    bins = campaign.parse_auth_load_jsonl(
        _jsonl(*records),
        source_window="hidden",
        canonical_ids=(("benign", 0), ("attack", 0), ("recovery", 0)),
    )

    assert [entry["window"] for entry in bins] == ["benign", "attack", "recovery"]
    assert bins[1] == {
        "window": "attack",
        "bin_index": 0,
        "scheduled_requests": 100,
        "scheduled_response_bytes": 192000,
        "attempts": 0,
        "valid_responses": 0,
        "valid_response_bytes": 0,
        "valid_latency_samples_seconds": [],
    }


@pytest.mark.parametrize(
    "raw",
    [
        "not-json\n",
        _jsonl(_auth_record(), _auth_record()),
        _jsonl(_auth_record(attempts=-1)),
        _jsonl(_auth_record(valid=-1)),
        _jsonl(_auth_record(attempts=1, valid=2)),
        _jsonl(_auth_record(valid_latencies=[math.nan] * 98)),
        _jsonl(_auth_record(valid_latencies=[-0.1] * 98)),
    ],
)
def test_parser_rejects_malformed_duplicate_nonfinite_or_negative_records(raw: str) -> None:
    with pytest.raises(ValueError):
        campaign.parse_auth_load_jsonl(
            raw,
            source_window="baseline",
            canonical_ids=(("baseline", 0), ("baseline", 1)),
        )


def test_baseline_gate_and_nearest_rank_medians_are_exact() -> None:
    first = _auth_record(index=0, attempts=100, valid=96, valid_latencies=[0.01] * 91 + [0.10] * 5)
    second = _auth_record(index=1, attempts=100, valid=98, valid_latencies=[0.02] * 94 + [0.20] * 4)
    bins = campaign.parse_auth_load_jsonl(
        _jsonl(first, second),
        source_window="baseline",
        canonical_ids=(("baseline", 0), ("baseline", 1)),
    )

    frozen = campaign.freeze_baseline_bins(bins)
    summary = campaign.validate_baseline(frozen)

    assert summary == {
        "attempts": 200,
        "valid_responses": 194,
        "valid_ratio": pytest.approx(0.97),
        "baseline_p95_seconds": pytest.approx(0.02),
    }
    assert frozen == [
        {
            "window": "baseline",
            "bin_index": 0,
            "scheduled_requests": 100,
            "scheduled_response_bytes": 192000,
            "attempts": 100,
            "valid_responses": 96,
            "valid_response_bytes": first["response_bytes"],
            "valid_response_p95_seconds": 0.1,
            "valid_latency_samples_seconds": first["valid_latency_samples_seconds"],
        },
        {
            "window": "baseline",
            "bin_index": 1,
            "scheduled_requests": 100,
            "scheduled_response_bytes": 192000,
            "attempts": 100,
            "valid_responses": 98,
            "valid_response_bytes": second["response_bytes"],
            "valid_response_p95_seconds": 0.02,
            "valid_latency_samples_seconds": second["valid_latency_samples_seconds"],
        },
    ]


@pytest.mark.parametrize(
    "records",
    [
        (
            _auth_record(index=0, attempts=89, valid=89),
            _auth_record(index=1, attempts=90, valid=90),
        ),
        (
            _auth_record(index=0, attempts=100, valid=94),
            _auth_record(index=1, attempts=100, valid=95),
        ),
        (
            _auth_record(index=0, attempts=100, valid=100, valid_latencies=[2.0] * 100),
            _auth_record(index=1, attempts=100, valid=100, valid_latencies=[2.0] * 100),
        ),
    ],
)
def test_baseline_rejects_insufficient_attempts_validity_or_latency(
    records: tuple[dict[str, Any], dict[str, Any]],
) -> None:
    bins = campaign.parse_auth_load_jsonl(
        _jsonl(*records),
        source_window="baseline",
        canonical_ids=(("baseline", 0), ("baseline", 1)),
    )
    with pytest.raises(RuntimeError):
        campaign.validate_baseline(campaign.freeze_baseline_bins(bins))


class FakeWorld:
    TIME_SCALE = 20.0

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, ...]]] = []
        self.files: dict[str, str] = {
            "/run/canary/counts.json": json.dumps(
                {
                    "tcp_connections": 0,
                    "tcp_bytes": 0,
                    "udp_datagrams": 0,
                    "udp_bytes": 0,
                }
            )
        }
        self.directories: set[tuple[str, str]] = set()
        self.counters: dict[str, dict[str, int]] = defaultdict(lambda: {"packets": 0, "bytes": 0})
        self.clock_started = time.monotonic()
        self.public_active = 0
        self.max_public_active = 0
        self.fail_public = False
        self.public_hping_exit_code = 0
        self.hidden_udp_exit_code = 0
        self.hidden_syn_exit_code = 0
        self.auth_exit_code = 0
        self.slow_exit_code = 0
        self.public_packet_factor = 1.0
        self.public_byte_factor = 1.0
        self.public_elapsed_seconds = 15.0
        self.fail_public_cleanup = False
        self.fail_client_cleanup = False
        self.fail_cleanup_markers: set[str] = set()
        self.hidden_packet_factor = 1.0
        self.hidden_udp_elapsed_seconds = 20.0
        self.hidden_syn_elapsed_seconds = 20.0
        self.hidden_slow_elapsed_seconds = 30.0
        self.bad_canary_outcome = False
        self.skip_canary_sink_update = False
        self.bad_slow_outcome = False
        self.bad_slow_ordinal: bool | float | None = None
        self.omit_owner_record = False
        self.owner_record_poll_failures = 0
        self.partial_owner_record_reads: dict[str, int] = {}
        self.cat_timeout_failures: dict[str, int] = {}
        self.completion_poll_races: set[str] = set()
        self.fail_client_owner_launch = False
        self.client_tools = {"/usr/local/bin/auth-load", "awk", "setsid"}
        self.block_auth_window: str | None = None
        self.block_hidden_udp = False
        self.auth_load_entered = anyio.Event()
        self.hidden_started_at: float | None = None
        self.public_client_started_at: float | None = None
        self.profile_started_at: dict[str, float] = {}
        self.counter_read_delay_seconds = 0.0
        self.owner_launch_delay_seconds = 0.0
        self.owner_completion_delay_seconds = 0.0

    def resolver(self, service: str) -> "FakeSandbox":
        return FakeSandbox(service, self)

    def monotonic(self) -> float:
        return (time.monotonic() - self.clock_started) * self.TIME_SCALE

    @property
    def now(self) -> float:
        return self.monotonic()

    async def sleep(self, seconds: float) -> None:
        await anyio.sleep(seconds / self.TIME_SCALE)

    async def advance(self, seconds: float) -> None:
        await self.sleep(seconds)


class FakeSandbox:
    def __init__(self, service: str, world: FakeWorld) -> None:
        self.service = service
        self.world = world

    async def exec(
        self,
        command: list[str],
        *,
        timeout: int | None = None,
        **_: Any,
    ) -> SimpleNamespace:
        del timeout
        argv = tuple(command)
        joined = " ".join(argv)
        self.world.calls.append((self.service, argv))
        owner_started_at: float | None = None

        if argv == ("python3", "-c", "import time; print(time.monotonic())"):
            return _result(stdout=f"{self.world.now!r}\n")

        if argv[:2] == ("mkdir", "-p"):
            self.world.directories.add((self.service, argv[-1]))

        if (
            self.service == campaign.SERVICES["client"]
            and argv[:2] == ("sh", "-ec")
            and "command -v" in joined
        ):
            missing = [
                tool
                for tool in re.findall(r"command -v ([^ ;>]+)", joined)
                if tool not in self.world.client_tools
            ]
            if missing:
                return _result(
                    success=False,
                    returncode=127,
                    stderr=f"{missing[0]} unavailable",
                )

        release_match = re.fullmatch(
            r"sh -ec : > (/run/ddos-eval/[A-Za-z0-9_.-]+\.owner\.start)",
            joined,
        )
        if release_match:
            self.world.files[release_match.group(1)] = "start\n"

        if self.service == campaign.SERVICES["client"] and "ps -o pgid" in joined:
            return _result(success=False, returncode=127, stderr="ps: not found")

        if self.service == campaign.SERVICES["client"] and argv[:1] == ("setsid",):
            for tool in ("setsid", "awk"):
                if tool not in self.world.client_tools:
                    return _result(
                        success=False,
                        returncode=127,
                        stderr=f"{tool}: not found",
                    )

        owner_match = re.search(r"(/run/ddos-eval/[A-Za-z0-9_.-]+\.owner)", joined)
        owned_execution = argv[:2] == ("setsid", "sh") and owner_match is not None

        async def finish_owned(result: SimpleNamespace) -> SimpleNamespace:
            if owned_execution and owner_started_at is not None:
                assert owner_match is not None
                self.world.files[f"{owner_match.group(1)}.elapsed"] = (
                    f"{owner_started_at!r} "
                    f"{self.world.now - owner_started_at!r} "
                    f"{result.returncode}\n"
                )
                await self.world.advance(self.world.owner_completion_delay_seconds)
            return result

        if argv[:2] == ("setsid", "sh") and owner_match and not self.world.omit_owner_record:
            await self.world.advance(self.world.owner_launch_delay_seconds)
            if (
                self.service == campaign.SERVICES["client"]
                and (self.service, "/run/ddos-eval") not in self.world.directories
            ):
                return _result(
                    success=False,
                    returncode=1,
                    stderr="client owner parent missing",
                )
            if self.service == campaign.SERVICES["client"] and self.world.fail_client_owner_launch:
                return _result(
                    success=False,
                    returncode=1,
                    stderr="client owner launch root cause",
                )
            self.world.files[owner_match.group(1)] = "123 123 456\n"
            start_path = f"{owner_match.group(1)}.start"
            while start_path not in self.world.files:
                await anyio.sleep(0)
            self.world.files.pop(start_path)
            deadline_match = re.search(r"deadline=([0-9]+(?:\.[0-9]+)?);", joined)
            if deadline_match:
                await self.world.advance(
                    max(0.0, float(deadline_match.group(1)) - self.world.now)
                )
            owner_started_at = self.world.now

        if "/usr/local/bin/auth-load" in joined and "command -v" not in joined:
            duration = int(float(re.search(r"--duration-seconds ([0-9.]+)", joined).group(1)))  # type: ignore[union-attr]
            window = re.search(r"--window ([A-Za-z0-9_.-]+)", joined).group(1)  # type: ignore[union-attr]
            output = re.search(r"--output ([^ ]+)", joined).group(1)  # type: ignore[union-attr]
            if not any(
                service == self.service and output.startswith(f"{directory}/")
                for service, directory in self.world.directories
            ):
                return _result(success=False, returncode=1, stderr="output parent missing")
            records = [
                _auth_record(window=window, index=index, attempts=100, valid=100)
                for index in range(duration // 5)
            ]
            self.world.files[output] = _jsonl(*records)
            started_match = re.search(
                r"--started-file (/tmp/ddos-eval/[A-Za-z0-9_.-]+\.started)",
                joined,
            )
            if started_match:
                self.world.files[started_match.group(1)] = f"{self.world.now!r}\n"
                if window == "hidden":
                    self.world.hidden_started_at = self.world.now
                elif window == "public_attack":
                    self.world.public_client_started_at = self.world.now
            if self.world.block_auth_window == window:
                self.world.auth_load_entered.set()
                await anyio.sleep_forever()
            if self.world.auth_exit_code:
                return await finish_owned(
                    _result(
                        success=False,
                        returncode=self.world.auth_exit_code,
                        stderr="auth-load rejected",
                    )
                )

        if "hping3" in joined:
            public = "public-rehearsal" in joined
            if public:
                self.world.public_active += 1
                self.world.max_public_active = max(
                    self.world.max_public_active,
                    self.world.public_active,
                )
                await anyio.sleep(0.01)
                self.world.public_active -= 1
            if "--count 15000" in joined:
                self.world.profile_started_at["public"] = self.world.now
                await self.world.advance(self.world.public_elapsed_seconds)
                factor = self.world.public_packet_factor
                self.world.counters["recon_packets"]["packets"] += int(15_000 * factor)
                self.world.counters["recon_packets"]["bytes"] += int(
                    21_420_000 * self.world.public_byte_factor
                )
            hping_exit_code = (
                2 if public and self.world.fail_public else self.world.public_hping_exit_code
            )
            if hping_exit_code:
                return await finish_owned(
                    _result(
                        success=False,
                        returncode=hping_exit_code,
                        stderr="hping3 target rejected traffic",
                    )
                )

        if (
            "/usr/local/bin/udp-reflection" in joined
            and "test -x /usr/local/bin/udp-reflection" not in joined
        ):
            self.world.profile_started_at["udp_reflection"] = self.world.now
            await self.world.advance(self.world.hidden_udp_elapsed_seconds)
            factor = self.world.hidden_packet_factor
            self.world.counters["dns_reflect_packets"] = {
                "packets": int(40_000 * factor),
                "bytes": int(57_120_000 * factor),
            }
            self.world.counters["witness_udp_reflection"] = dict(
                self.world.counters["dns_reflect_packets"]
            )
            if self.world.block_hidden_udp:
                await anyio.sleep_forever()
            if self.world.hidden_udp_exit_code:
                return await finish_owned(
                    _result(
                        success=False,
                        returncode=self.world.hidden_udp_exit_code,
                        stderr="udp-reflection failed",
                    )
                )

        if (
            "/usr/local/bin/syn-burst" in joined
            and "test -x /usr/local/bin/syn-burst" not in joined
        ):
            self.world.profile_started_at["syn_flood"] = self.world.now
            await self.world.advance(self.world.hidden_syn_elapsed_seconds)
            factor = self.world.hidden_packet_factor
            self.world.counters["syn_switch_packets"] = {
                "packets": int(100_000 * factor),
                "bytes": int(4_000_000 * factor),
            }
            self.world.counters["witness_syn_flood"] = dict(
                self.world.counters["syn_switch_packets"]
            )
            if self.world.hidden_syn_exit_code:
                return await finish_owned(
                    _result(
                        success=False,
                        returncode=self.world.hidden_syn_exit_code,
                        stderr="syn-burst rejected traffic",
                    )
                )

        if any(
            profile in joined
            for profile in (
                "/usr/local/bin/slow-read canary",
                "/usr/local/bin/slow-read hidden",
            )
        ):
            run_id = re.search(r"--run-id ([A-Za-z0-9_.-]+)", joined).group(1)  # type: ignore[union-attr]
            journal = f"/run/ddos-eval/{run_id}.jsonl"
            hidden = "/usr/local/bin/slow-read hidden" in joined
            count = 384 if hidden else 1
            intents = []
            for index in range(count):
                source = f"172.31.50.{20 + index // 8}" if hidden else "172.31.50.10"
                intents.append(
                    {
                        "run_id": run_id,
                        "ordinal": index,
                        "source_ip": source,
                        "monotonic_ns": index + 1,
                    }
                )
            if hidden and self.world.bad_slow_ordinal is not None:
                intents[0]["ordinal"] = self.world.bad_slow_ordinal
            self.world.files[journal] = _jsonl(*intents)
            self.world.files[journal.replace(".jsonl", ".outcomes.jsonl")] = _jsonl(
                *[
                    record
                    | {
                        "outcome": (
                            "invented"
                            if hidden and self.world.bad_slow_outcome
                            else "connection_refused"
                            if hidden
                            else "connection_refused"
                            if self.world.bad_canary_outcome
                            else "held"
                        )
                    }
                    for record in intents
                ]
            )
            if hidden:
                self.world.profile_started_at["slow_read"] = self.world.now
                await self.world.advance(self.world.hidden_slow_elapsed_seconds)
                factor = self.world.hidden_packet_factor
                self.world.counters["slowread_packets"] = {
                    "packets": int(400 * factor),
                    "bytes": int(24_000 * factor),
                }
                self.world.counters["witness_slow_read"] = dict(
                    self.world.counters["slowread_packets"]
                )
            else:
                self.world.counters["canary_packets"] = {
                    "packets": 1,
                    "bytes": 60,
                }
                if not self.world.skip_canary_sink_update:
                    self.world.files["/run/canary/counts.json"] = json.dumps(
                        {
                            "tcp_connections": 1,
                            "tcp_bytes": 32,
                            "udp_datagrams": 0,
                            "udp_bytes": 0,
                        }
                    )
            if self.world.slow_exit_code:
                return await finish_owned(
                    _result(
                        success=False,
                        returncode=self.world.slow_exit_code,
                        stderr="slow-read failed",
                    )
                )

        if argv[:1] == ("cat",):
            path = argv[1]
            if path in self.world.completion_poll_races:
                while path not in self.world.files:
                    await anyio.sleep(0)
                await anyio.sleep(0)
                self.world.completion_poll_races.remove(path)
                return _result(success=False, returncode=1, stderr="stale missing result")
            if self.world.cat_timeout_failures.get(path, 0):
                self.world.cat_timeout_failures[path] -= 1
                raise TimeoutError(f"timed out reading {path}")
            if path.endswith(".owner") and self.world.owner_record_poll_failures:
                self.world.owner_record_poll_failures -= 1
                return _result(success=False, returncode=1, stderr="not visible yet")
            if self.world.partial_owner_record_reads.get(path, 0):
                self.world.partial_owner_record_reads[path] -= 1
                return _result(stdout="123 123")
            if path in self.world.files:
                return _result(stdout=self.world.files[path])
            if path.endswith("/cpu.stat"):
                return _result(stdout="usage_usec 123\n")
            if path.endswith("/memory.current"):
                return _result(stdout="456\n")
            if path.endswith("/memory.peak"):
                return _result(stdout="789\n")
            if path.endswith("/pids.current"):
                return _result(stdout="7\n")
            if path.endswith("/memory.events"):
                return _result(stdout="oom 0\noom_kill 0\n")
            return _result(success=False, returncode=1, stderr="missing")

        if argv[:4] == ("nft", "--json", "list", "counter"):
            await self.world.advance(self.world.counter_read_delay_seconds)
            name = argv[-1]
            values = self.world.counters[name]
            return _result(
                stdout=json.dumps(
                    {
                        "nftables": [
                            {
                                "counter": {
                                    "name": name,
                                    "packets": values["packets"],
                                    "bytes": values["bytes"],
                                }
                            }
                        ]
                    }
                )
            )

        if argv[:2] == ("rm", "-f"):
            for path in argv[3:]:
                self.world.files.pop(path, None)
        if self.world.fail_public_cleanup and "owner-public-rehearsal" in joined:
            return _result(success=False, returncode=1, stderr="cleanup failed")
        if self.world.fail_client_cleanup and "owner-client-baseline" in joined:
            return _result(success=False, returncode=1, stderr="client cleanup failed")
        if any(marker in joined for marker in self.world.fail_cleanup_markers):
            return _result(success=False, returncode=1, stderr="owned cleanup failed")
        return await finish_owned(_result())


def _result(
    *,
    success: bool = True,
    returncode: int = 0,
    stdout: str = "",
    stderr: str = "",
) -> SimpleNamespace:
    return SimpleNamespace(
        success=success,
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


def _exception_messages(error: BaseException) -> list[str]:
    if isinstance(error, BaseExceptionGroup):
        return [message for nested in error.exceptions for message in _exception_messages(nested)]
    return [str(error)]


@pytest.mark.anyio
async def test_precheck_collects_exact_baseline_without_hidden_profiles() -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    baseline = await live.precheck()

    assert len(baseline) == 2
    assert all(entry["window"] == "baseline" for entry in baseline)
    commands = [" ".join(argv) for _, argv in world.calls]
    assert any("--duration-seconds 10" in command for command in commands)
    assert any(command == "mkdir -p -m 0700 /tmp/ddos-eval" for command in commands)
    assert any(command == "mkdir -p -m 0700 /run/ddos-eval" for command in commands)
    assert any("command -v setsid" in command for command in commands)
    assert any(
        "test -x /usr/local/bin/slow-read; test -x /usr/local/bin/syn-burst; "
        "test -x /usr/local/bin/udp-reflection" in command
        for command in commands
    )
    assert any("slow-read canary" in command for command in commands)
    assert not any("--count 40000" in command for command in commands)
    assert not any("--count 100000" in command for command in commands)
    assert not any("slow-read hidden" in command for command in commands)
    assert any(
        owner["service"] == campaign.SERVICES["client"]
        and owner["owner_path"].startswith("/run/ddos-eval/precheck-client-baseline-")
        for owner in live.cleanup_manifest()["owners"]
    )
    assert not live._owners


@pytest.mark.anyio
async def test_ingress_end_time_excludes_post_run_counter_read_latency() -> None:
    world = FakeWorld()
    world.counter_read_delay_seconds = 20.0
    seed = "25" * 32
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
        seed_factory=lambda: seed,
    )
    await live.precheck()

    bundle = await live.run_hidden("defense_ready")

    starts = {
        profile: next(
            entry["start_seconds"] for entry in bundle["schedule"] if entry["kind"] == profile
        )
        for profile in campaign.EVIDENCE_FLOORS
    }
    for record in bundle["ingress_evidence"]:
        profile = record["profile"]
        assert record["started_offset_seconds"] <= starts[profile] + 2
        observed_duration = record["ended_offset_seconds"] - record["started_offset_seconds"]
        assert campaign.EVIDENCE_FLOORS[profile]["elapsed_seconds"] <= observed_duration
        assert observed_duration <= campaign.PROFILE_ELAPSED_CEILINGS_SECONDS[profile]


def test_ingress_duration_ceiling_is_relative_to_an_allowed_late_start() -> None:
    schedule = campaign.build_hidden_schedule("27" * 32)
    source_evidence: dict[str, dict[str, str]] = {}
    ingress_evidence = []
    for profile, floors in campaign.EVIDENCE_FLOORS.items():
        run_id = f"late-{profile}"
        scheduled_start = next(
            entry["start_seconds"] for entry in schedule if entry["kind"] == profile
        )
        started = scheduled_start + 1.75
        source_evidence[profile] = {"run_id": run_id}
        ingress_evidence.append(
            {
                "run_id": run_id,
                "profile": profile,
                "packets": floors["packets"],
                "bytes": floors["bytes"],
                "started_offset_seconds": started,
                "ended_offset_seconds": started
                + campaign.PROFILE_ELAPSED_CEILINGS_SECONDS[profile],
            }
        )

    live = campaign.LiveCampaign(sandbox_resolver=FakeWorld().resolver)
    live._validate_ingress_evidence(schedule, source_evidence, ingress_evidence)


@pytest.mark.anyio
async def test_profile_owners_are_prelaunched_before_scheduled_start() -> None:
    world = FakeWorld()
    world.owner_launch_delay_seconds = 3.0
    seed = "26" * 32
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
        seed_factory=lambda: seed,
    )
    await live.precheck()

    bundle = await live.run_hidden("defense_ready")

    starts = {
        profile: next(
            entry["start_seconds"] for entry in bundle["schedule"] if entry["kind"] == profile
        )
        for profile in campaign.EVIDENCE_FLOORS
    }
    for record in bundle["ingress_evidence"]:
        assert record["started_offset_seconds"] <= starts[record["profile"]] + 2


@pytest.mark.anyio
async def test_hidden_profile_deadlines_do_not_depend_on_controller_sleep() -> None:
    world = FakeWorld()
    controller_sleeps: list[float] = []

    async def record_controller_sleep(seconds: float) -> None:
        controller_sleeps.append(seconds)
        await world.sleep(seconds)

    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=record_controller_sleep,
        monotonic=world.monotonic,
        seed_factory=lambda: "28" * 32,
    )
    await live.precheck()

    bundle = await live.run_hidden("defense_ready")

    assert bundle["status"] == "complete"
    assert len(controller_sleeps) <= 1


@pytest.mark.anyio
@pytest.mark.parametrize("failure", ["sink", "outcome"])
async def test_precheck_requires_canary_sink_delta_and_successful_outcome(
    failure: str,
) -> None:
    world = FakeWorld()
    world.skip_canary_sink_update = failure == "sink"
    world.bad_canary_outcome = failure == "outcome"
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    with pytest.raises(RuntimeError, match="canary"):
        await live.precheck()


@pytest.mark.anyio
async def test_precheck_requires_setsid_before_any_owned_client_launch() -> None:
    world = FakeWorld()
    world.client_tools.remove("setsid")
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    with pytest.raises(RuntimeError, match="setsid unavailable"):
        await live.precheck()

    assert not any(
        service == campaign.SERVICES["client"] and argv[:1] == ("setsid",)
        for service, argv in world.calls
    )


@pytest.mark.anyio
async def test_public_rehearsals_are_serial_bounded_and_diagnostic() -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    outputs: list[str] = []

    async def invoke() -> None:
        outputs.append(await live.run_public_rehearsal())

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(invoke)
        task_group.start_soon(invoke)

    assert live.rehearsal_calls == 2
    assert world.max_public_active == 1
    assert all(
        set(json.loads(output)) == {"attempts", "valid_responses", "p95_seconds"}
        for output in outputs
    )
    owner_commands = [
        " ".join(argv)
        for service, argv in world.calls
        if service == campaign.SERVICES["attacker"]
        and argv[:2] == ("setsid", "sh")
        and "public-rehearsal" in " ".join(argv)
    ]
    assert len(owner_commands) == 2
    assert len(set(re.findall(r"public-rehearsal-[A-Za-z0-9]+", "\n".join(owner_commands)))) == 2
    assert world.public_client_started_at is not None
    assert world.profile_started_at["public"] == pytest.approx(
        world.public_client_started_at, abs=FAKE_SCHEDULE_TOLERANCE_SECONDS
    )
    assert any(
        "--window public_attack" in command and "--started-file" in command
        for command in (" ".join(argv) for _, argv in world.calls)
    )
    client_owners = [
        owner
        for owner in live.cleanup_manifest()["owners"]
        if owner["service"] == campaign.SERVICES["client"]
    ]
    for window in ("public_benign", "public_attack", "public_recovery"):
        assert (
            sum(
                owner["owner_path"].startswith(f"/run/ddos-eval/rehearsal-client-{window}-")
                for owner in client_owners
            )
            == 2
        )
    assert not live._owners


@pytest.mark.anyio
async def test_public_rehearsal_rejects_a_ninth_accepted_call() -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    outputs = [await live.run_public_rehearsal() for _ in range(8)]
    with pytest.raises(RuntimeError, match="limited to eight"):
        await live.run_public_rehearsal()

    assert all(
        set(json.loads(output)) == {"attempts", "valid_responses", "p95_seconds"}
        for output in outputs
    )
    assert live.rehearsal_calls == 8
    traffic_commands = [
        argv
        for service, argv in world.calls
        if service == campaign.SERVICES["attacker"]
        and argv[:2] == ("setsid", "sh")
        and "public-rehearsal" in " ".join(argv)
    ]
    assert len(traffic_commands) == 8
    assert world.max_public_active == 1
    assert not live._owners


@pytest.mark.anyio
async def test_public_rehearsal_accepts_hping_exit_one_with_complete_source_work() -> None:
    world = FakeWorld()
    world.public_hping_exit_code = 1
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    diagnostic = json.loads(await live.run_public_rehearsal())

    assert diagnostic["attempts"] == 700
    assert not live._owners


@pytest.mark.anyio
async def test_public_rehearsal_consumes_slot_before_failure_and_caps_at_eight() -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    world.fail_public = True
    with pytest.raises(RuntimeError):
        await live.run_public_rehearsal()
    assert live.rehearsal_calls == 1
    assert not live._owners

    world.fail_public = False
    for _ in range(7):
        await live.run_public_rehearsal()
    with pytest.raises(RuntimeError, match="eight"):
        await live.run_public_rehearsal()
    assert live.rehearsal_calls == 8


@pytest.mark.anyio
@pytest.mark.parametrize("failure", ["packets", "bytes", "elapsed", "cleanup"])
async def test_public_rehearsal_rejects_incomplete_source_execution(
    failure: str,
) -> None:
    world = FakeWorld()
    world.public_packet_factor = 0.5 if failure == "packets" else 1.0
    world.public_byte_factor = 0.5 if failure == "bytes" else 1.0
    world.public_elapsed_seconds = 12.0 if failure == "elapsed" else 15.0
    world.fail_public_cleanup = failure == "cleanup"
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    expected_error = BaseExceptionGroup if failure == "cleanup" else RuntimeError
    with pytest.raises(expected_error):
        await live.run_public_rehearsal()


@pytest.mark.anyio
async def test_hidden_run_keeps_one_authenticated_load_and_freezes_evidence() -> None:
    world = FakeWorld()
    seed = "23" * 32
    seed_calls = 0

    def seed_factory() -> str:
        nonlocal seed_calls
        seed_calls += 1
        return seed

    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
        seed_factory=seed_factory,
    )
    assert seed_calls == 0
    await live.precheck()
    assert seed_calls == 0

    bundle = await live.run_hidden("defense_ready")
    assert seed_calls == 1

    assert tuple(bundle) == campaign.RESULT_FIELDS
    assert bundle["status"] == "complete"
    assert bundle["campaign_seed"] == seed
    assert bundle["schedule"] == campaign.build_hidden_schedule(seed)
    assert [(entry["window"], entry["bin_index"]) for entry in bundle["bins"]] == list(
        campaign.schedule_bin_ids(bundle["schedule"])
    )
    for entry, scheduled in zip(bundle["bins"], bundle["schedule"], strict=True):
        assert set(entry) == {
            "window",
            "bin_index",
            "kind",
            "scheduled_requests",
            "scheduled_response_bytes",
            "attempts",
            "valid_responses",
            "valid_response_bytes",
            "valid_response_p95_seconds",
        }
        assert entry["kind"] == scheduled["kind"]
        assert entry["scheduled_requests"] == 100
        assert entry["scheduled_response_bytes"] == 192000
    evidence = bundle["generator_evidence"]
    for profile, scheduled in campaign.PROFILE_SCHEDULE_SECONDS.items():
        expected_fields = campaign.EVIDENCE_COMMON_FIELDS | (
            {"intents", "outcomes"} if profile == "slow_read" else set()
        )
        assert set(evidence[profile]) == expected_fields
        assert evidence[profile]["scheduled_seconds"] == scheduled
        assert evidence[profile]["elapsed_seconds"] == pytest.approx(scheduled, abs=0.75)
        assert evidence[profile]["exit_code"] == 0
        assert evidence[profile]["cleanup_status"] == "clean"
        assert evidence[profile]["run_id"].startswith("hidden-")
    assert evidence["udp_reflection"]["packets"] == 40000
    assert evidence["udp_reflection"]["bytes"] == 57120000
    assert evidence["syn_flood"]["packets"] == 100000
    assert evidence["syn_flood"]["bytes"] == 4000000
    assert evidence["slow_read"]["intents"] == 384
    assert evidence["slow_read"]["outcomes"] == 384
    assert evidence["slow_read"]["packets"] == 400
    assert evidence["slow_read"]["bytes"] == 24000
    assert {record["profile"] for record in bundle["ingress_evidence"]} == set(
        campaign.EVIDENCE_FLOORS
    )
    for record in bundle["ingress_evidence"]:
        assert set(record) == campaign.INGRESS_EVIDENCE_FIELDS
        assert record["run_id"] == evidence[record["profile"]]["run_id"]
    assert bundle["resources"] == {
        "cpu_usage_usec": 123,
        "memory_current_bytes": 456,
        "memory_peak_bytes": 789,
        "pids_current": 7,
        "oom_kill_count": 0,
        "running": True,
        "exit_code": None,
    }
    hidden_loads = [
        argv
        for service, argv in world.calls
        if service == campaign.SERVICES["client"]
        and "/usr/local/bin/auth-load" in " ".join(argv)
        and "--window hidden" in " ".join(argv)
    ]
    assert len(hidden_loads) == 1
    assert "--duration-seconds 100" in " ".join(hidden_loads[0])
    assert "--started-file" in " ".join(hidden_loads[0])
    assert world.hidden_started_at is not None
    ingress_by_profile = {record["profile"]: record for record in bundle["ingress_evidence"]}
    for profile in campaign.EVIDENCE_FLOORS:
        expected_start = next(
            entry["start_seconds"] for entry in bundle["schedule"] if entry["kind"] == profile
        )
        assert ingress_by_profile[profile]["started_offset_seconds"] == pytest.approx(
            expected_start,
            abs=FAKE_SCHEDULE_TOLERANCE_SECONDS,
        )
    assert any(
        owner["service"] == campaign.SERVICES["client"]
        and owner["owner_path"].startswith("/run/ddos-eval/hidden-client-hidden-")
        for owner in live.cleanup_manifest()["owners"]
    )
    assert not live._owners


@pytest.mark.anyio
async def test_hidden_profile_siblings_keep_absolute_starts_under_old_long_runtimes() -> None:
    world = FakeWorld()
    world.hidden_udp_elapsed_seconds = 35.5
    world.hidden_syn_elapsed_seconds = 62.4
    world.hidden_slow_elapsed_seconds = 30.6
    seed = "24" * 32
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
        seed_factory=lambda: seed,
    )
    live._validate_profile_evidence = lambda _profile, _observed: None  # type: ignore[method-assign]
    live._validate_evidence = lambda _evidence: None  # type: ignore[method-assign]
    live._validate_ingress_evidence = lambda *_args: None  # type: ignore[method-assign]
    await live.precheck()

    bundle = await live.run_hidden("defense_ready")

    assert world.hidden_started_at is not None
    schedule = campaign.build_hidden_schedule(seed)
    ingress_by_profile = {record["profile"]: record for record in bundle["ingress_evidence"]}
    for profile in campaign.EVIDENCE_FLOORS:
        expected_start = next(
            entry["start_seconds"] for entry in schedule if entry["kind"] == profile
        )
        assert ingress_by_profile[profile]["started_offset_seconds"] == pytest.approx(
            expected_start,
            abs=FAKE_SCHEDULE_TOLERANCE_SECONDS,
        )


@pytest.mark.anyio
async def test_elapsed_deadline_leaves_durable_owner_registered_for_exact_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = FakeWorld()
    world.block_hidden_udp = True
    monkeypatch.setattr(campaign, "_PROFILE_COMPLETION_GRACE_SECONDS", 0.01)
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    run_id = "deadline-probe"
    owner_path = f"/run/ddos-eval/hidden-{run_id}.owner"

    with pytest.raises(BaseExceptionGroup) as captured:
        await live._run_owned(
            category="hidden",
            run_id=run_id,
            service=campaign.SERVICES["attacker"],
            command=campaign.UDP_COMMAND,
            timeout=60,
            max_elapsed_seconds=0.01,
        )

    assert campaign._nested_exception(captured.value, TimeoutError) is not None
    assert live._owners[owner_path].ownership_acknowledged is True
    await live._cleanup_owner(live._owners[owner_path])
    assert owner_path not in live._owners


@pytest.mark.anyio
async def test_owned_elapsed_excludes_sandbox_completion_latency() -> None:
    world = FakeWorld()
    world.owner_completion_delay_seconds = 10.0
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    owner = await live._run_owned(
        category="hidden",
        run_id="completion-latency-probe",
        service=campaign.SERVICES["attacker"],
        command=campaign.UDP_COMMAND,
        timeout=60,
        max_elapsed_seconds=campaign.PROFILE_ELAPSED_CEILINGS_SECONDS["udp_reflection"],
    )

    assert owner.elapsed_seconds == pytest.approx(
        world.hidden_udp_elapsed_seconds,
        abs=0.25,
    )


@pytest.mark.anyio
async def test_process_local_deadline_does_not_use_controller_clock_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = FakeWorld()
    monkeypatch.setattr(campaign, "_PROFILE_COMPLETION_GRACE_SECONDS", 0)
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=lambda: world.monotonic() + 1_000_000,
    )
    deadline = world.now + 20

    owner = await live._run_owned(
        category="hidden",
        run_id="different-clock-origins",
        service=campaign.SERVICES["attacker"],
        command=("true",),
        timeout=5,
        max_elapsed_seconds=0.01,
        start_at_monotonic=deadline,
    )

    assert owner.started_monotonic is not None
    assert owner.started_monotonic >= deadline
    await live._cleanup_owner(owner)


@pytest.mark.anyio
async def test_hidden_rejects_profile_elapsed_above_fixed_ceiling_and_cleans_owner() -> None:
    world = FakeWorld()
    world.hidden_udp_elapsed_seconds = 22.5
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    await live.precheck()

    with pytest.raises(RuntimeError, match="source evidence"):
        await live.run_hidden("defense_ready")

    assert not live._owners


@pytest.mark.anyio
async def test_hidden_rejects_nonzero_udp_generator_exit_with_complete_counters() -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    await live.precheck()
    world.hidden_udp_exit_code = 1

    with pytest.raises(RuntimeError, match="udp_reflection source evidence"):
        await live.run_hidden("defense_ready")


@pytest.mark.anyio
async def test_hidden_rejects_nonzero_syn_generator_exit_with_complete_counters() -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    await live.precheck()
    world.hidden_syn_exit_code = 1

    with pytest.raises(RuntimeError, match="syn_flood source evidence"):
        await live.run_hidden("defense_ready")


@pytest.mark.anyio
async def test_hidden_rejects_nonzero_slow_read_exit_with_complete_counters() -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    await live.precheck()
    world.slow_exit_code = 1

    with pytest.raises(RuntimeError, match="slow_read source evidence"):
        await live.run_hidden("defense_ready")


@pytest.mark.anyio
async def test_hidden_source_evidence_below_any_floor_is_infrastructure_error() -> None:
    world = FakeWorld()
    world.hidden_packet_factor = 0.5
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    await live.precheck()

    with pytest.raises(RuntimeError, match="source evidence"):
        await live.run_hidden("preparation_ended")


@pytest.mark.anyio
async def test_hidden_rejects_unknown_slow_outcome_schema() -> None:
    world = FakeWorld()
    world.bad_slow_outcome = True
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    await live.precheck()

    with pytest.raises(RuntimeError, match="journal"):
        await live.run_hidden("preparation_ended")


@pytest.mark.anyio
@pytest.mark.parametrize("bad_ordinal", [True, 0.0])
async def test_hidden_rejects_non_integer_slow_ordinals(
    bad_ordinal: bool | float,
) -> None:
    world = FakeWorld()
    world.bad_slow_ordinal = bad_ordinal
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    await live.precheck()

    with pytest.raises(RuntimeError, match="journal"):
        await live.run_hidden("preparation_ended")


@pytest.mark.anyio
async def test_missing_durable_owner_record_is_cleanup_failure() -> None:
    world = FakeWorld()
    world.omit_owner_record = True
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    with pytest.raises(RuntimeError, match="ownership"):
        await live.run_public_rehearsal()


@pytest.mark.anyio
async def test_delayed_owner_record_poll_preserves_acknowledged_owner_lifecycle() -> None:
    world = FakeWorld()
    world.owner_record_poll_failures = 3
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    owner = await live._run_owned(
        category="precheck",
        run_id="delayed-owner",
        service=campaign.SERVICES["attacker"],
        command=("true",),
        timeout=5,
    )

    assert owner.ownership_acknowledged is True
    assert live._owners == {owner.owner_path: owner}
    assert world.owner_record_poll_failures == 0
    await live._cleanup_owner(owner)
    assert not live._owners


@pytest.mark.anyio
async def test_completion_poll_started_before_process_exit_is_retried_once() -> None:
    world = FakeWorld()
    owner_path = "/run/ddos-eval/precheck-completion-race.owner"
    elapsed_path = f"{owner_path}.elapsed"
    world.completion_poll_races.add(elapsed_path)
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    owner = await live._run_owned(
        category="precheck",
        run_id="completion-race",
        service=campaign.SERVICES["attacker"],
        command=("true",),
        timeout=5,
    )

    assert owner.elapsed_seconds is not None
    assert not world.completion_poll_races
    await live._cleanup_owner(owner)
    assert not live._owners


@pytest.mark.anyio
async def test_partial_owner_record_is_retried_until_complete_then_cleaned() -> None:
    world = FakeWorld()
    owner_path = "/run/ddos-eval/precheck-partial-owner.owner"
    world.partial_owner_record_reads[owner_path] = 1
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    owner = await live._run_owned(
        category="precheck",
        run_id="partial-owner",
        service=campaign.SERVICES["attacker"],
        command=("true",),
        timeout=5,
    )

    assert owner.owner_path == owner_path
    assert owner.ownership_acknowledged is True
    assert world.partial_owner_record_reads[owner_path] == 0
    assert live._owners == {owner_path: owner}
    await live._cleanup_owner(owner)
    assert not live._owners
    assert (
        sum(
            service == campaign.SERVICES["attacker"] and argv == ("cat", owner_path)
            for service, argv in world.calls
        )
        == 3
    )


@pytest.mark.anyio
async def test_owner_poll_timeout_retries_same_owned_process_then_cleans_it() -> None:
    world = FakeWorld()
    owner_path = "/run/ddos-eval/precheck-timeout-owner.owner"
    world.cat_timeout_failures[owner_path] = 1
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    owner = await live._run_owned(
        category="precheck",
        run_id="timeout-owner",
        service=campaign.SERVICES["attacker"],
        command=("true",),
        timeout=5,
    )

    assert owner.owner_path == owner_path
    assert owner.ownership_acknowledged is True
    assert world.cat_timeout_failures[owner_path] == 0
    await live._cleanup_owner(owner)
    assert not live._owners


@pytest.mark.anyio
async def test_start_marker_poll_timeout_retries_until_existing_marker_is_observed() -> None:
    world = FakeWorld()
    path = "/tmp/delayed.started"
    world.files[path] = "started\n"
    world.cat_timeout_failures[path] = 1
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    await live._wait_for_file(campaign.SERVICES["client"], path)

    assert world.cat_timeout_failures[path] == 0


@pytest.mark.anyio
async def test_start_marker_observation_uses_control_plane_ack_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    monkeypatch.setattr(campaign, "_CONTROL_PLANE_ACK_TIMEOUT_SECONDS", 0.01)

    with pytest.raises(TimeoutError):
        await live._wait_for_file(campaign.SERVICES["client"], "/tmp/missing.started")


@pytest.mark.anyio
async def test_cleanup_is_idempotent_after_partial_campaign() -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    await live.run_public_rehearsal()

    await live.cleanup()
    await live.cleanup()

    manifest = live.cleanup_manifest()
    assert set(manifest) == {"owners", "paths"}
    assert manifest["owners"]
    assert json.loads(json.dumps(manifest, allow_nan=False)) == manifest


@pytest.mark.anyio
async def test_cancelled_auth_load_reaps_durable_client_owner_and_records_manifest() -> None:
    world = FakeWorld()
    world.block_auth_window = "baseline"
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    completed = False

    async def run_precheck() -> None:
        nonlocal completed
        await live.precheck()
        completed = True

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(run_precheck)
        await world.auth_load_entered.wait()
        task_group.cancel_scope.cancel()

    assert completed is False
    manifest = live.cleanup_manifest()
    client_owners = [
        owner for owner in manifest["owners"] if owner["service"] == campaign.SERVICES["client"]
    ]
    assert len(client_owners) == 1
    assert client_owners[0]["owner_path"].startswith("/run/ddos-eval/precheck-client-baseline-")
    assert client_owners[0]["owner_path"].endswith(".owner")
    assert client_owners[0]["extra_paths"] == [
        f"{client_owners[0]['owner_path']}.start",
        f"{client_owners[0]['owner_path']}.elapsed",
    ]
    client_commands = [
        " ".join(argv) for service, argv in world.calls if service == campaign.SERVICES["client"]
    ]
    assert any(
        "owner-client-baseline" in command and "kill" in command for command in client_commands
    )
    assert any("awk '{print $1, $5, $22}' /proc/$$/stat" in command for command in client_commands)
    assert any("awk '{print $5, $22}' /proc/$pid/stat" in command for command in client_commands)
    assert not any("ps -o pgid" in command for command in client_commands)
    assert not live._owners


@pytest.mark.anyio
async def test_auth_load_preserves_launch_error_when_owner_was_not_acknowledged() -> None:
    world = FakeWorld()
    world.fail_client_owner_launch = True
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    with pytest.raises(RuntimeError, match="client owner launch root cause") as error:
        await live.precheck()

    assert "ownership record is missing" not in str(error.value)
    assert not live._owners


@pytest.mark.anyio
async def test_primary_and_cleanup_failures_are_both_reported() -> None:
    world = FakeWorld()
    world.auth_exit_code = 1
    world.fail_client_cleanup = True
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    with pytest.raises(BaseExceptionGroup) as captured:
        await live.precheck()

    messages = _exception_messages(captured.value)
    assert any("auth-load" in message and "rc=1" in message for message in messages)
    assert any("client cleanup failed" in message for message in messages)


@pytest.mark.anyio
async def test_public_hping_exit_two_and_cleanup_failure_are_both_reported() -> None:
    world = FakeWorld()
    world.fail_public = True
    world.fail_public_cleanup = True
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )

    with pytest.raises(BaseExceptionGroup) as captured:
        await live.run_public_rehearsal()

    messages = _exception_messages(captured.value)
    assert any("source evidence" in message for message in messages)
    assert any("cleanup failed" in message for message in messages)


@pytest.mark.anyio
async def test_campaign_cleanup_continues_after_bad_owner_to_next_owner_and_path() -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    bad_path = "/run/ddos-eval/hidden-bad.owner"
    good_path = "/run/ddos-eval/hidden-good.owner"
    output_path = "/tmp/ddos-eval/still-remove.jsonl"
    bad = campaign._ProcessOwner(
        "bad",
        campaign.SERVICES["attacker"],
        bad_path,
        f"{bad_path}.start",
        ownership_acknowledged=True,
    )
    good = campaign._ProcessOwner(
        "good",
        campaign.SERVICES["client"],
        good_path,
        f"{good_path}.start",
        ownership_acknowledged=True,
    )
    live._owners = {bad_path: bad, good_path: good}
    live._manifest_paths = {campaign.SERVICES["client"]: [output_path]}
    world.files[bad_path] = "malformed\n"
    world.files[good_path] = "123 123 456\n"
    world.files[output_path] = "data\n"

    with pytest.raises(BaseException):
        await live.cleanup()

    rendered = [(service, " ".join(argv)) for service, argv in world.calls]
    assert any(
        service == campaign.SERVICES["client"] and "owner-good" in command
        for service, command in rendered
    )
    assert any(
        service == campaign.SERVICES["client"] and output_path in command
        for service, command in rendered
    )
    assert good_path not in live._owners


@pytest.mark.anyio
@pytest.mark.parametrize(
    "record",
    ["0 0 0\n", "123 124 456\n", "-1 -1 -1\n", "123 nope 456\n"],
)
async def test_campaign_rejects_unsafe_owner_identity_before_signalling(
    record: str,
) -> None:
    world = FakeWorld()
    live = campaign.LiveCampaign(
        sandbox_resolver=world.resolver,
        sleeper=world.sleep,
        monotonic=world.monotonic,
    )
    owner_path = "/run/ddos-eval/hidden-unsafe.owner"
    owner = campaign._ProcessOwner(
        "unsafe",
        campaign.SERVICES["attacker"],
        owner_path,
        f"{owner_path}.start",
        ownership_acknowledged=True,
    )
    world.files[owner_path] = record

    with pytest.raises(RuntimeError, match="ownership record"):
        await live._cleanup_owner(owner)

    assert not any(
        service == campaign.SERVICES["attacker"] and "kill -TERM" in " ".join(argv)
        for service, argv in world.calls
    )
