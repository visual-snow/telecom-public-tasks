COMPOSE = docker compose -f src/ddos_flow_mitigation_sandbox/topology/compose.yaml -p ddosbuild

.PHONY: setup unit test test-docker fmt lint up down clean

setup:
	uv sync

# Docker-free gates: compose schema, world-script lint, base nft ruleset `nft -c`.
unit:
	uv run pytest -m "not docker" -v

# Full suite: adds the real arm64 stack boot, live tool reads, world invariants,
# and the determinism + degrade->mitigate->recover gate.
test-docker:
	uv run pytest -v

# Alias kept for parity with the broadband recipe.
test: test-docker

fmt:
	uv run ruff format src tests

lint:
	uv run ruff check src tests

# Boot / tear down the real stack by hand.
up:
	$(COMPOSE) up -d --build --wait

down:
	$(COMPOSE) down -v

# Tear the stack down and drop the locally built arm64 ntopng image.
clean: down
	-docker image rm ddos_flow_mitigation_sandbox-ntopng 2>/dev/null || true
