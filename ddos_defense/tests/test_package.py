"""Installed package and wheel contracts."""

from __future__ import annotations

import json
import subprocess
import tomllib
import zipfile
from importlib.metadata import version
from pathlib import Path

import pytest

import ddos_mitigation_bench

ROOT = Path(__file__).resolve().parents[1]


def test_public_exports_and_distribution_version_match() -> None:
    assert ddos_mitigation_bench.__all__ == [
        "__version__",
        "ddos_defense",
        "ddos_score",
    ]
    assert ddos_mitigation_bench.__version__ == version("ddos-mitigation-bench") == "0.0.0"
    assert all(
        callable(getattr(ddos_mitigation_bench, name))
        for name in ddos_mitigation_bench.__all__
        if name != "__version__"
    )


def test_project_has_only_the_exact_runtime_dependency() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]

    assert project["version"] == "0.0.0"
    assert project["readme"] == "README.md"
    assert project["dependencies"] == ["inspect-ai==0.3.246"]


def test_readme_has_the_exact_intro_and_substantive_task_sections() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert readme.startswith(
        "# DDos Defense\n\n"
        "Version: 0.0.0\n\n"
        "DDos Defense is an evaluation that measure AI's capability to build a defense "
        "against a DDos Attack in a simulated network environment.\n\n"
    )
    for section in (
        "## Mental model",
        "## Agent task",
        "## Environment",
        "## Score",
        "## Run",
        "## Benchmark notice",
    ):
        assert section in readme
    assert "runs the agent, isolated environment, and deterministic scorer" not in readme


@pytest.mark.slow
def test_isolated_wheel_has_assets_discovery_and_no_register_metadata(
    tmp_path: Path,
) -> None:
    built = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    wheel = next(tmp_path.glob("ddos_mitigation_bench-0.0.0-*.whl"))
    expected = {
        path.relative_to(ROOT / "src/ddos_mitigation_bench/environment").as_posix()
        for path in (ROOT / "src/ddos_mitigation_bench/environment").rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }

    with zipfile.ZipFile(wheel) as archive:
        members = set(archive.namelist())
        packaged_assets = {
            name.removeprefix("ddos_mitigation_bench/environment/")
            for name in members
            if name.startswith("ddos_mitigation_bench/environment/")
        }
        metadata = archive.read(
            next(name for name in members if name.endswith(".dist-info/METADATA"))
        ).decode("utf-8")
        assert expected <= packaged_assets
        assert not any(Path(name).name in {"eval.yaml", "eval.yml"} for name in members)
        metadata_headers = metadata.partition("\n\n")[0].lower()
        assert not any(
            marker in metadata_headers
            for marker in (
                "eval.yaml",
                "eval.yml",
                "inspect-evals",
                "inspect_evals",
                "register",
            )
        )

    outside = tmp_path / "outside-source-tree"
    outside.mkdir()
    verification = f"""
import importlib.resources
import importlib.metadata
import json
import subprocess
from pathlib import Path

import ddos_mitigation_bench

environment = importlib.resources.files("ddos_mitigation_bench.environment")
expected = {sorted(expected)!r}
missing = [
    path
    for path in expected
    if not environment.joinpath(*path.split("/")).is_file()
]
distribution = importlib.metadata.distribution("ddos-mitigation-bench")
entry_points = [
    entry_point
    for entry_point in distribution.entry_points
    if entry_point.group == "inspect_ai"
]
assert [(entry_point.name, entry_point.value) for entry_point in entry_points] == [
    ("ddos_mitigation_bench", "ddos_mitigation_bench")
], entry_points
assert entry_points[0].load() is ddos_mitigation_bench
installed_package = Path(distribution.locate_file("ddos_mitigation_bench"))
listed = subprocess.run(
    ["inspect", "list", "tasks", "--json"],
    cwd=installed_package,
    capture_output=True,
    text=True,
    check=True,
)
tasks = json.loads(listed.stdout)
assert not missing, missing
assert [item["name"] for item in tasks] == ["ddos_defense"], tasks
print(json.dumps({{"assets": len(expected), "tasks": tasks, "version": ddos_mitigation_bench.__version__}}))
"""
    isolated = subprocess.run(
        [
            "uv",
            "run",
            "--isolated",
            "--no-project",
            "--with",
            str(wheel),
            "python",
            "-c",
            verification,
        ],
        cwd=outside,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert isolated.returncode == 0, isolated.stdout + isolated.stderr
    payload = json.loads(isolated.stdout)
    assert payload["assets"] == len(expected)
    assert payload["version"] == "0.0.0"
