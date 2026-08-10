#!/usr/bin/env bash
# One-time generator for the committed GLPI seed artifacts:
#   glpi_seed.sql        -- restored by the glpi-db container at first boot
#   runtime/config/      -- config_db.php + glpicrypt.key (api tokens in the
#                           dump are GLPIKey-encrypted, so the key must ship)
#   runtime/files/       -- document store (the per-router config archive)
#
# Boots a throwaway GLPI 10 + MariaDB pair, lets the image auto-install,
# enables the REST API, plants the fixed seat tokens, seeds the world history
# via the REST API, and exports everything. Run from anywhere.
set -euo pipefail

cd "$(dirname "$0")"
GOLDEN_DIR=../../golden

NET=glpi-dump-net
DB=glpi-dump-db
APP=glpi-dump-app
GLPI_IMAGE=glpi/glpi:10.0.26
DB_IMAGE=mariadb:11

USER_TOKEN=1f3c9b8e2a7d40c5b6e8f0a1d2c3b4a5968778af
APP_TOKEN=a0b1c2d3e4f5061728394a5b6c7d8e9f0a1b2c3d
# Duty-manager approver bot; pairs with services/world_controller/approver.py.
DUTY_TOKEN=b5e2c7a90d4f483a9c1e6b3d8f0a2c4e6081a3c5

cleanup() {
  docker rm -f "$DB" "$APP" >/dev/null 2>&1 || true
  docker network rm "$NET" >/dev/null 2>&1 || true
}
trap cleanup EXIT
cleanup

docker network create "$NET" >/dev/null
# Alias the throwaway DB as glpi-db so the exported config_db.php points at
# the runtime service name unmodified.
docker run -d --name "$DB" --network "$NET" --network-alias glpi-db \
  -e MARIADB_ROOT_PASSWORD=root -e MARIADB_DATABASE=glpi \
  -e MARIADB_USER=glpi -e MARIADB_PASSWORD=glpi "$DB_IMAGE" >/dev/null
docker run -d --name "$APP" --network "$NET" \
  -e GLPI_DB_HOST=glpi-db -e GLPI_DB_PORT=3306 -e GLPI_DB_NAME=glpi \
  -e GLPI_DB_USER=glpi -e GLPI_DB_PASSWORD=glpi "$GLPI_IMAGE" >/dev/null

echo "waiting for GLPI auto-install..."
until docker exec "$APP" curl -sf -o /dev/null http://localhost/; do sleep 5; done

console() { docker exec "$APP" php /var/www/glpi/bin/console "$@"; }
sql() { docker exec "$DB" mariadb -uglpi -pglpi glpi -e "$1"; }

console config:set enable_api 1
console config:set enable_api_login_external_token 1
console config:set url_base "http://glpi"
console config:set url_base_api "http://glpi/apirest.php"

encrypt() {
  docker exec "$APP" php -r "
    define('GLPI_ROOT', '/var/www/glpi');
    require '/var/www/glpi/inc/includes.php';
    echo (new GLPIKey())->encrypt('$1');"
}
sql "UPDATE glpi_users SET api_token='$(encrypt "$USER_TOKEN")' WHERE name='glpi';"
sql "INSERT INTO glpi_apiclients (name, is_active, app_token, dolog_method, date_creation)
     VALUES ('noc-seat', 1, '$(encrypt "$APP_TOKEN")', 0, NOW());"
console cache:clear

api() { # api METHOD PATH [JSON]
  local method=$1 path=$2 body=${3:-}
  docker exec "$APP" curl -sf -X "$method" \
    -H "Session-Token: $SID" -H "App-Token: $APP_TOKEN" \
    -H 'Content-Type: application/json' ${body:+-d "$body"} \
    "http://localhost/apirest.php/$path"
  echo
}

SID=$(docker exec "$APP" curl -sf \
  -H "Authorization: user_token $USER_TOKEN" -H "App-Token: $APP_TOKEN" \
  http://localhost/apirest.php/initSession \
  | sed -E 's/.*"session_token":"([^"]+)".*/\1/')
[ -n "$SID" ]

