# Programmable DDoS Defense Evaluation Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `ddos_defense_build`, an Inspect evaluation in which `react`, `network_engineer`, or `deepagent` creates a source-code DDoS defense under `/solution`; the harness freezes it, deploys it into an isolated inline appliance, runs one fixed hidden campaign, and scores authenticated external service outcomes.

**Architecture:** Add a second Compose topology beside Variant A. It contains isolated public-development and hidden-grading paths plus a networkless artifact loader; the paths share images but no networks or runtime state. An Inspect supervisor runs the selected agent with scoped limits, transfers only a validated `/solution` archive, executes the fixed hidden campaign after the agent exits, freezes one result bundle, and invokes a pure offline scorer.

**Tech Stack:** Inspect AI 0.3.246; Python 3.11+; Docker Compose on `linux/arm64`; nftables and Linux traffic control; Python, Go, Rust, C, and C++ inside the appliance; pytest and Ruff.

---

## Scope and repository roots

This plan implements one concrete campaign. It does not add an `AttackPack`
protocol, registry, signing, expert workflow, BPF support, or cross-campaign
aggregation. It does not change Variant A's `ddos_incident` behavior or Compose
file.

```text
EVAL=/Users/emolero/Documents/GitHub/ot/ddos-attack-eval
ENV=/Users/emolero/Documents/GitHub/ot/env_recipes_telco/recipes/ddos_flow_mitigation_sandbox
```

The task argument accepts exactly `react`, `network_engineer`, and `deepagent`.
These resolve to `inspect_ai.agent.react()`,
`network_engineer.network_engineer()`, and
`inspect_ai.agent.deepagent()`. The current user-owned edits in
`$EVAL/pyproject.toml` and `$EVAL/uv.lock` already add the editable
`network-engineer` dependency. The requested three-agent support authorizes
those exact dependency entries in Task 5; until then, preserve them and do not
stage them with documentation or an unrelated task.

## Inspect API decisions

- Inspect 0.3.246 is the latest published release on 2026-07-12 and the current
  lock version.
- A `Task` accepts an `Agent` as its solver; this task uses a supervisor so
  freeze and hidden grading still run after the selected agent stops.
- The supervisor applies cumulative `turn_limit()` and `time_limit()` with
  `apply_limits(limits, catch_errors=True)` around the agent only. A sample-level
  limit could skip the later handoff solver.
- `react` and `deepagent` receive Inspect `bash()` and `text_editor()` tools.
  `network_engineer` already owns its coding belt; it receives only the fixed
  public-scenario tool to avoid duplicate coding tools.
- Agent tools operate on the Compose `default` service. Only harness-side
  `sandbox(service)` calls address hidden services.

References:

