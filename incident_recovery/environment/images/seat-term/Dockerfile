FROM incident-recovery-host:local
RUN apk add --no-cache python3 ttyd
COPY images/seat-term/session.py /opt/seat/session.py
COPY images/seat-term/human-shell /opt/seat/human-shell
RUN chmod 755 /opt/seat/human-shell
