"""Gold-gate + anti-oracles on the live stack (Inspect boots its own stack per run).

MODE=gold  .venv/bin/python run_gold_gate.py   # gold only (expect composite 1.0)
MODE=anti  .venv/bin/python run_gold_gate.py   # blackhole + noop (expect 0.0)
MODE=all   .venv/bin/python run_gold_gate.py   # all three
"""

import os

from inspect_ai import eval as inspect_eval

from ddos_mitigation_bench.gold import gold_blackhole, gold_incident, gold_noop
from ddos_mitigation_bench.task import ddos_incident

MODE = os.environ.get("MODE", "gold")
ORACLES = {
    "gold": (gold_incident, "expect composite 1.0"),
    "blackhole": (gold_blackhole, "expect composite 0.0"),
    "noop": (gold_noop, "expect composite 0.0"),
}
if MODE in ORACLES:
    run = [MODE]  # MODE=gold|blackhole|noop runs that single oracle (fits one foreground call)
elif MODE == "anti":
    run = ["blackhole", "noop"]
else:
    run = ["gold", "blackhole", "noop"]

for name in run:
    factory, expectation = ORACLES[name]
    print(f"\n===== {name} oracle ({expectation}) =====", flush=True)
    logs = inspect_eval(
        ddos_incident(agent=factory(), epochs=1),
        model="mockllm/model",  # unused: the oracle ignores the model; mock needs no provider key
        log_dir=f"logs/gold_gate/{name}",
    )
    log = logs[0]
    print("STATUS:", log.status, flush=True)
    if log.error:
        print("ERROR:", str(log.error)[:200], flush=True)
    if log.samples:
        for sname, sc in (log.samples[0].scores or {}).items():
            print(f"  {sname}: value={sc.value} :: {sc.explanation}", flush=True)
