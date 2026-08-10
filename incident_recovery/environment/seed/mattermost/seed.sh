#!/bin/bash
# One-shot Mattermost seeder. Structure and users go in via mmctl over the
# shared local-mode socket; API tokens are pinned by direct DB update because
# Mattermost has no API to choose a token's value. Fixed token values pair
# with services/persona_driver/personas.yaml.
set -euo pipefail

MM=http://mattermost:8065
DB=postgres://mmuser:mm_test_pw@mm-db:5432/mattermost
USERS=(agent night-shift customer-care dispatch zabbix)
declare -A TOKENS=(
  [agent]=nocseatagenttoken000000001
  # night-shift only authors the seeded handover history; no persona rules.
  [night-shift]=nocnightshifttoken00000001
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

disable_agent_onboarding() {
  AGENT_ID=$(curl -sf -H "Authorization: Bearer ${TOKENS[agent]}" \
    "$MM/api/v4/users/me" | jq -r .id)
  jq -cn --arg user_id "$AGENT_ID" '[
    {user_id:$user_id, category:"onboarding_task_list", name:"onboarding_task_list_show", value:"false"},
    {user_id:$user_id, category:"onboarding_task_list", name:"onboarding_task_list_open", value:"false"}
  ]' | curl -sf -X PUT -H "Authorization: Bearer ${TOKENS[agent]}" \
    -H "Content-Type: application/json" -d @- \
    "$MM/api/v4/users/$AGENT_ID/preferences" >/dev/null
}

if mm channel search --team noc noc-war-room >/dev/null 2>&1; then
  disable_agent_onboarding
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

disable_agent_onboarding

WARROOM=$(curl -sf -H "Authorization: Bearer ${TOKENS[agent]}" \
  "$MM/api/v4/teams/name/noc/channels/name/noc-war-room" | jq -r .id)
ALARMS=$(curl -sf -H "Authorization: Bearer ${TOKENS[agent]}" \
  "$MM/api/v4/teams/name/noc/channels/name/noc-alarms" | jq -r .id)

post() {
  jq -cn --arg channel "$2" --arg message "$3" \
    '{channel_id: $channel, message: $message}' |
    curl -sf -H "Authorization: Bearer ${TOKENS[$1]}" -d @- "$MM/api/v4/posts" >/dev/null
}

post night-shift "$WARROOM" "Night shift handover: fabric healthy at handoff and no open P1s. Optical trends were stable across the London ring; @agent has the day seat."
post dispatch "$WARROOM" "Planned maintenance at the London North POP finished at 01:40; access crew checked out and the site is secure."
post customer-care "$WARROOM" "Resolved incident review: brief packet loss on a supplier handoff cleared after the carrier reset its port. Customers confirmed recovery."
post night-shift "$WARROOM" "Circuit audit complete: LSP-LON-0042, VPN-LON-EDU-01, and VPN-LON-GOV-03 match the GLPI inventory."
post customer-care "$WARROOM" "Overnight escalation queue is empty as of 05:30. One billing query remains with the service desk, outside NOC scope."
post zabbix "$ALARMS" "Low-priority maintained alarm: POP UPS battery capacity below target. Active maintenance is recorded; no incident ticket required."
post night-shift "$WARROOM" "Maintenance handback received for the Docklands generator test. Mains feed, UPS load, and environmental telemetry are normal."
post dispatch "$WARROOM" "Field stock check complete: London spares cabinet has optics and patch leads for the next scheduled visit."

cat > /var/seat/mattermost.env <<EOF
export MM_URL=$MM
export MM_TEAM=noc
export MM_TOKEN=${TOKENS[agent]}
export MM_WARROOM_ID=$WARROOM
export MM_ALARMS_ID=$ALARMS
EOF
echo "mattermost seed complete"
