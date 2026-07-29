"""Sandbox providers for network_deployment.

Importing `open5gs_clean` here runs its `@sandboxenv` decorator, which is what
puts `open5gs-clean` into Inspect's sandbox registry.
"""

from network_deployment.sandbox import open5gs_clean as _open5gs_clean  # noqa: F401

__all__ = ["_open5gs_clean"]
