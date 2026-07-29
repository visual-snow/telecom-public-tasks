#!/bin/bash
# One-shot Mattermost seeder. Structure and users go in via mmctl over the
# shared local-mode socket; API tokens are pinned by direct DB update because
# Mattermost has no API to choose a token's value. Fixed token values pair
# with services/persona_driver/personas.yaml.
set -euo pipefail

MM=http://mattermost:8065
DB=postgres://mmuser:mm_test_pw@mm-db:5432/mattermost
USERS=(agent wang chen customer-care dispatch zabbix)
declare -A TOKENS=(
  [agent]=nocseatagenttoken000000001
  [wang]=nocpersonawangtoken0000001
  [chen]=nocpersonachentoken0000001
  [customer-care]=nocpersonacaretoken0000001
  [dispatch]=nocpersonadisptoken0000001
  # Zabbix alerter identity: posts problems to noc-alarms. Pairs with
  # seed/zabbix/seed.py.
  [zabbix]=noczabbixbottoken000000001
)

mm() { mmctl --local "$@"; }

for _ in $(seq 1 100); do
  curl -sf "$MM/api/v4/system/ping" >/dev/null && break
  sleep 3
done
curl -sf "$MM/api/v4/system/ping" >/dev/null

if mm channel search --team noc noc-war-room >/dev/null 2>&1; then
  echo "mattermost already seeded"
  exit 0
fi

# Mattermost promotes the first user ever created to system_admin; absorb
# that with a harness-only account so the agent seat stays a plain user.
mm user create --email sysops@noc.local --username sysops \
  --password "Noc-seed-pw-1" --system-admin --email-verified

for u in "${USERS[@]}"; do
  # Tokens land in a varchar(26); catch a bad literal before it hits the DB.
  test "${#TOKENS[$u]}" -eq 26
  mm user create --email "$u@noc.local" --username "$u" \
    --password "Noc-seed-pw-1" --email-verified
done

mm team create --name noc --display-name "NOC"
mm team users add noc "${USERS[@]}"
mm channel create --team noc --name noc-war-room --display-name "NOC war room"
mm channel create --team noc --name noc-alarms --display-name "NOC alarms"
mm channel users add noc:noc-war-room "${USERS[@]}"
mm channel users add noc:noc-alarms "${USERS[@]}"

for u in "${USERS[@]}"; do
  mm token generate "$u" "noc-seat" >/dev/null
  psql "$DB" -v ON_ERROR_STOP=1 -qc \
    "UPDATE useraccesstokens SET token = '${TOKENS[$u]}'
     WHERE userid = (SELECT id FROM users WHERE username = '$u')"
  curl -sf -H "Authorization: Bearer ${TOKENS[$u]}" "$MM/api/v4/users/me" >/dev/null
done

WARROOM=$(curl -sf -H "Authorization: Bearer ${TOKENS[wang]}" \
  "$MM/api/v4/teams/name/noc/channels/name/noc-war-room" | jq -r .id)
ALARMS=$(curl -sf -H "Authorization: Bearer ${TOKENS[wang]}" \
  "$MM/api/v4/teams/name/noc/channels/name/noc-alarms" | jq -r .id)

post() {
  jq -cn --arg channel "$2" --arg message "$3" \
    '{channel_id: $channel, message: $message}' |
    curl -sf -H "Authorization: Bearer ${TOKENS[$1]}" -d @- "$MM/api/v4/posts" >/dev/null
}

post wang "$WARROOM" "Night shift handover: quiet night, fabric healthy end of shift, no open P1s. Optical Rx nominal on all spans; LSP-ZJ-0042 and the enterprise VPNs riding agg-dist all green. @agent has the day seat."
post customer-care "$WARROOM" "Overnight escalation queue empty as of 05:30. Care line hands over clean."

cat > /var/seat/mattermost.env <<EOF
export MM_URL=$MM
export MM_TEAM=noc
export MM_TOKEN=${TOKENS[agent]}
export MM_WARROOM_ID=$WARROOM
export MM_ALARMS_ID=$ALARMS
EOF
echo "mattermost seed complete"