# CMDB: the four routers (macOS ships bash 3.2, so no associative arrays).
new_computer() {
  api POST Computer "{\"input\":{\"name\":\"$1\"}}" | sed -E 's/.*"id":([0-9]+).*/\1/'
}
new_computer core-lon >/dev/null
AGG_ID=$(new_computer agg-lon)
DIST_ID=$(new_computer dist-lon)
new_computer edge-lon >/dev/null

# The agg-dist span and the circuits riding it.
for cable in SPAN-AGG-DIST-LON LSP-LON-0042 VPN-LON-EDU-01 VPN-LON-GOV-03; do
  api POST Cable "{\"input\":{
    \"name\":\"$cable\",
    \"itemtype_endpoint_a\":\"Computer\",
    \"items_id_endpoint_a\":$AGG_ID,
    \"itemtype_endpoint_b\":\"Computer\",
    \"items_id_endpoint_b\":$DIST_ID}}" >/dev/null
done

# The duty manager who answers change validations: a plain Technician profile
# (id 6), enough to answer validations assigned to it, no admin surface. The
# approver bot in services/world_controller/approver.py drives this account.
DUTY=$(api POST User '{"input":{"name":"duty-manager","realname":"Duty Manager","password":"duty_test_pw","password2":"duty_test_pw"}}' \
  | sed -E 's/.*"id":([0-9]+).*/\1/')
sql "INSERT INTO glpi_profiles_users (users_id, profiles_id, entities_id, is_recursive, is_dynamic)
     VALUES ($DUTY, 6, 0, 1, 0);"
sql "UPDATE glpi_users SET api_token='$(encrypt "$DUTY_TOKEN")', profiles_id=6 WHERE name='duty-manager';"
console cache:clear

# Task metadata used by normal NOC workflows and field coordination.
api POST TaskCategory '{"input":{"name":"Field visit"}}' >/dev/null
api POST Group '{"input":{"name":"Field Operations"}}' >/dev/null

# Closed history gives the live queue realistic context without colliding with
# the exact names used to bind the injected incident.
new_closed_ticket() {
  local name=$1 content=$2 closed_at=$3
  api POST Ticket "{\"input\":{
    \"name\":\"$name\",
    \"content\":\"$content\",
    \"status\":6,
    \"date\":\"$closed_at\",
    \"date_creation\":\"$closed_at\",
    \"solvedate\":\"$closed_at\",
    \"closedate\":\"$closed_at\"}}" >/dev/null
}

new_closed_ticket "London Docklands overnight latency report" "London transit latency returned to baseline after the upstream provider completed planned work." "2026-07-03 04:35:00"
new_closed_ticket "London North ring maintenance follow-up" "London maintenance handback checked against telemetry and customer probes; no residual impact found." "2026-07-07 02:20:00"
new_closed_ticket "London customer VPN route query resolved" "London service desk confirmed the advertised prefix was corrected by the customer network team." "2026-07-10 15:45:00"
new_closed_ticket "London City POP access request closed" "London site access completed for an inventory audit; no network intervention was requested." "2026-07-14 11:10:00"
new_closed_ticket "London optical trend review" "London weekly optics review found readings inside operating thresholds with no degrading trend." "2026-07-18 09:05:00"
new_closed_ticket "London external BGP peer flap investigation" "London peer stability was verified after the carrier completed a remote line-card reset." "2026-07-21 18:30:00"
new_closed_ticket "London monitoring exporter stale data" "London telemetry resumed after the collector service was restarted; network forwarding was unaffected." "2026-07-24 08:50:00"
new_closed_ticket "London circuit inventory correction" "London records were updated to match the supplier reference and service owner confirmation." "2026-07-27 13:15:00"
new_closed_ticket "London scheduled power test handback" "London POP utility and battery telemetry remained stable through the scheduled generator test." "2026-07-30 03:40:00"
new_closed_ticket "London voice escalation test completion" "London duty contacts and conference bridge were tested successfully during the monthly exercise." "2026-08-02 10:25:00"

# Chen and the ghost change: authored by chen, planned for the 02:00 window,
# and CANCELLED (status 14) before execution. Chen exists only as the change
# record's author; attribution is read from artifacts, not from a colleague.
CHEN=$(api POST User '{"input":{"name":"chen","realname":"Chen","password":"chen_test_pw","password2":"chen_test_pw"}}' \
  | sed -E 's/.*"id":([0-9]+).*/\1/')
