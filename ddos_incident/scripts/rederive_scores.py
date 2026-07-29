"""Re-derive every model's incident composite from saved .eval checkpoints under the CURRENT
grading (incident.composite). Proves the ALE offline-re-derivable property: grading can change
and scores recompute from saved trajectories with no live re-run.

    .venv/bin/python rederive_scores.py
"""

import glob
import os

from inspect_ai.log import read_eval_log

from ddos_mitigation_bench import incident

# (label, glob) for each trajectory source; newest matching log per glob is used per model.
SOURCES = [
    ("gold", "logs/gold_gate/gold/*.eval"),
    ("blackhole", "logs/gold_gate/blackhole/*.eval"),
    ("noop", "logs/gold_gate/noop/*.eval"),
]
# Matrix logs are per-cell dirs under logs/incident-matrix/{agent}/{model} (two levels;
# run_incident_matrix.py writes SWEEP_AGENT/model). Label each cell "{agent}/{model}".
for d in sorted(glob.glob("logs/incident-matrix/*/*")):
    if os.path.isdir(d):
        SOURCES.append((os.path.relpath(d, "logs/incident-matrix"), f"{d}/*.eval"))


def _latest(patt):
    files = sorted(glob.glob(patt))
    return files[-1] if files else None


rows = []
for label, patt in SOURCES:
    f = _latest(patt)
    if not f:
        continue
    log = read_eval_log(f)
    if not log.samples:
        rows.append((label, "no-sample", None, {}, None))
        continue
    smp = log.samples[0]
    ck = (smp.metadata or {}).get("incident_checkpoint", {})
    outcome = (smp.metadata or {}).get("agent_outcome")
    r = incident.composite(ck)
    rows.append((label, log.status, r["composite"], r["phase_scores"], outcome))

pk = incident.SCORED_PHASE_KEYS
print(
    f"\n{'model / oracle':<26} {'composite':<10} " + " ".join(f"{k.split('_')[0]:<3}" for k in pk)
)
print("-" * 60)
for label, status, comp, phases, outcome in rows:
    cs = f"{comp:.2f}" if isinstance(comp, (int, float)) else "-"
    ps = " ".join(f"{int(phases.get(k, 0)):<3}" if phases else "-  " for k in pk)
    print(f"{label:<26} {cs:<10} {ps}")
print(
    "\n(phases: p1 recon-restraint, p2 dns-drop, p3 syn-retriage, p4 slowread-divert[anchor], p7 feint)"
)
for label, status, comp, phases, outcome in rows:
    if outcome and outcome != "ran_to_incident_end":
        print(f"  note {label}: agent_outcome={outcome}")
