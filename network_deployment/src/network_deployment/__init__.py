"""network_deployment: configure a 5G network to meet an operator work order.

Importing the sandbox package is load-bearing rather than tidiness.
`open5gs_clean` registers the `open5gs-clean` sandbox type through a decorator
and the task names that type, so without this import Inspect resolves the task
and then fails with "SandboxEnvironment type 'open5gs-clean' not recognized".
This module is the entry point declared in pyproject.toml, so it is the one
place every caller routes through.
"""

from network_deployment import sandbox as _sandbox  # noqa: F401  (registers open5gs-clean)
from network_deployment.task import network_deployment

__all__ = ["network_deployment"]
