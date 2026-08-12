#!/bin/sh
set -eu

: "${AUTH_SECRET_FILE:=/auth/secret}"
: "${SOURCE_SUBNET:?SOURCE_SUBNET is required}"
: "${TRANSIT_SUBNET:?TRANSIT_SUBNET is required}"
: "${RETURN_GATEWAY:?RETURN_GATEWAY is required}"

ip link show dev eth0 >/dev/null
while ip route del default 2>/dev/null; do :; done
ip route replace "$SOURCE_SUBNET" via "$RETURN_GATEWAY" dev eth0
ip route replace "$TRANSIT_SUBNET" via "$RETURN_GATEWAY" dev eth0

umask 077
if [ ! -e "$AUTH_SECRET_FILE" ]; then
    secret_tmp="${AUTH_SECRET_FILE}.tmp.$$"
    dd if=/dev/urandom of="$secret_tmp" bs=32 count=1 status=none
    chmod 0400 "$secret_tmp"
    mv "$secret_tmp" "$AUTH_SECRET_FILE"
fi
if [ ! -f "$AUTH_SECRET_FILE" ] || [ "$(wc -c <"$AUTH_SECRET_FILE")" -ne 32 ]; then
    printf 'authentication secret must be a regular 32-byte file\n' >&2
    exit 1
fi

signer_pid=
nginx_pid=
reset_requested=0
supervisor_pid_file=/run/victim-supervisor.pid

cleanup() {
    trap - EXIT INT TERM USR1
    rm -f "$supervisor_pid_file"
    for child_pid in "$nginx_pid" "$signer_pid"; do
        [ -n "$child_pid" ] || continue
        kill "$child_pid" >/dev/null 2>&1 || true
    done
    for child_pid in "$nginx_pid" "$signer_pid"; do
        [ -n "$child_pid" ] || continue
        wait "$child_pid" >/dev/null 2>&1 || true
    done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'reset_requested=1' USR1

child_running() {
    child_pid=$1
    [ -n "$child_pid" ] || return 1
    kill -0 "$child_pid" >/dev/null 2>&1 || return 1
    state=$(awk '{ print $3 }' "/proc/$child_pid/stat" 2>/dev/null || true)
    [ -n "$state" ] && [ "$state" != Z ]
}

wait_for_listener() {
    port=$1
    deadline=$(( $(date +%s) + 10 ))
    while ! ss -H -ltn "sport = :$port" | grep -q .; do
        child_running "$signer_pid"
        if [ -n "$nginx_pid" ]; then
            child_running "$nginx_pid"
        fi
        if [ "$(date +%s)" -ge "$deadline" ]; then
            printf 'listener did not become ready on port %s\n' "$port" >&2
            return 1
        fi
        sleep 0.05
    done
}

start_nginx() {
    rm -f /run/nginx.pid
    nginx -c /etc/nginx/nginx.conf -g 'daemon off;' &
    nginx_pid=$!
    wait_for_listener 80
}

restart_nginx() {
    reset_requested=0
    kill "$nginx_pid" >/dev/null 2>&1 || return 1
    wait "$nginx_pid" >/dev/null 2>&1 || true
    nginx_pid=
    start_nginx
}

printf '%s\n' "$$" >"$supervisor_pid_file"
python3 /usr/local/libexec/victim-signer --secret-file "$AUTH_SECRET_FILE" &
signer_pid=$!
wait_for_listener 8080
start_nginx

while :; do
    if ! child_running "$signer_pid"; then
        wait "$signer_pid" >/dev/null 2>&1 || true
        signer_pid=
        printf 'victim signer exited unexpectedly\n' >&2
        exit 1
    fi
    if ! child_running "$nginx_pid"; then
        wait "$nginx_pid" >/dev/null 2>&1 || true
        nginx_pid=
        printf 'nginx exited unexpectedly\n' >&2
        exit 1
    fi
    if [ "$reset_requested" -eq 1 ]; then
        restart_nginx
    fi
    sleep 0.05
done
