"""Async wrapper around huggingface_hub.snapshot_download with byte-progress polling."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from huggingface_hub import snapshot_download

from toolkit.downloads.storage import bytes_on_disk


@dataclass(frozen=True)
class HuggingFaceSource:
    type: str
    repo: str
    subpath: str
    approx_bytes: int


async def download(
    *,
    source: HuggingFaceSource,
    target_dir: Path,
    on_progress: Callable[[int], None],
    _snapshot_download: Callable[..., str] = snapshot_download,
    _sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    _poll_interval_s: float = 1.0,
) -> None:
    """Download a HuggingFace dataset subpath while reporting bytes on disk.

    If cancelled, this waits for the worker thread running `snapshot_download`
    to settle before propagating cancellation. `asyncio.to_thread` cannot stop
    the underlying thread once it has started.
    """
    target_dir.mkdir(parents=True, exist_ok=True)
    progress_dir = target_dir / source.subpath
    incomplete_dir = (
        target_dir / ".cache" / "huggingface" / "download" / source.subpath
    )

    download_task = asyncio.create_task(
        asyncio.to_thread(
            _snapshot_download,
            repo_id=source.repo,
            repo_type="dataset",
            allow_patterns=[f"{source.subpath}/*"],
            local_dir=str(target_dir),
        )
    )

    try:
        while not download_task.done():
            on_progress(
                bytes_on_disk(plugin_dir=progress_dir)
                + bytes_on_disk(plugin_dir=incomplete_dir)
            )
            await _sleep(_poll_interval_s)
        await asyncio.shield(download_task)
    except asyncio.CancelledError:
        try:
            await asyncio.shield(download_task)
        except asyncio.CancelledError:
            pass
        raise

    on_progress(
        bytes_on_disk(plugin_dir=progress_dir)
        + bytes_on_disk(plugin_dir=incomplete_dir)
    )
