"""The environment ships to containers, not to the host interpreter.

pyproject pins the eval package at the host's Python. Everything under
environment/ is copied into an image and runs on whatever that image provides,
which is older. Nothing in the unit suite imports these files, so a version
mismatch surfaces only when the world boots, and only for the services a given
arm happens to start.
"""

import ast
import re
from pathlib import Path

import pytest

from .conftest import ENV_DIR

CONTAINER_PY = re.compile(r"^FROM python:(\d+)\.(\d+)", re.MULTILINE)


def container_python() -> tuple[int, int]:
    """Oldest Python any image in this environment provides."""
    versions = set()
    for dockerfile in ENV_DIR.rglob("Dockerfile"):
        for major, minor in CONTAINER_PY.findall(dockerfile.read_text()):
            versions.add((int(major), int(minor)))
    for major, minor in CONTAINER_PY.findall((ENV_DIR / "compose.yaml").read_text()):
        versions.add((int(major), int(minor)))
    assert versions, "no python image found; this guard would silently pass"
    return min(versions)


@pytest.mark.parametrize("script", sorted(ENV_DIR.rglob("*.py")), ids=lambda p: p.name)
def test_environment_scripts_parse_on_the_container_python(script: Path):
    """Formatting these at the host version is what makes this fail.

    ruff takes target-version from the nearest config. Left at the host's, it
    rewrote `except (A, B):` to the unparenthesized form PEP 758 allows from
    3.14, which is a syntax error on the 3.12 images here; the zabbix seeder
    died at boot and took the world with it.

    The bar is the lowest version any image declares, which is stricter than
    some files need: the seat sidecar happens to run a newer Python, because it
    takes whatever `apk add python3` resolves to on an unpinned base. That
    version is declared nowhere and moves without us, so holding the whole
    subtree to the floor is the only version we can actually assert.
    """
    ast.parse(script.read_text(), feature_version=container_python())


def test_environment_ruff_config_targets_the_container_python():
    config = (ENV_DIR / "ruff.toml").read_text()
    major, minor = container_python()
    assert f'target-version = "py{major}{minor}"' in config
