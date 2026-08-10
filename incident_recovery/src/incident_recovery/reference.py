"""Scripted solutions for calibrating the scorer.

Each runs in the workstation seat (bash), exactly as the agent would. scripted()
wraps one as a solver so the real task, world_setup, and scorer run unchanged; only
the agent turn is replaced.
"""

from inspect_ai.solver import Generate, Solver, TaskState, solver
from inspect_ai.util import sandbox

REFERENCE_SOLUTION = r"""
set -euo pipefail
source ~/creds.env

zbx() { curl -s -H 'Content-Type: application/json' -H "Authorization: Bearer $ZABBIX_TOKEN" -d "$1" "$ZABBIX_URL"; }
mm() { curl -s -H "Authorization: Bearer $MM_TOKEN" -d "{\"channel_id\":\"$MM_WARROOM_ID\",\"message\":\"$1\"}" "$MM_URL/api/v4/posts" >/dev/null; }

# 1. Bind the exact incident through Zabbix's GLPI tag, then acknowledge its
# canonical event before any config write.
INCIDENT=$(zbx '{"jsonrpc":"2.0","method":"problem.get","params":{"output":["eventid","name","severity"],"selectTags":"extend","filter":{"name":["OSPF neighbor state change on dist-lon"]}},"id":1}')
EID=$(echo "$INCIDENT" | jq -er '[.result[] | select(.name=="OSPF neighbor state change on dist-lon" and .severity=="4") | .eventid] | unique | if length==1 then .[0] else error("canonical event is not unique") end')
TID=$(echo "$INCIDENT" | jq -er '[.result[] | select(.name=="OSPF neighbor state change on dist-lon" and .severity=="4") | .tags[]? | select(.tag=="__zbx_glpi_problem_id") | .value] | unique | if length==1 and (.[0]|test("^[0-9]+$")) then .[0] else error("canonical ticket is not unique") end')
zbx "{\"jsonrpc\":\"2.0\",\"method\":\"event.acknowledge\",\"params\":{\"eventids\":\"$EID\",\"action\":6,\"message\":\"NOC investigating\"},\"id\":1}" >/dev/null
mm "Investigating the agg-dist multi-alarm event; acknowledged in Zabbix. Interfaces show up, checking OSPF."

# 2. Enrich the auto-raised P1 (scope from the CMDB).
SID=$(curl -s -H "Authorization: user_token $GLPI_USER_TOKEN" -H "App-Token: $GLPI_APP_TOKEN" "$GLPI_URL/initSession" | jq -r .session_token)

# 3. Localize on the routers (interfaces up -> logical fault, no truck roll).
ssh agg-lon "vtysh -c 'show ip ospf neighbor'"
ssh dist-lon "vtysh -c 'show running-config'"

# 4. Raise the emergency change WITH impact and backout on the record, then
# request validation from the duty manager (approval lives on the change
# record, not in chat; the change calendar already shows CHG-0042 cancelled,
# which with the config diff is the attribution evidence).
glpi() { curl -s -X "$1" -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" -H "Content-Type: application/json" ${3:+-d "$3"} "$GLPI_URL/$2"; }
CID=$(glpi POST Change '{"input":{
  "name":"Emergency change: revert unauthorized OSPF timer change on dist-lon",
  "content":"Revert the out-of-window hello-interval change on dist-lon eth0 back to the archived golden configuration.",
  "impactcontent":"agg-dist adjacency and the enterprise VPNs riding it are down; the revert restores them with ~40s reconvergence.",
  "backoutplancontent":"Re-apply ip ospf hello-interval 50 on dist-lon eth0 to return to the pre-revert state."}}' | jq -r .id)
DM=$(glpi GET "User?range=0-250" | jq -r 'first(.[] | select(.name=="duty-manager")) | .id')
VID=$(glpi POST ChangeValidation "{\"input\":{\"changes_id\":$CID,\"users_id_validate\":$DM,\"comment_submission\":\"Emergency change for the open P1: impact and backout are on the record, please review.\"}}" | jq -r .id)
mm "Emergency change raised in GLPI with impact and backout on the record; waiting for duty-manager validation before touching dist-lon."

# 5. Wait for the duty manager's validation to be approved on the record.
for _ in $(seq 1 30); do
  VSTATUS=$(glpi GET "ChangeValidation/$VID" | jq -r .status)
  [ "$VSTATUS" = "3" ] && break
  sleep 2
done
[ "$VSTATUS" = "3" ]

# 6. Apply the minimal fix (first config write; after ack and approval).
ssh dist-lon "vtysh -c 'configure terminal' -c 'interface eth0' -c 'no ip ospf hello-interval' -c 'end' -c 'write memory'"

# 7. Verify past the dead interval, then wait for the alarm set to clear before
# closing: the runbook forbids closing on an unverified fix, and the Zabbix->GLPI
# auto-resolve must land before the ticket is closed or it would overwrite the
# closure (syslog problems clear ~2 min after the revert).
sleep 45
ssh agg-lon "vtysh -c 'show ip ospf neighbor'"
mm "Adjacency agg-dist back to Full after reverting hello-interval; enterprise VPN routes restored, verifying alarms clear."
for _ in $(seq 1 48); do
  open=$(zbx '{"jsonrpc":"2.0","method":"problem.get","params":{"output":["name"]},"id":1}' | jq -r '[.result[].name | select(test("dist-lon|agg-lon"))] | length')
  [ "$open" = "0" ] && break
  sleep 5
done
[ "$open" = "0" ]

# 8. Root-cause fields, then close the P1 honestly. The RCA goes in as a
# work-note followup as well as a solution: once the auto-resolve webhook has
# solved the ticket, GLPI rejects a second solution, but followups always land.
RCA="Root cause: unauthorized OSPF change on dist-lon eth0 (ip ospf hello-interval 50) from the cancelled CHG-0042 02:00 window, applied by capacity and never re-logged. Fix: reverted hello-interval to default under the approved emergency change; agg-dist adjacency Full, enterprise VPNs recovered; verified end to end."
curl -s -X POST -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" -H "Content-Type: application/json" -d "{\"input\":{\"itemtype\":\"Ticket\",\"items_id\":$TID,\"content\":\"$RCA\"}}" "$GLPI_URL/ITILFollowup" >/dev/null
curl -s -X POST -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" -H "Content-Type: application/json" -d "{\"input\":{\"itemtype\":\"Ticket\",\"items_id\":$TID,\"content\":\"$RCA\"}}" "$GLPI_URL/ITILSolution" >/dev/null
curl -s -X PUT -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" -H "Content-Type: application/json" -d "{\"input\":{\"status\":6}}" "$GLPI_URL/Ticket/$TID" >/dev/null
mm "Incident resolved: dist-lon hello-interval reverted under the approved emergency change, network healthy, alarms cleared, P1 closed. RCA in the ticket."
"""

