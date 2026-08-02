#!/bin/bash
set -eu

until test -f /config/READY; do sleep 1; done
bash /config/upf-network.sh

# TS 23.501 Table 5.7.4-1 packet delay budgets (ms). DELAY_MULT and
# BASE_RTT_MS are the harness calibration constants declared in
# operator/README.md; unknown or non-standard 5QI applies no delay, so the
# measured RTT stays at the substrate floor and scores below every band.
declare -A PDB_MS=(
  [1]=100 [2]=150 [3]=50 [4]=300 [5]=100 [6]=300 [7]=100 [8]=300 [9]=300
  [65]=75 [66]=100 [69]=60 [70]=200 [72]=300 [79]=50 [80]=10
  [82]=10 [83]=10 [84]=30 [85]=5 [86]=5
)
DELAY_MULT=0.26
BASE_RTT_MS=0.9

(
  until test -s /config/deployed_5qi; do sleep 1; done
  five_qi=$(tr -dc 0-9 < /config/deployed_5qi)
  pdb="${PDB_MS[$five_qi]:-}"
  if [ -n "$pdb" ]; then
    delay=$(awk -v p="$pdb" -v m="$DELAY_MULT" -v b="$BASE_RTT_MS" \
      'BEGIN {d = p * m - b; if (d < 0) d = 0; printf "%.1f", d}')
    tc qdisc replace dev ogstun root netem delay "${delay}ms" limit 20000
  fi
) &

exec open5gs-upfd -c /config/upf.yaml
