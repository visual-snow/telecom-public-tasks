#!/bin/bash
set -eu

until test -f /config/READY; do sleep 1; done
until curl -sf --http2-prior-knowledge \
    http://nrf:7777/nnrf-nfm/v1/nf-instances >/dev/null; do sleep 1; done

cp /config/smf.yaml /tmp/smf.yaml
sed -i "s/addr: smf$/addr: $(hostname -i | awk '{print $1}')/" /tmp/smf.yaml
sed -i "s/addr: upf$/addr: $(getent hosts upf | awk '{print $1}')/" /tmp/smf.yaml
exec open5gs-smfd -c /tmp/smf.yaml
