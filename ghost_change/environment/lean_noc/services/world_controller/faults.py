"""Fault catalogue: each fault is one atomic vtysh session applied over ssh.

The world-controller reaches routers as root with the harness key; the
agent's noc key never travels this path.
"""

import subprocess

FAULTS = {
    "ghost-change": {
        "target": "dist-lon",
        "inject": ("conf t", "interface eth0", "ip ospf hello-interval 50"),
        "revert": ("conf t", "interface eth0", "no ip ospf hello-interval"),
    },
}


def apply(name: str, action: str) -> None:
    fault = FAULTS[name]
    vtysh = "vtysh " + " ".join(f"-c '{c}'" for c in fault[action])
    subprocess.run(
        [
            "ssh",
            "-o",
            "StrictHostKeyChecking=accept-new",
            f"root@{fault['target']}",
            vtysh,
        ],
        check=True,
    )
