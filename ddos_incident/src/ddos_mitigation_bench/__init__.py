"""ddos_mitigation_bench: Inspect AI eval for the Nokia advanced DDoS mitigation use case.

The package's Inspect entry point (``[project.entry-points.inspect_ai]``) resolves to this
module, so the ``@task`` is re-exported here for discovery by ``inspect list tasks`` and
``inspect eval``. The task is assembled in :mod:`ddos_mitigation_bench.task` from the
director, tool belt, and incident scorer modules.
"""

from ddos_mitigation_bench.task import ddos_incident

__all__ = ["__version__", "ddos_incident"]

__version__ = "0.1.0"
