"""Shared fixtures for the docker-required suite.

The whole arm64 stack boots once per test session (``ddos_stack``). A fixed compose
project name isolates the run; teardown is always ``down -v`` so there is zero residue.
Containers are reached with ``docker compose exec`` (no published host ports).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from ddos_flow_mitigation_sandbox.stack import compose

PROJECT = "ddosbuild"


@pytest.fixture(scope="session")
def ddos_stack() -> Iterator[str]:
    """Boot the real arm64 stack once, yield the compose project, tear down with -v."""
    compose.down(PROJECT)
    compose.up(PROJECT)
    try:
        yield PROJECT
    finally:
        compose.down(PROJECT)
