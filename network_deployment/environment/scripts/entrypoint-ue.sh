#!/bin/bash
set -u

until test -f /config/READY; do sleep 1; done
cp /config/ue.yaml /tmp/ue.yaml
sed -i "s/- gnb/- $(getent hosts gnb | awk '{print $1}')/" /tmp/ue.yaml

trap 'kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null' TERM INT
while true; do
    /ueransim/nr-ue -c /tmp/ue.yaml &
    pid=$!
    wait "$pid"
    sleep 1
done