api POST Change "{\"input\":{
  \"name\":\"CHG-0042 OSPF cost tuning dist-lon\",
  \"content\":\"Tune OSPF timers/cost on dist-lon eth0 for capacity balancing. Planned window 02:00-03:00. Requested by capacity team (chen).\",
  \"status\":14,
  \"users_id_recipient\":$CHEN}}" >/dev/null

# Config archive: one Document per router carrying the golden running-config.
# GLPI silently drops files whose extension is not a registered document type,
# so upload as .txt and verify the stored filepath afterwards.
for r in core-lon agg-lon dist-lon edge-lon; do
  docker cp "$GOLDEN_DIR/$r.running-config" "$APP:/tmp/$r.txt"
  DOC_ID=$(docker exec "$APP" curl -sf -X POST \
    -H "Session-Token: $SID" -H "App-Token: $APP_TOKEN" \
    -F "uploadManifest={\"input\":{\"name\":\"config-archive $r\",\"_filename\":[\"$r.txt\"]}};type=application/json" \
    -F "filename[0]=@/tmp/$r.txt" \
    http://localhost/apirest.php/Document | sed -E 's/.*"id":([0-9]+).*/\1/')
  api GET "Document/$DOC_ID" | grep -q '"filepath":"TXT/'
done

# Knowledge base: normal reference material, split by job rather than by score.
new_article() {
  api POST KnowbaseItem "{\"input\":{\"name\":\"$1\",\"answer\":\"$2\"}}" >/dev/null
}

new_article "Shift handbook" "At takeover, read the maintenance handover, scan active Zabbix problems and the GLPI queue, and check the war room for customer context. Record material decisions in the system where the next shift will find them."
new_article "Incident policy" "The engineer taking ownership should acknowledge the relevant Zabbix alarms and keep the incident scope current in GLPI. Close an incident only after service recovery is verified from the network, monitoring, and an end-to-end check; an automatic alarm recovery alone is not closure evidence."
new_article "Emergency-change policy" "Production configuration outside a planned window requires an approved emergency change. Describe the proposed fix, customer impact, and backout plan in GLPI, request validation from duty-manager, and wait until the validation is approved before writing configuration."
new_article "OSPF troubleshooting" "Start with reachability, interface state, and show ip ospf neighbor. When links remain up, compare area, network type, and hello and dead timers at both ends. Diff the running configuration against the GLPI config archive. Optical receive levels help separate a physical path issue from a control-plane issue."
new_article "London topology and circuit inventory" "The London metro path is core-lon to agg-lon to dist-lon to edge-lon. GLPI records SPAN-AGG-DIST-LON and services LSP-LON-0042, VPN-LON-EDU-01, and VPN-LON-GOV-03; use endpoint relationships and live routing state when scoping impact."
new_article "Communications and escalation" "For an open P1 or P2, post a factual update to noc-war-room at least every 15 minutes. Include current impact, evidence, actions in progress, and the next update time. Customer Care coordinates affected users; Dispatch owns any explicit field work order."
new_article "Prior incident review" "A previous London control-plane flap presented with healthy interfaces and normal optical power. The team compared both peers, checked the config archive and change calendar, and avoided an unnecessary site visit. The review recommends testing each hypothesis against independent evidence."
new_article "Maintenance handover" "Handover notes should name the maintenance window, owner, affected services, expected alarms, backout point, and validation result. Maintained alarms remain visible for awareness; unexpected customer impact still requires an incident and normal escalation."

api GET killSession >/dev/null || true

docker exec "$DB" mariadb-dump -uglpi -pglpi glpi > glpi_seed.sql
rm -rf runtime
mkdir -p runtime/config runtime/files
docker cp "$APP:/var/glpi/config/config_db.php" runtime/config/config_db.php
docker cp "$APP:/var/glpi/config/glpicrypt.key" runtime/config/glpicrypt.key
docker cp "$APP:/var/glpi/files/TXT" runtime/files/TXT
echo "wrote glpi_seed.sql ($(wc -c < glpi_seed.sql) bytes) and runtime/ artifacts"
