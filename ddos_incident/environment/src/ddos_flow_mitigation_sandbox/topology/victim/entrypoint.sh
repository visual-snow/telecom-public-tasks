#!/bin/sh
# nginx docker-entrypoint.d hook (runs before nginx starts). Belt-and-braces with the
# compose sysctls: ensure SYN cookies are off and the SYN/accept backlogs are small, so
# a SYN flood fills the backlog and the victim genuinely degrades (signed-off t10
# decision). SYN cookies are themselves a mitigation; an operator lab demonstrating
# SYN-flood impact disables them. Best-effort (the compose sysctls are the source of
# truth); never fail nginx boot if a sysctl is read-only in this kernel.
sysctl -w net.ipv4.tcp_syncookies=0 2>/dev/null || true
sysctl -w net.core.somaxconn=8 2>/dev/null || true
sysctl -w net.ipv4.tcp_max_syn_backlog=8 2>/dev/null || true
