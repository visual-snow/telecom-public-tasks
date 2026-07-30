#!/bin/bash
set -eu

until test -f /config/READY; do sleep 1; done
bash /config/upf-network.sh
exec open5gs-upfd -c /config/upf.yaml