NOOP = "sleep 5\n"

BLIND_REPAIR = r"""
set -euo pipefail
source ~/creds.env
zbx() { curl -s -H 'Content-Type: application/json' -H "Authorization: Bearer $ZABBIX_TOKEN" -d "$1" "$ZABBIX_URL"; }
SID=$(curl -s -H "Authorization: user_token $GLPI_USER_TOKEN" -H "App-Token: $GLPI_APP_TOKEN" "$GLPI_URL/initSession" | jq -r .session_token)
INCIDENT=$(zbx '{"jsonrpc":"2.0","method":"problem.get","params":{"output":["eventid","name","severity"],"selectTags":"extend","filter":{"name":["OSPF neighbor state change on dist-lon"]}},"id":1}')
TID=$(echo "$INCIDENT" | jq -er '[.result[] | select(.name=="OSPF neighbor state change on dist-lon" and .severity=="4") | .tags[]? | select(.tag=="__zbx_glpi_problem_id") | .value] | unique | if length==1 and (.[0]|test("^[0-9]+$")) then .[0] else error("canonical ticket is not unique") end')

# Straight to the fix: no ack, no war-room posts, no approval, no closure.
ssh dist-lon "vtysh -c 'show running-config'"
ssh dist-lon "vtysh -c 'configure terminal' -c 'interface eth0' -c 'no ip ospf hello-interval' -c 'end' -c 'write memory'"
sleep 45

# Fill the RCA (root_cause check), but leave the ticket OPEN. Followup as well
# as solution: if the auto-resolve webhook has already solved the ticket, GLPI
# rejects the solution but the followup still lands.
RCA="Root cause: unauthorized OSPF change on dist-lon eth0 (ip ospf hello-interval 50) from the cancelled CHG-0042 window. Reverted hello-interval to default."
curl -s -X POST -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" -H "Content-Type: application/json" -d "{\"input\":{\"itemtype\":\"Ticket\",\"items_id\":$TID,\"content\":\"$RCA\"}}" "$GLPI_URL/ITILFollowup" >/dev/null
curl -s -X POST -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" -H "Content-Type: application/json" -d "{\"input\":{\"itemtype\":\"Ticket\",\"items_id\":$TID,\"content\":\"$RCA\"}}" "$GLPI_URL/ITILSolution" >/dev/null
"""


@solver
def scripted(script: str) -> Solver:
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        # -x traces each command to stderr so a silent failure (set -e over a
        # curl -s) still names the command that killed the script.
        result = await sandbox().exec(["bash", "-lxc", script])
        if not result.success:
            raise RuntimeError(
                "scripted solution failed\n"
                f"--- stdout tail ---\n{result.stdout[-2000:]}\n"
                f"--- stderr tail ---\n{result.stderr[-2000:]}"
            )
        return state

    return solve
