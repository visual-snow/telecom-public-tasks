"""Filesystem layout for downloaded plugin data and the .complete sentinel."""

from __future__ import annotations

from pathlib import Path

SENTINEL_NAME = ".complete"


def plugin_data_dir(*, data_root: Path, db_subpath: str) -> Path:
    return data_root.joinpath(*db_subpath.split("/"))


def sentinel_path(*, plugin_dir: Path) -> Path:
    return plugin_dir / SENTINEL_NAME


def is_complete(*, plugin_dir: Path) -> bool:
    return sentinel_path(plugin_dir=plugin_dir).is_file()


def mark_complete(*, plugin_dir: Path) -> None:
    plugin_dir.mkdir(parents=True, exist_ok=True)
    sentinel_path(plugin_dir=plugin_dir).touch()


def bytes_on_disk(*, plugin_dir: Path) -> int:
    if not plugin_dir.is_dir():
        return 0

    total = 0
    for path in plugin_dir.rglob("*"):
        if path.is_file() and path.name != SENTINEL_NAME:
            total += path.stat().st_size
    return total
