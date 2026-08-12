FROM debian:12-slim@sha256:7b140f374b289a7c2befc338f42ebe6441b7ea838a042bbd5acbfca6ec875818
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends nginx python3 iproute2 procps tini \
 && rm -rf /var/lib/apt/lists/* \
 && dd if=/dev/zero of=/var/www/html/attack.bin bs=1048576 count=1 status=none
COPY victim/nginx.conf /etc/nginx/nginx.conf
COPY victim/signer.py /usr/local/libexec/victim-signer
COPY victim/entrypoint.sh /usr/local/sbin/victim-entrypoint
COPY victim/reset-nginx /usr/local/sbin/reset-victim
RUN chmod 0755 /usr/local/libexec/victim-signer /usr/local/sbin/victim-entrypoint \
      /usr/local/sbin/reset-victim
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/sbin/victim-entrypoint"]
