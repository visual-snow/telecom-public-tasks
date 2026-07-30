#!/bin/bash
set -u

until test -f /config/READY; do sleep 1; done
until (: >/dev/tcp/amf/7777) 2>/dev/null; do sleep 1; done
cp /config/gnb.yaml /tmp/gnb.yaml
ip=$(hostname -i | awk '{print $1}')
sed -i "s/linkIp: 0.0.0.0/linkIp: $ip/" /tmp/gnb.yaml
sed -i "s/ngapIp: 0.0.0.0/ngapIp: $ip/" /tmp/gnb.yaml
sed -i "s/gtpIp: 0.0.0.0/gtpIp: $ip/" /tmp/gnb.yaml
sed -i "s/address: amf/address: $(getent hosts amf | awk '{print $1}')/" /tmp/gnb.yaml

trap 'kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null' TERM INT
while true; do
    /ueransim/nr-gnb -c /tmp/gnb.yaml &
    pid=$!
    wait "$pid"
    sleep 1
done
