"""One long-horizon Inspect evaluation for programmable DDoS defense."""

from importlib.metadata import version

from ddos_mitigation_bench.scorer import ddos_score
from ddos_mitigation_bench.task import ddos_defense

__all__ = [
    "__version__",
    "ddos_defense",
    "ddos_score",
]

__version__ = version("ddos-mitigation-bench")