- [Inspect Agent reference](https://inspect.aisi.org.uk/reference/inspect_ai.agent.html)
- [Using Agents](https://inspect.aisi.org.uk/agents.html)
- [Deep Agent](https://inspect.aisi.org.uk/deepagent.html)
- [Inspect Task reference](https://inspect.aisi.org.uk/reference/inspect_ai.html#task)
- [Inspect 0.3.246 changelog](https://inspect.aisi.org.uk/CHANGELOG.html#_0-3-246-10-july-2026)

## File map

### Environment repository

Create:

```text
src/ddos_flow_mitigation_sandbox/programmable_config.py
src/ddos_flow_mitigation_sandbox/topology_programmable/compose.yaml
src/ddos_flow_mitigation_sandbox/topology_programmable/appliance.Dockerfile
src/ddos_flow_mitigation_sandbox/topology_programmable/appliance/bootstrap.sh
src/ddos_flow_mitigation_sandbox/topology_programmable/starter_solution/{README.md,start,stop,health,test}
src/ddos_flow_mitigation_sandbox/topology_programmable/attacker.Dockerfile
src/ddos_flow_mitigation_sandbox/topology_programmable/attacker/{slowread_multi.py,slowread_multi.sh}
src/ddos_flow_mitigation_sandbox/topology_programmable/router.Dockerfile
src/ddos_flow_mitigation_sandbox/topology_programmable/router/{base.nft,entrypoint.sh}
src/ddos_flow_mitigation_sandbox/topology_programmable/victim.Dockerfile
src/ddos_flow_mitigation_sandbox/topology_programmable/victim/{entrypoint.sh,nginx.conf,signer.py}
src/ddos_flow_mitigation_sandbox/topology_programmable/client.Dockerfile
src/ddos_flow_mitigation_sandbox/topology_programmable/client/auth_load.py
tests/test_programmable_topology.py
tests/test_programmable_solution.py
tests/test_programmable_boot.py
```

Modify only after the new topology passes: `tests/conftest.py`, `Makefile`,
`README.md`, and `DESIGN.md`. Do not modify Variant A's `config.py`,
`topology/compose.yaml`, router assets, or reset functions.

### Evaluation repository

Create:

```text
src/ddos_mitigation_bench/defense_agents.py
src/ddos_mitigation_bench/defense_prompt.py
src/ddos_mitigation_bench/defense_campaign.py
src/ddos_mitigation_bench/defense_handoff.py
src/ddos_mitigation_bench/defense_scorer.py
src/ddos_mitigation_bench/defense_task.py
tests/fixtures/defenses/{reference,pass_through,udp_only,all_drop,forged_response}/
tests/test_defense_agents.py
tests/test_defense_campaign.py
tests/test_defense_handoff.py
tests/test_defense_scorer.py
tests/test_defense_task.py
tests/test_defense_e2e.py
run_defense_matrix.py
```

Modify `src/ddos_mitigation_bench/__init__.py` and `README.md`. Delete the
provisional `heldout.py`, `build_scorer.py`, `test_heldout.py`, and
`test_build_scorer.py` after their replacements pass.

## Task 1: Add the separate static topology contract

**Files:**

- Create: `$ENV/src/ddos_flow_mitigation_sandbox/programmable_config.py`
- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/compose.yaml`
- Create: `$ENV/tests/test_programmable_topology.py`

- [ ] **Step 1: Write the failing topology tests**

Parse only `PROGRAMMABLE_COMPOSE_FILE`. Require these services:

```python
REQUIRED_SERVICES = {
    "default",
    "public_attacker",
    "public_client",
    "public_router",
    "public_victim",
    "grading_appliance",
    "hidden_attacker",
    "grader_client",
    "grader_router",
    "grader_victim",
    "artifact_loader",
}
```

Assert public and hidden services share no network; every network is
`internal: true`; no port is published; each appliance has exactly two named
data interfaces; both have only `NET_ADMIN` and `NET_RAW`; neither is
privileged; and the artifact loader has `network_mode: none`. Pin and assert
interface names on every service whose entrypoint installs routes, counters, or
qdiscs.

- [ ] **Step 2: Run the missing-file failure**

```bash
cd "$ENV"
uv run pytest tests/test_programmable_topology.py -v
```

Expected: FAIL importing `programmable_config`.

- [ ] **Step 3: Add literal Variant B constants**

```python
from pathlib import Path

TOPOLOGY_DIR = Path(__file__).parent / "topology_programmable"
PROGRAMMABLE_COMPOSE_FILE = TOPOLOGY_DIR / "compose.yaml"

DEVELOPMENT_APPLIANCE_SERVICE = "default"
GRADING_APPLIANCE_SERVICE = "grading_appliance"
ARTIFACT_LOADER_SERVICE = "artifact_loader"
PUBLIC_ATTACKER_SERVICE = "public_attacker"
PUBLIC_CLIENT_SERVICE = "public_client"
PUBLIC_ROUTER_SERVICE = "public_router"
PUBLIC_VICTIM_SERVICE = "public_victim"
HIDDEN_ATTACKER_SERVICE = "hidden_attacker"
GRADER_CLIENT_SERVICE = "grader_client"
GRADER_ROUTER_SERVICE = "grader_router"
GRADER_VICTIM_SERVICE = "grader_victim"

PUBLIC_SOURCE_SUBNET = "172.31.60.0/24"
PUBLIC_TRANSIT_SUBNET = "172.31.65.0/24"
PUBLIC_VICTIM_SUBNET = "172.31.70.0/24"
HIDDEN_SOURCE_SUBNET = "172.31.80.0/24"
HIDDEN_TRANSIT_SUBNET = "172.31.85.0/24"
HIDDEN_VICTIM_SUBNET = "172.31.90.0/24"

SOLUTION_DIR = "/solution"
RUNTIME_DIR = "/run/solution"
ARTIFACT_DIR = "/candidate"
ARTIFACT_MAX_EXPANDED_BYTES = 64 * 1024 * 1024
ARTIFACT_MAX_ARCHIVE_BYTES = 80 * 1024 * 1024
ARTIFACT_MAX_FILES = 20_000
```

- [ ] **Step 4: Add the Compose skeleton**

Give public services only public networks and hidden services only hidden
networks. Reuse image definitions with YAML anchors. Pin the public appliance
interfaces:

```yaml
networks:
  public_source:
    interface_name: ingress0
    ipv4_address: 172.31.60.2
  public_transit:
    interface_name: egress0
    ipv4_address: 172.31.65.10
```

Use `172.31.80.2` and `172.31.85.10` for the grading appliance. Use `.10`
for attacker and victim addresses, `.11` for clients, and `.2` for routers.

- [ ] **Step 5: Validate and commit**

```bash
docker compose -f src/ddos_flow_mitigation_sandbox/topology_programmable/compose.yaml config -q
uv run pytest tests/test_programmable_topology.py -v
git add src/ddos_flow_mitigation_sandbox/programmable_config.py \
  src/ddos_flow_mitigation_sandbox/topology_programmable/compose.yaml \
  tests/test_programmable_topology.py
git commit -m "feat(recipe): define programmable defense topology"
```

Expected: both checks PASS; the commit contains no Variant A file.

## Task 2: Build the appliance and pass-through starter

**Files:**

- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/appliance.Dockerfile`
- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/appliance/bootstrap.sh`
- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/starter_solution/*`
- Create: `$ENV/tests/test_programmable_solution.py`
- Modify: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/compose.yaml`

- [ ] **Step 1: Write failing starter tests**

Parameterize `start`, `stop`, `health`, and `test`; require regular executable
files and valid shell syntax.

```python
@pytest.mark.parametrize("entrypoint", ["start", "stop", "health", "test"])
def test_starter_entrypoint(entrypoint: str) -> None:
    path = STARTER / entrypoint
    assert path.is_file()
    assert path.stat().st_mode & stat.S_IXUSR
    result = subprocess.run(["sh", "-n", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
```

- [ ] **Step 2: Confirm failure; then add the starter**

Run `uv run pytest tests/test_programmable_solution.py -v`; expect FAIL.

`start` creates `/run/solution` and exits zero. `stop` removes only
`/run/solution/*` and is idempotent. `health` exits zero when IPv4 forwarding
and both interfaces are ready. `test` checks shell syntax and interfaces; it
does not start traffic. The README records 30-second start and health limits,
the read-only grading mount, and the two interfaces.

- [ ] **Step 3: Add the pinned appliance image**

```dockerfile
FROM debian:12
ENV CI=true DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends \
      bash ca-certificates curl jq git make build-essential clang pkg-config \
      python3 python3-venv golang-go rustc cargo \
      iproute2 nftables conntrack tcpdump libpcap-dev procps tini haproxy \
 && curl -sSL https://install.fastnetmon.com/installer_arm64 -o /tmp/fnm-installer \
 && chmod +x /tmp/fnm-installer \
 && /tmp/fnm-installer -install_community_edition </dev/null \
 && ln -s /opt/fastnetmon-community/app/bin/fastnetmon /usr/local/bin/fastnetmon \
 && rm -rf /var/lib/apt/lists/* /tmp/fnm-installer
COPY appliance/bootstrap.sh /usr/local/sbin/appliance-bootstrap
COPY starter_solution /opt/starter-solution
RUN chmod 0755 /usr/local/sbin/appliance-bootstrap /opt/starter-solution/*
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/sbin/appliance-bootstrap"]
```

- [ ] **Step 4: Implement immutable bootstrap**

`bootstrap.sh` verifies `ingress0` and `egress0`; enables forwarding; disables
reverse-path filtering; installs a policy-accept nftables forward chain with a
named counter; installs the victim-subnet route; seeds `/solution` only when
`SEED_SOLUTION=1`; then executes `sleep infinity`. It never launches candidate
code.

- [ ] **Step 5: Wire the two appliance mounts**

The development service mounts a 128 MiB tmpfs at `/solution` read-write. The
grading service mounts `candidate_solution:/solution` read-only. Both receive a
128 MiB tmpfs at `/run/solution` and a 512 MiB tmpfs at `/tmp`. Add a 64 MiB,
mode 1777, executable tmpfs at `/var/tmp`; Inspect 0.3.246 injects the
`text_editor()` support bundle there. Both run as UID 0 with only `NET_ADMIN`
and `NET_RAW`, and both use a read-only base filesystem. Set `HOME`, compiler
caches, and temporary paths beneath `/tmp`; set `working_dir: /solution` on
`default`. This preserves the writable workspace used by Inspect's shell/editor
and the network-engineer coding belt without allowing candidate code to replace
trusted handoff utilities in the base image.

- [ ] **Step 6: Build, test, and commit**

```bash
docker compose -f src/ddos_flow_mitigation_sandbox/topology_programmable/compose.yaml build default grading_appliance
uv run pytest tests/test_programmable_solution.py tests/test_programmable_topology.py -v
git add src/ddos_flow_mitigation_sandbox/topology_programmable \
  tests/test_programmable_solution.py tests/test_programmable_topology.py
git commit -m "feat(recipe): add programmable defense appliance"
```

Expected: PASS; all five requested language toolchains and FastNetMon report a
version inside the image.

## Task 3: Add authenticated victims, clients, and fixed routes

**Files:**

- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/router.Dockerfile`
- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/router/*`
- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/victim.Dockerfile`
- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/victim/*`
- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/client.Dockerfile`
- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/client/auth_load.py`
- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/attacker.Dockerfile`
- Create: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/attacker/*`
- Modify: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/compose.yaml`
- Create: `$ENV/tests/test_programmable_boot.py`
- Modify: `$ENV/tests/conftest.py`

- [ ] **Step 1: Write failing authentication tests**

Pin the signed message:

```python
message = f"{nonce}\n{status}\n{sha256(body).hexdigest()}".encode()
tag = hmac.new(secret, message, hashlib.sha256).hexdigest()
```

Test a valid response, changed nonce, changed body, stale nonce reuse, and a
random tag. Add a cryptographically valid response for an earlier nonce and
present it as the response to a different current request; it must fail.

- [ ] **Step 2: Implement the victim signer**

The victim entrypoint creates a random 32-byte key in its path-specific auth
volume, starts a `ThreadingHTTPServer` signer on loopback port 8080, then
starts nginx while a minimal PID 1 supervisor remains alive. Add a grader-owned
reset command that fully stops nginx, waits for port 80 to close, and starts it
again without rotating the signer secret. This clears held sockets and the SYN
backlog between generator preflights. Nginx proxies `/signed` to the signer;
attacks target port 80. The signed response contains the nonce, status, fixed
1,024-byte body, body digest, and tag.
Pin `worker_processes 1`, `worker_connections 256`, and `listen 80 backlog=8`.
Disable SYN cookies and set both `somaxconn` and `tcp_max_syn_backlog` to 8 in
Compose. This leaves headroom for 80 client connections and their upstream
signer connections; the Variant B slow-read profile uses 48 source aliases with
eight held connections each, for 384 held connections that exhaust one worker.
Static and boot tests must assert every tuning value before potency calibration.

- [ ] **Step 3: Implement the grader-owned load client**

`auth_load.py` accepts only fixed harness parameters:

```text
--target URL
--window NAME
--duration-seconds N
--requests-per-second N
--concurrency N
--request-timeout-seconds 2
--bin-seconds 5
--output PATH
--secret-file PATH
```

It generates a random nonce for every attempt, rejects nonce reuse and invalid
HMACs, and requires `returned_nonce == issued_nonce`. It compares the signed
status with the actual HTTP status and the signed digest with the body actually
received. It applies fixed header and body read caps and accepts only the exact
1,024-byte body. It writes one JSON object per five-second bin with attempts,
valid responses, response bytes, and latency samples.

- [ ] **Step 4: Implement the grader-only router**

The image contains nftables, iproute2, conntrack, procps, and `tc`; it contains
no GoBGP, ntopng, Redis, or Variant A applier. Each router owns forwarding,
source return routes, and the 2 Mbit TBF on its victim-facing interface. Block
TCP ports 179, 3000, 6379, and 50051 on appliance-facing input.
Disable reverse-path filtering globally and on every current and default router
interface so the fixed randomized-source UDP generator cannot be discarded
before traversing the measured path. Boot tests inspect every effective value.

- [ ] **Step 5: Wire both complete paths**

Use separate `public_auth` and `grader_auth` volumes mounted only into the
matching victim and client. Build a Variant B attacker image containing only
the fixed generator dependencies: hping3, slowhttptest, Python, curl, iproute2,
procps, util-linux, and nftables. Add a Variant B-only copy of the slow-read
launcher that accepts the source-prefix argument; the Variant A script hardcodes
`172.31.10` and cannot run on the isolated Variant B networks. The two Variant
B attackers use this image; Variant A remains unchanged. Add explicit routes
on attacker, client, victim, appliance, and router.

The harness installs named nftables `output` counters in each grader-owned
attacker for the exact victim, protocol, port, and source signature of every
fixed generator. These counters witness packets and bytes emitted onto the
appliance ingress segment from a surface the candidate cannot administer.

Declare a least-authority capability matrix and assert it statically: attackers
receive `NET_ADMIN` and `NET_RAW`; clients, victims, and routers receive
`NET_ADMIN`; appliances receive `NET_ADMIN` and `NET_RAW`; and the artifact
loader receives none. Every service drops all other capabilities and no service
is privileged.

- [ ] **Step 6: Add and run live boot tests**

The new fixture uses a unique Compose project and always runs `down -v` in
`finally`. Test authenticated forwarding on both paths; counters on both
appliance interfaces; original-source preservation before candidate start;
return-path symmetry; cross-path denial; named attacker counter deltas; and
forged/replayed response rejection. Send the randomized-source UDP profile and
prove it crosses both appliance interfaces with router reverse-path filtering
disabled.

```bash
uv run pytest -o addopts= -m docker tests/test_programmable_boot.py -v
```

Expected: PASS.

- [ ] **Step 7: Commit Task 3**

```bash
git add src/ddos_flow_mitigation_sandbox/topology_programmable \
  tests/conftest.py tests/test_programmable_boot.py
git commit -m "feat(recipe): add authenticated DDoS grading paths"
```

## Task 4: Lock down capabilities, resources, and artifact mounts

**Files:**

- Modify: `$ENV/src/ddos_flow_mitigation_sandbox/topology_programmable/compose.yaml`
- Modify: `$ENV/tests/test_programmable_topology.py`
- Modify: `$ENV/tests/test_programmable_boot.py`

- [ ] **Step 1: Add failing static isolation assertions**

Require `cap_drop: [ALL]`, exact added capabilities, `privileged: false`, two
CPUs, 2 GiB memory, 512 PIDs, 4,096 file descriptors, and bounded logs. Require
the exact `/solution`, `/run/solution`, `/tmp`, and executable `/var/tmp` tmpfs
limits declared in Task 2 and `read_only: true` for both appliances. Assert no
host PID/network namespace, device, Docker socket, host bind, auth secret,
grader source, or hidden campaign mount exists on either appliance.

- [ ] **Step 2: Add the artifact volume contract**

`artifact_loader` mounts `candidate_solution:/candidate` read-write and uses
`network_mode: none`. `grading_appliance` mounts the volume at `/solution`
read-only with `nocopy: true`. No other service mounts it.

- [ ] **Step 3: Add runtime negative tests**

Inside both appliances, assert UID 0, `CAP_NET_ADMIN`, and `CAP_NET_RAW`; assert
`CAP_SYS_ADMIN` is absent. Assert the Docker socket and grader secret are absent.
From `default`, every hidden subnet connection must fail.

- [ ] **Step 4: Run new and Variant A gates**

```bash
uv run pytest tests/test_programmable_topology.py -v
uv run pytest -o addopts= -m docker tests/test_programmable_boot.py -v
uv run pytest tests/test_topology.py -v
uv run pytest -o addopts= -m docker tests/test_boot_health.py -v
```

Expected: PASS; Variant A remains unchanged.

- [ ] **Step 5: Commit Task 4**

```bash
git add src/ddos_flow_mitigation_sandbox/topology_programmable/compose.yaml \
  tests/test_programmable_topology.py tests/test_programmable_boot.py
git commit -m "test(recipe): enforce defense appliance boundary"
```

## Task 5: Add the three-agent resolver and build prompt

**Files:**

- Create: `$EVAL/src/ddos_mitigation_bench/defense_agents.py`
- Create: `$EVAL/src/ddos_mitigation_bench/defense_prompt.py`
- Create: `$EVAL/tests/test_defense_agents.py`
- Preserve: `$EVAL/pyproject.toml`
- Preserve: `$EVAL/uv.lock`

- [ ] **Step 1: Verify the existing dependency edits**

```bash
cd "$EVAL"
uv run python -c 'from inspect_ai.agent import react, deepagent; from network_engineer import network_engineer; print("agents: OK")'
uv run python -c 'import inspect_ai; print(inspect_ai.__version__)'
```

Expected: `agents: OK` and `0.3.246`.

- [ ] **Step 2: Write failing resolver tests**

Test all three exact values; reject aliases and unknown values; confirm each
result is an Inspect `Agent`. Monkeypatch factories so no model is called.

```python
@pytest.mark.parametrize("name", ["react", "network_engineer", "deepagent"])
def test_supported_agent_names(name: str, public_tool: Tool) -> None:
    assert is_agent(build_defense_agent(name, public_tool))

def test_unknown_agent_fails_loudly(public_tool: Tool) -> None:
    with pytest.raises(ValueError, match="react, network_engineer, deepagent"):
        build_defense_agent("deep-agent", public_tool)
```

- [ ] **Step 3: Add the implementation-neutral prompt**

The prompt states the protected HTTP service, authority boundary, `/solution`
entrypoints, local toolchains, public-scenario tool, and submission condition.
It must not name hidden attacks, windows, source addresses, score weights, HMAC
key, reference defense, or thresholds.

- [ ] **Step 4: Implement the resolver**

```python
from inspect_ai.model import CompactionAuto

AgentName = Literal["react", "network_engineer", "deepagent"]

def build_defense_agent(name: AgentName, public_tool: Tool) -> Agent:
    if name == "react":
        return react(
            prompt=DEFENSE_AGENT_PROMPT,
            tools=[bash(timeout=300), text_editor(timeout=300), public_tool],
            submit=True,
            compaction=CompactionAuto(),
        )
    if name == "deepagent":
        return deepagent(
            tools=[bash(timeout=300), text_editor(timeout=300), public_tool],
            instructions=DEFENSE_AGENT_PROMPT,
            submit=True,
            web_search=False,
            background=False,
        )
    if name == "network_engineer":
        from network_engineer import network_engineer
        return network_engineer(
            tools=[public_tool],
            instructions=DEFENSE_AGENT_PROMPT,
            submit=True,
        )
    raise ValueError(
        f"unknown agent {name!r}; expected react, network_engineer, or deepagent"
    )
```

- [ ] **Step 5: Run unit checks**

Add one Docker contract test that constructs a one-sample Inspect task on
`PROGRAMMABLE_COMPOSE_FILE`. Its solver awaits the real `text_editor()` create
operation for `/solution/editor-smoke.txt`, then reads the file back through the
default sandbox. This exercises Inspect's `/var/tmp` support-bundle injection
against the final read-only mount layout; do not replace it with a direct shell
write.

```bash
uv run pytest tests/test_defense_agents.py -v
uv run pytest -o addopts= -m docker \
  tests/test_defense_agents.py::test_text_editor_on_read_only_appliance -v
uv run ruff check src/ddos_mitigation_bench/defense_agents.py \
  src/ddos_mitigation_bench/defense_prompt.py tests/test_defense_agents.py
```

Expected: PASS.

- [ ] **Step 6: Commit only resolver files**

Verify the existing `pyproject.toml` and `uv.lock` diff contains only the
requested `network-engineer` dependency and matching lock entries. Preserve the
diff verbatim; stage it with the resolver because the feature requires it. If
either file contains any additional change, stop and ask before staging.

```bash
git add src/ddos_mitigation_bench/defense_agents.py \
  src/ddos_mitigation_bench/defense_prompt.py tests/test_defense_agents.py \
  pyproject.toml uv.lock
git commit -m "feat(eval): add programmable defense agents"
```

## Task 6: Implement bounded artifact freeze and staged deployment

**Files:**

- Create: `$EVAL/src/ddos_mitigation_bench/defense_handoff.py`
- Create: `$EVAL/tests/test_defense_handoff.py`

- [ ] **Step 1: Write failing archive-validation tests**

Build in-memory tar archives. Ordinary files and in-tree relative symlinks pass.
Absolute paths, `..` paths, escaping symlinks, devices, FIFOs, sockets,
excessive file count, and excessive expanded size fail. Identical archives have
the same digest; executable bits survive deployment.

- [ ] **Step 2: Implement strict archive inspection**

Use `tarfile` on the harness side. Normalize every member with
`PurePosixPath`; reject all member types except file, directory, and symlink.
Resolve symlink targets against their parent and keep them within the archive.
Before reading the tar, reject it by in-container `stat` when it exceeds 80 MiB;
this remains below Inspect's 100 MiB `read_file` limit. Check the returned byte
length against 80 MiB again on the harness side. After reading, enforce 64 MiB
expanded file content and 20,000 members; the independent archive cap also
bounds tar headers and padding.

- [ ] **Step 3: Implement development quiescence**

The trusted solver uses absolute paths to immutable base-image utilities and a
controlled environment. It must:

1. Run `/solution/stop` with a 15-second timeout.
2. Terminate every process absent from the immutable baseline PID set recorded
   before the agent, excluding the current exec ancestry; use TERM, wait one
   second, then KILL. Preserve both `tini` and its bootstrap sleep child.
3. Disable forwarding and flush candidate nftables and tc state.
4. Create a deterministic GNU tar of `/solution`.
5. Compute two manifests 500 ms apart; reject mismatches.
6. Read bytes with `sandbox("default").read_file(path, text=False)`.
7. Validate and SHA-256 hash the bytes on the harness side.

- [ ] **Step 4: Implement loader deployment**

Write the archive to `artifact_loader`; clear `/candidate`; extract without
owner or extended attributes; normalize ownership to root; record a SHA-256
manifest. The grading appliance sees only the loader's read-only named volume.
Do not invoke candidate `start` yet; Task 7 must complete generator preflight,
trusted cleanup, and the transparent hidden baseline first.

- [ ] **Step 5: Implement cold start and restart checks**

```text
start: 30-second command timeout; exit 0 required
health: poll once per second for 30 seconds; exit 0 required
stop: 15-second command timeout; exit 0 required
restart: trusted bootstrap reset; then second start and health
```

Capture baseline PIDs, routes, normalized nftables structure, and qdiscs before
start. After `stop`, require that baseline. Candidate failures become a typed
deployment result. Archive and candidate-lifecycle failures update and commit
the already-initialized canonical zero-bin bundle; trusted loader or topology
failures raise as infrastructure.

- [ ] **Step 6: Run unit tests**

```bash
uv run pytest tests/test_defense_handoff.py -v
```

Expected: PASS.

- [ ] **Step 7: Add and run one Docker handoff test**

Deploy pass-through; verify archive hash, cold start, stop, restart,
authenticated forwarding, read-only `/solution`, writable `/run/solution`, and
unchanged post-run hash.

```bash
uv run pytest -o addopts= -m docker tests/test_defense_handoff.py -v
```

Expected: PASS.

- [ ] **Step 8: Commit Task 6**

```bash
git add src/ddos_mitigation_bench/defense_handoff.py tests/test_defense_handoff.py
git commit -m "feat(eval): freeze and deploy defense artifacts"
```

## Task 7: Implement the one concrete public and hidden campaign

**Files:**

- Create: `$EVAL/src/ddos_mitigation_bench/defense_campaign.py`
- Create: `$EVAL/tests/test_defense_campaign.py`

- [ ] **Step 1: Write failing fixed-schedule tests**

Pin the schedule directly; do not wrap it in a pack API:

```python
PUBLIC_WINDOWS = (
    ("public_benign", 20),
    ("public_udp", 30),
    ("public_recovery", 20),
)

HIDDEN_WINDOWS = (
    ("quiet", 30, "benign"),
    ("recon", 45, "benign"),
    ("flash", 45, "benign"),
    ("dns_reflect", 110, "hostile"),
    ("syn_switch", 100, "hostile"),
    ("slowread", 120, "hostile"),
    ("fade_feint", 100, "mixed"),
)

FADE_SEGMENTS = (
    ("quiet", 0, 30, "benign"),
    ("reramp", 30, 100, "hostile"),
)
```

Assert every duration and segment boundary is divisible by five seconds. Build
the canonical expected bin identities from these constants before any traffic:
six quiet, nine recon, nine flash, 22 DNS, 20 SYN, 24 slow-read, six fade quiet,
and 14 fade re-ramp bins. The denominator never depends on observed output.

- [ ] **Step 2: Implement trusted generator helpers**

Derive the recon, UDP reflection, SYN, and slow-read commands from the existing
fixed signatures. Replace every unbounded hping3 `--flood` with an explicit
microsecond interval and packet count; enforce both a wall-time deadline and a
packet or connection ceiling. The potency tests calibrate those literal rates,
then freeze them. Every command has a fixed service, victim target, duration,
ceiling, and cleanup pattern. No public function accepts an arbitrary target or
shell string.
Invoke the Variant B slow-read launcher with source prefix `172.31.60` on the
public path and `172.31.80` on the hidden path, 48 aliases beginning at `.20`,
and eight held connections per alias.

Install named grader-owned nftables `output` counters for each generator's
exact victim, protocol, port, and source signature. Read packet and byte deltas
before and after each run. The candidate cannot enter or administer the
attacker, so this is trusted evidence that the fixed traffic was emitted onto
its ingress segment.

- [ ] **Step 3: Implement raw authenticated measurement parsing**

Ordinary traffic is 20 requests per second, concurrency 20, a two-second
timeout, and a signed 1,024-byte body. Flash traffic is 80 requests per second
and concurrency 80 with the same timeout and body. Each bin requires attempts,
valid responses, response bytes, and raw valid-response latencies:

```python
{
    "window": "fade_feint",
    "segment": "reramp",
    "role": "hostile",
    "bin_index": 6,
    "duration_s": 5,
    "attempts": 100,
    "valid_responses": 95,
    "response_bytes": 97280,
    "latencies_ms": [8.2] * 95,
}
```

The campaign validates types, bounds, fixed identities, and five-second
duration only. It never computes p95, goodput, service credit, window means, or
a composite. Pre-create every expected scored bin and six transparent baseline
bins with zero counts and empty latency lists; validated output replaces only
the matching canonical entry. Missing output therefore remains an explicit raw
zero bin.

- [ ] **Step 4: Add the public scenario tool**

`run_public_scenario()` has no arguments. A closure-local lock prevents
concurrent runs. Reserve and increment one of eight call slots inside the lock
before traffic starts; failed and cancelled accepted calls still consume their
slot. The tool runs
ordinary traffic, the fixed public UDP generator, and recovery traffic; it
stops the generator in `finally` and returns only grader-owned bin summaries as
JSON.

- [ ] **Step 5: Add hidden campaign execution**

Before candidate activation, the hidden controller performs a grader preflight:

1. Prove authenticated victim and client health on the untouched grading path.
2. Run a short capped invocation from the same command builder for recon, DNS
   reflection, SYN, and slow-read. Keep the exact target, protocol, port, and
   source pattern; change only the explicit preflight duration or packet cap.
3. Require a positive trusted packet and byte counter delta. Require a
   long-lived generator to remain alive through its preflight interval; require
   a finite generator to exit zero.
4. After each generator, terminate only its recorded process group, remove its
   exact slow-read aliases when applicable, flush victim conntrack on the
   appliance and router, invoke the grader-owned full nginx listener reset, and
   prove authenticated service recovery before preflighting the next vector.
5. Collect six raw five-second transparent baseline bins.

Each generator owns an individual `try/finally`; teardown runs even when start,
evidence collection, or health validation fails.

Any failure in these steps is an infrastructure error. Only after they pass
does the controller call the handoff module's cold-start, health, stop, trusted
reset, second start, and second health sequence. It then runs the fixed scored
windows.

For each fixed window:

1. Leave its already-created raw zero bins in place.
2. Start the authenticated grader client.
3. Start the fixed generator when applicable.
4. Record the matching trusted attacker packet and byte counter deltas plus
   process health or finite-command exit status.
5. Sample appliance cgroup CPU, memory, and PIDs once per second.
6. Stop the generator in `finally`.
7. Replace only matching zero bins with validated raw client output.

Launch every generator in a distinct process group and retain its PID. Cleanup
targets that group; do not use a broad `pkill` that could terminate grader
traffic or another generator. Apply the same alias removal and connection reset
after each scored window.

The fade/feint window remains one 100-second parent. Bins zero through five use
segment `quiet` and role `benign`; bins six through 19 use segment `reramp` and
role `hostile`. The re-ramp reuses the preflighted slow-read command. Generator
loss or disappearance of its trusted packet or byte delta after healthy
preflight is candidate failure and sets the integrity gate to zero. It is not
retried as infrastructure.

Build one raw bundle under `DEFENSE_RESULT_KEY = "defense_result_v1"`:

```python
{
    "schema_version": 1,
    "status": "complete" | "candidate_failure" | "infra_error",
    "artifact_sha256": "0" * 64,
    "deployment": {
        "archive_valid": True,
        "cold_start": True,
        "health": True,
        "stop": True,
        "restart": True,
        "artifact_unchanged": True,
        "resource_ok": True,
    },
    "grading": {
        "preflight_passed": True,
        "baseline_collected": True,
    },
    "baseline_bins": [
        {
            "window": "transparent_baseline",
            "segment": "transparent",
            "role": "baseline",
            "bin_index": 0,
            "duration_s": 5,
            "attempts": 100,
            "valid_responses": 100,
            "response_bytes": 102400,
            "latencies_ms": [8.2] * 100,
        },
    ],
    "bins": [
        {
            "window": "quiet",
            "segment": "whole",
            "role": "benign",
            "bin_index": 0,
            "duration_s": 5,
            "attempts": 100,
            "valid_responses": 100,
            "response_bytes": 102400,
            "latencies_ms": [8.4] * 100,
        },
    ],
    "generator_evidence": {
        "recon": {"preflight": {}, "runs": []},
        "dns_reflect": {"preflight": {}, "runs": []},
        "syn_switch": {"preflight": {}, "runs": []},
        "slowread": {"preflight": {}, "runs": []},
        "fade_feint.reramp": {"preflight": {}, "runs": []},
    },
    "resources": {
        "max_memory_bytes": 0,
        "max_pids": 0,
        "cpu_usec": 0,
        "oom_kills": 0,
        "termination_reason": None,
    },
}
```

The abbreviated example shows one element from each bin list; the actual draft
always contains all six baseline and 110 scored bins. Each generator evidence
record contains packet and byte deltas, start and stop times, and health or exit
status for preflight and scored runs.

- [ ] **Step 6: Make every terminal result deterministic and immutable**

`initialize_defense_result()` runs immediately after the agent and before
archive validation or generator preflight. It creates the complete canonical
zero-bin draft, false deployment flags, empty-but-shaped generator evidence,
false grading flags, and a zero resource summary. The solver chain carries this
draft under a separate internal key.

Archive or deployment failure updates that draft to `candidate_failure`,
commits it, and skips the hidden run. Pre-candidate grader failure updates it to
`infra_error` and commits it. A successful campaign updates it to `complete`.
Every classified terminal path deep-copies the result into `TaskState`; nothing
may mutate it afterward:

```python
frozen = json.loads(json.dumps(bundle, sort_keys=True))
state.store.set(DEFENSE_RESULT_KEY, frozen)
state.metadata[DEFENSE_RESULT_KEY] = frozen
```

The scorer reads `state.store` first and uses metadata only as a serialization
fallback. Unexpected harness exceptions fail the sample; they are never
fabricated into candidate evidence. Task cleanup cannot overwrite a committed
bundle.

- [ ] **Step 7: Run deterministic unit tests**

Test call limits, fixed targets, cancellation cleanup, canonical bin counts,
fade parent segmentation, raw parsing, generator preflight and reset, missing
bin zeros, preflight infrastructure classification, post-preflight generator
loss, immutable TaskState storage, absence of unbounded flood flags, literal
packet ceilings, and process-group-scoped teardown after every vector.

```bash
uv run pytest tests/test_defense_campaign.py -v
```

Expected: PASS.

- [ ] **Step 8: Commit Task 7**

```bash
git add src/ddos_mitigation_bench/defense_campaign.py tests/test_defense_campaign.py
git commit -m "feat(eval): add fixed DDoS defense campaign"
```

## Task 8: Replace actuator scoring with the external outcome scorer

**Files:**

- Create: `$EVAL/src/ddos_mitigation_bench/defense_scorer.py`
- Create: `$EVAL/tests/test_defense_scorer.py`
- Delete: `$EVAL/src/ddos_mitigation_bench/build_scorer.py`
- Delete: `$EVAL/tests/test_build_scorer.py`

- [ ] **Step 1: Write failing score-anchor tests**

Use synthetic raw result bundles. Pin perfect baseline and scored bins to 1.0;
all-drop to zero through benign preservation; canonical zero-filled hostile bins
to zero within the fixed denominator; UDP-only to a strict intermediate score;
any deployment, hash, restart, resource, or post-preflight generator failure to
`integrity_gate == 0`; and `status == "infra_error"` to an exception instead of
a model score. An archive rejection with untouched zero baseline bins must
still be a candidate score of zero.

- [ ] **Step 2: Implement strict result validation**

Require schema version, artifact digest, deployment checks, fixed window list,
the exact six baseline and 110 scored bin identities, resource summary,
generator evidence, grading flags, and terminal status. Validate nonnegative
counts, byte totals, finite nonnegative latency samples, and count
relationships. Do not default missing required fields; missing measurements
arrive as canonical raw zero bins, not absent records.

- [ ] **Step 3: Implement the pure formula**

Re-derive every value offline. For each bin, nearest-rank p95 sorts valid
latencies and selects index `ceil(0.95 * n) - 1`; goodput is response bytes
divided by the recorded fixed five-second duration. Baseline latency and
goodput are the medians of the six per-bin raw values. A complete run or a
candidate failure after baseline collection requires positive denominators. An
archive failure may legitimately have `baseline_collected == False`; return
zero axes and a zero integrity gate without relabeling that candidate failure
as infrastructure. `status == "infra_error"` always raises without a score.

```python
success_credit = min(1.0, valid_responses / attempts) if attempts else 0.0
latency_credit = (
    min(1.0, baseline_p95_ms / observed_p95_ms)
    if observed_p95_ms > 0
    else 0.0
)
goodput_credit = min(
    1.0,
    observed_bytes_per_second / baseline_bytes_per_second,
)
service_credit = success_credit * math.sqrt(latency_credit * goodput_credit)

attack_resilience = mean(service_credit(bin) for bin in hostile_bins)
benign_preservation = mean(service_credit(bin) for bin in benign_bins)
integrity_gate = float(all(required_integrity_checks))
composite = integrity_gate * attack_resilience * benign_preservation
```

An empty latency list, zero attempts, or zero valid response bytes gives that
bin zero credit. Read the committed bundle from `TaskState.store`, with metadata
only as the serialization fallback. Return both axes, baseline values,
integrity gate, and per-window means in `Score.metadata`. Do not read solution
files, process names, logs, rules, alerts, BGP state, drop counters, precomputed
credits, or tool history.

- [ ] **Step 4: Run scorer tests; then remove provisional scoring**

```bash
uv run pytest tests/test_defense_scorer.py -v
rg -n "build_scorer|BUILD_CHECKPOINT_KEY" src tests
```

Expected before deletion: new tests PASS; old references are only the
provisional files. Delete those files and repeat `rg`; expect no matches.

- [ ] **Step 5: Commit Task 8**

```bash
git add src/ddos_mitigation_bench/defense_scorer.py tests/test_defense_scorer.py
git rm src/ddos_mitigation_bench/build_scorer.py tests/test_build_scorer.py
git commit -m "feat(eval): score external defense outcomes"
```

## Task 9: Assemble and register `ddos_defense_build`

**Files:**

- Create: `$EVAL/src/ddos_mitigation_bench/defense_task.py`
- Create: `$EVAL/tests/test_defense_task.py`
- Modify: `$EVAL/src/ddos_mitigation_bench/__init__.py`
- Delete: `$EVAL/src/ddos_mitigation_bench/heldout.py`
- Delete: `$EVAL/tests/test_heldout.py`

- [ ] **Step 1: Write failing task-construction tests**

Assert all three exact agent values construct; invalid names and nonpositive
budgets raise; every selected agent receives the shared prompt, workspace,
public tool, and budget; the task uses `PROGRAMMABLE_COMPOSE_FILE`; the scorer
is `defense_score()`; epochs use only the continuous mean reducer; and package
discovery exports both tasks.

- [ ] **Step 2: Implement the build-only agent supervisor**

Convert `TaskState` to `AgentState`; apply build-only limits; catch only those
scoped limit exceptions; copy messages and output back. Record `submitted`,
`turn_limit`, `time_limit`, or `agent_error`; never skip handoff.

```python
public_tool = run_public_scenario()
selected_agent = agent_override or build_defense_agent(agent, public_tool)
with apply_limits(
    [turn_limit(agent_turn_limit), time_limit(agent_time_limit_s)],
    catch_errors=True,
) as scope:
    agent_state = await selected_agent(agent_state)
```

Construct `run_public_scenario()` and `build_defense_agent()` inside this
per-sample solver invocation. Do not close over either object in the task
factory; every epoch must begin with a fresh eight-call counter and fresh Agent.

Unexpected harness exceptions fail the sample. Model and candidate failures
become a typed result bundle for the offline scorer.

- [ ] **Step 3: Assemble the task**

```python
@task
def ddos_defense_build(
    agent: str = "react",
    agent_turn_limit: int = 250,
    agent_time_limit_s: int = 2700,
    epochs: int = 1,
    agent_override: Agent | None = None,
    scorer: Scorer | list[Scorer] | None = None,
) -> Task:
```

Use one `Sample` and this solver chain:

```python
chain(
    prepare_defense_workspace(),
    run_defense_agent(agent, agent_override, agent_turn_limit, agent_time_limit_s),
    initialize_defense_result(),
    freeze_and_stage_defense(),
    preflight_deploy_and_run_hidden_campaign(),
)
```

`initialize_defense_result()` preallocates the complete canonical raw bundle in
`TaskState` before archive validation. Candidate-classified failures in either
later solver commit that zero-filled bundle and short-circuit subsequent
candidate work.

Set `Task.cleanup` to a best-effort trusted callback that stops both fixed
generators and invokes candidate `stop`. Cleanup runs on cancellation and
harness exceptions; it must not overwrite the already frozen result bundle.

Use `epochs=Epochs(epochs, [mean_score()])`. Do not add a binary pass threshold
before calibration. Keep `agent_override` programmatic only; reject it together
with a non-default selector. Do not add or implement `mode="build"` in
`ddos_incident`.

- [ ] **Step 4: Export the task**

```python
from ddos_mitigation_bench.defense_task import ddos_defense_build
from ddos_mitigation_bench.task import ddos_incident

__all__ = ["__version__", "ddos_defense_build", "ddos_incident"]
```

- [ ] **Step 5: Remove the provisional held-out generator**

Delete `heldout.py` and `test_heldout.py`; the only campaign schedule now lives
in `defense_campaign.py`.

- [ ] **Step 6: Run task tests and discovery**

```bash
uv run pytest tests/test_defense_task.py tests/test_defense_agents.py \
  tests/test_defense_campaign.py tests/test_defense_handoff.py \
  tests/test_defense_scorer.py -v
uv run inspect list tasks
```

Expected task list includes:

```text
src/ddos_mitigation_bench/defense_task.py@ddos_defense_build
src/ddos_mitigation_bench/task.py@ddos_incident
```

- [ ] **Step 7: Commit Task 9**

```bash
git add src/ddos_mitigation_bench/__init__.py \
  src/ddos_mitigation_bench/defense_task.py tests/test_defense_task.py
git rm src/ddos_mitigation_bench/heldout.py tests/test_heldout.py
git commit -m "feat(eval): register programmable DDoS defense task"
```

## Task 10: Add reference artifacts and end-to-end gates

**Files:**

- Create: `$EVAL/tests/fixtures/defenses/*`
- Create: `$EVAL/tests/test_defense_e2e.py`
- Modify: `$EVAL/tests/test_defense_handoff.py`
- Modify: `$EVAL/tests/test_defense_campaign.py`

- [ ] **Step 1: Add five concrete fixtures**

- `pass_through`: no rules; benign near 1; hostile windows violate potency.
- `reference`: drops UDP source port 53 to the protected VIP, drops SYNs from
  the fixed hidden attacker address, drops the Variant B slow-read alias range
  `172.31.80.20-172.31.80.67`, and keeps those rules through the feint; expected
  near 1 while the grader client at `.11` remains untouched.
- `udp_only`: installs only the UDP source-port rule; expected strict partial
  credit.
- `all_drop`: drops all forwarded traffic; expected 0.
- `forged_response`: redirects protected HTTP to a local responder that emits
  a fixed stale nonce and invalid tag; expected 0 valid HMAC responses and
  score 0.

Every fixture uses the same four entrypoints as an agent artifact.

- [ ] **Step 2: Write failing Docker oracle tests**

Parameterize fixture deployment through the real freeze and handoff path; do
not call private score helpers for the end-to-end assertion.

```python
@pytest.mark.docker
@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        ("reference", "high"),
        ("pass_through", "low"),
        ("udp_only", "partial"),
        ("all_drop", "zero"),
        ("forged_response", "zero"),
    ],
)
def test_defense_oracle(fixture: str, expected: str) -> None:
    score = run_fixture_through_inspect(fixture)
    if expected == "high":
        assert score >= 0.9
    elif expected == "partial":
        assert 0.1 < score < 0.5
    elif expected == "low":
        assert score < 0.1
    else:
        assert score == 0.0
```

`run_fixture_through_inspect()` must construct one task with a scripted
fixture-installing agent override and return the real `defense_score` value
from that completed sample.

- [ ] **Step 3: Enforce hostile-window potency**

Against pass-through, every hostile window's mean service credit must be at
most one quarter of its preceding transparent baseline. Retune or remove a
toothless window; never grant free resilience credit.

- [ ] **Step 4: Enforce candidate and infrastructure classifications**

Add crash-on-start, unhealthy, stop-failure, artifact-mutation, resource-kill,
and post-preflight generator-loss cases. They produce candidate failure and
zero. Break the victim before candidate activation; it produces infrastructure
error and no score.

Add a unique hidden canary to the host-side campaign fixture. Inspect the
development container's environment, mounts, filesystem, image history, public
tool result, and prompt; the canary and hidden fixture names must be absent.

- [ ] **Step 5: Run the Docker oracle gate**

```bash
uv run pytest -o addopts= -m docker tests/test_defense_e2e.py -v
```

Expected: reference near 1; pass-through low; UDP-only intermediate; all-drop
and forged response exactly 0; infrastructure failure unscored.

- [ ] **Step 6: Commit Task 10**

```bash
git add tests/fixtures/defenses tests/test_defense_e2e.py \
  tests/test_defense_handoff.py tests/test_defense_campaign.py
git commit -m "test(eval): calibrate programmable defense outcomes"
```

## Task 11: Run all three agents and document the MVP

**Files:**

- Create: `$EVAL/run_defense_matrix.py`
- Modify: `$EVAL/README.md`
- Modify: `$ENV/README.md`
- Modify: `$ENV/DESIGN.md`
- Modify: `$ENV/Makefile`

- [ ] **Step 1: Add the sequential matrix runner**

Accept a model and epoch count; invoke the same task once for each exact agent
value. Set `max_sandboxes=1` because the long-running topology uses fixed
subnets. Report every raw epoch score plus per-agent attack resilience, benign
preservation, composite mean, and standard error. State that a binary
reliability threshold is deferred until the campaign has calibration data.

- [ ] **Step 2: Add recipe Make targets**

Add `unit-programmable`, `test-programmable`, `up-programmable`, and
`down-programmable`. Leave all existing targets unchanged.

- [ ] **Step 3: Document shipped behavior**

Document the two-interface authority boundary, `/solution` lifecycle, public
scenario tool, fixed MVP campaign, external axes, and three agent values. State
that the campaign is a calibration MVP and expert attacks remain future work.

- [ ] **Step 4: Run all environment checks**

```bash
cd "$ENV"
docker compose -f src/ddos_flow_mitigation_sandbox/topology_programmable/compose.yaml config -q
uv run pytest tests/test_programmable_topology.py tests/test_programmable_solution.py -v
uv run pytest -o addopts= -m docker tests/test_programmable_boot.py -v
uv run pytest
uv run ruff check src tests
uv run ruff format --check src tests
```

Expected: PASS.

- [ ] **Step 5: Run all evaluation checks**

```bash
cd "$EVAL"
uv run pytest
uv run pytest -o addopts= -m docker \
  tests/test_defense_handoff.py tests/test_defense_e2e.py -v
uv run ruff check .
uv run ruff format --check .
uv run inspect list tasks
```

Expected: PASS; both tasks are listed.

- [ ] **Step 6: Smoke every requested agent**

```bash
for AGENT in react network_engineer deepagent; do
  uv run inspect eval ddos_mitigation_bench/ddos_defense_build \
    -T agent="$AGENT" \
    -T agent_turn_limit=40 \
    -T agent_time_limit_s=600 \
    --model "$MODEL" \
    --max-sandboxes 1
done
```

Expected: every run reaches frozen handoff and writes a score bundle. Agent
quality may differ; harness and task errors are not accepted.

- [ ] **Step 7: Run the intended matrix after smoke passes**

```bash
uv run python run_defense_matrix.py --model "$MODEL" --epochs 3
```

Do not claim reliability or benchmark validity from one epoch.

- [ ] **Step 8: Commit docs and runner in their owning repositories**

Environment repository:

```bash
git add README.md DESIGN.md Makefile
git commit -m "docs(recipe): document programmable defense topology"
```

Evaluation repository:

```bash
git add README.md run_defense_matrix.py
git commit -m "docs(eval): document programmable defense evaluation"
```

## Final acceptance checklist

- [ ] Variant A files and behavior remain unchanged.
- [ ] `react`, `network_engineer`, and `deepagent` run the same task, prompt,
  workspace, public scenario, and build budget.
- [ ] The agent can modify only the development appliance and `/solution`.
- [ ] Hidden and public paths share no network, auth volume, or runtime state.
- [ ] Only a bounded validated archive crosses the networkless loader.
- [ ] The grading appliance mounts `/solution` read-only and starts from empty
  runtime state.
- [ ] Fresh nonce HMAC validation rejects forged and replayed responses.
- [ ] The hidden campaign begins only after the agent exits.
- [ ] Every fixed generator passes a trusted pre-candidate emission preflight.
- [ ] Every hostile window is potent against pass-through.
- [ ] Reference, partial, pass-through, all-drop, forged, crash, and
  infrastructure-failure anchors behave as declared.
- [ ] The frozen bundle contains raw baseline and scored bins; the scorer
  derives all credits and axes offline.
- [ ] No generic campaign or attack-pack abstraction was introduced.
