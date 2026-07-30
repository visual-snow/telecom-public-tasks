"""rowter-mcp entry point.

    rowter-mcp                     serve over stdio
    rowter-mcp download [NAME...]  download vector DBs (all, or the named plugins)
    rowter-mcp --version           print the package version
"""

from __future__ import annotations

import argparse
import asyncio
import sys


def _version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("rowter-mcp")
    except PackageNotFoundError:
        return "0.0.0-dev"


def _registry():
    from toolkit import PluginRegistry
    from toolkit.tools import RETRIEVAL_TOOL_IMPLS

    from rowter_mcp.server import data_root

    return PluginRegistry(
        data_root=data_root(), known_impls=frozenset(RETRIEVAL_TOOL_IMPLS)
    )


def _print_progress(progress) -> None:
    line = f"{progress.plugin_name}: {progress.state}"
    if progress.total_bytes:
        line += f" {progress.downloaded_bytes}/{progress.total_bytes} bytes"
    if progress.error_message:
        line += f" ({progress.error_message})"
    print(line, file=sys.stderr, flush=True)


async def _download(names: list[str]) -> None:
    registry = _registry()
    if not names:
        names = [p.name for p in registry.list_plugins() if p.source is not None]
    for name in names:
        await registry.download_plugin(name, on_progress=_print_progress)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rowter-mcp", description=__doc__)
    parser.add_argument(
        "--version", action="store_true", help="print version and exit"
    )
    sub = parser.add_subparsers(dest="command")
    download = sub.add_parser("download", help="download plugin vector databases")
    download.add_argument(
        "names", nargs="*", help="plugin names (default: all with a source)"
    )
    args = parser.parse_args(argv)

    if args.version:
        print(_version())
        return 0
    if args.command == "download":
        from toolkit import PluginDownloadError, PluginNotFoundError

        try:
            asyncio.run(_download(list(args.names)))
        except (PluginNotFoundError, PluginDownloadError) as exc:
            print(f"rowter-mcp: download failed: {exc}", file=sys.stderr)
            return 1
        return 0

    from rowter_mcp.server import serve

    asyncio.run(serve())
    return 0
