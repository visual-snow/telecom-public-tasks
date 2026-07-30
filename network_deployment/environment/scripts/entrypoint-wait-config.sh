#!/bin/bash
set -eu

name=$1
daemon=$2
until test -f /config/READY; do sleep 1; done
cp "/config/$name.yaml" "/tmp/$name.yaml"

ip=$(hostname -i | awk '{print $1}')
sed -i "s/addr: $name$/addr: $ip/" "/tmp/$name.yaml"
if [ "$name" != nrf ]; then
    until curl -sf --http2-prior-knowledge \
        http://nrf:7777/nnrf-nfm/v1/nf-instances >/dev/null; do sleep 1; done
fi
exec "$daemon" -c "/tmp/$name.yaml"
