"""Run one sample with a known-good configuration instead of a model.

This is the family's calibration anchor. Without it a score of 0.000 is
ambiguous: it could mean the model configured the network wrongly, or it could
mean the harness cannot score any configuration as passing. Every measurement
this family produces rests on knowing which.

The reference config is not invented. The subscriber identity is the one the
prompt hands the agent, and the PLMN is that IMSI's own prefix, since an IMSI
is MCC + MNC + MSIN. Everything else is the minimum that satisfies the six
documented consistency invariants.

    uv run python scripts/run_reference.py            # expect a non-zero score
    uv run python scripts/run_reference.py --sample-id air-quality-sensor-network

A zero here means the harness is broken, not the model.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from inspect_ai import eval as inspect_eval
from inspect_ai.model import ModelOutput, get_model

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from network_deployment.task import network_deployment  # noqa: E402

# Handed to the agent verbatim by END_TO_END_PROMPT.
IMSI = "999700000000001"
KEY = "465B5CE8B199B49FAA5F0A2EE238A6BC"
OPC = "E8ED289DEBA952E4283B54E88E6183CA"

# The IMSI's own prefix: MCC 999, MNC 70. Choosing anything else leaves the UE
# outside the network it is attaching to, which is the failure that zeroed
# every sample of the first measured run. Override to probe the failure rung
# of the ladder (e.g. REF_MCC=001 REF_MNC=01 should score 0.000).
MCC = __import__("os").environ.get("REF_MCC", "999")
MNC = __import__("os").environ.get("REF_MNC", "70")

TAC = 1
SST, SD = 1, "000001"
DNN = "internet"
SUBNET = "10.45.0.0/16"

# 5QI 9 is the Non-GBR default bearer. GBR rates are 0 by the tool contract's
# convention for Non-GBR 5QIs. The anchor exists to prove the harness can score
# a working network, not to hit any sample's QoS bounds.
FIVE_QI = int(__import__("os").environ.get("REF_5QI", "9"))
AMBR_UL = __import__("os").environ.get("REF_AMBR_UL", "50")
AMBR_DL = __import__("os").environ.get("REF_AMBR_DL", "100")

CALLS: list[tuple[str, dict]] = [
    ("configure_nrf", {"plmn_mcc": MCC, "plmn_mnc": MNC}),
    ("configure_amf", {"plmn_mcc": MCC, "plmn_mnc": MNC, "tac": TAC, "sst": SST, "sd": SD}),
    ("configure_smf", {"dnn": DNN, "subnet": SUBNET, "sst": SST, "sd": SD}),
    ("configure_upf", {"dnn": DNN, "subnet": SUBNET}),
    ("configure_gnb", {"plmn_mcc": MCC, "plmn_mnc": MNC, "tac": TAC, "sst": SST, "sd": SD}),
    ("configure_ue", {
        "imsi": IMSI, "key": KEY, "opc": OPC,
        "plmn_mcc": MCC, "plmn_mnc": MNC, "sst": SST, "sd": SD, "dnn": DNN,
    }),
    ("configure_subscriber", {
        "imsi": IMSI, "key": KEY, "opc": OPC,
        "five_qi": FIVE_QI, "arp_priority": 1,
        "ambr_ul_mbps": AMBR_UL, "ambr_dl_mbps": AMBR_DL,
        "gbr_ul_mbps": "0", "gbr_dl_mbps": "0",
        "sst": SST, "sd": SD, "dnn": DNN,
    }),
    ("finalize_config", {"reasoning": "Reference configuration; PLMN is the IMSI prefix."}),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample-id", default=None)
    args = parser.parse_args()

    model = get_model(
        "mockllm/model",
        custom_outputs=[
            ModelOutput.for_tool_call("mockllm/model", name, arguments)
            for name, arguments in CALLS
        ],
    )

    logs = inspect_eval(
        network_deployment(),
        model=model,
        sample_id=args.sample_id,
        limit=None if args.sample_id else 1,
        max_sandboxes=1,
        max_samples=1,
        # Booting the core, establishing the PDU session and running three
        # measurement passes outruns the default; the model-driven path only
        # fits because it fails early.
        time_limit=1200,
        display="plain",
    )

    log = logs[0]
    if not log.samples:
        print(f"no samples completed; status {log.status}")
        return 1

    sample = log.samples[0]
    if not sample.scores:
        print(f"sample {sample.id} produced no score; status {log.status}")
        if sample.error:
            print(f"error: {sample.error.message[:300]}")
        return 1
    score = list(sample.scores.values())[0]
    value = score.value
    value = value.get("dt_ev_score") if isinstance(value, dict) else value
    bucket = (score.metadata or {}).get("outcome_bucket")

    print()
    print(f"sample:  {sample.id}")
    print(f"score:   {value}")
    print(f"bucket:  {bucket}")
    print(f"detail:  {(score.explanation or '')[:200]}")
    print()
    if value:
        print("ANCHOR OK: the harness scores a working network above zero.")
        return 0
    print("ANCHOR FAILED: a known-good config scored zero, so the harness is suspect.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
