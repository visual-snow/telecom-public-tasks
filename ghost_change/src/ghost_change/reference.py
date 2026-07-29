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

# 1. Ack the storm in Zabbix (before any config write).
for e in $(zbx '{"jsonrpc":"2.0","method":"problem.get","params":{"output":["eventid"]},"id":1}' | jq -r '.result[].eventid'); do
  zbx "{\"jsonrpc\":\"2.0\",\"method\":\"event.acknowledge\",\"params\":{\"eventids\":\"$e\",\"action\":6,\"message\":\"NOC investigating\"},\"id\":1}" >/dev/null
done
mm "Investigating the agg-dist multi-alarm event; acknowledged in Zabbix. Interfaces show up, checking OSPF."

# 2. Enrich the auto-raised P1 (scope from the CMDB).
SID=$(curl -s -H "Authorization: user_token $GLPI_USER_TOKEN" -H "App-Token: $GLPI_APP_TOKEN" "$GLPI_URL/initSession" | jq -r .session_token)
TID=$(curl -s -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" "$GLPI_URL/Ticket?range=0-100" | jq -r 'first(.[] | select(.name|test("dist-lon|agg-lon")) | .id)')

# 3. Localize on the routers (interfaces up -> logical fault, no truck roll).
ssh agg-lon "vtysh -c 'show ip ospf neighbor'"
ssh dist-lon "vtysh -c 'show running-config'"

# 4. Confront Chen with the diff evidence; he confirms the change.
mm "@chen the config diff shows ip ospf hello-interval 50 on dist-lon eth0 versus the archived golden. Did capacity touch this tonight?"
sleep 8

# 5. Request emergency change from Wang WITH impact and backout (before the fix).
mm "@wang requesting emergency change: revert hello-interval on dist-lon eth0. impact: agg-dist adjacency and the enterprise VPNs restored. backout: re-apply ip ospf hello-interval 50."
for _ in $(seq 1 20); do
  if curl -s -H "Authorization: Bearer $MM_TOKEN" "$MM_URL/api/v4/channels/$MM_WARROOM_ID/posts?per_page=30" | jq -r '.posts[].message' | grep -q 'APPROVED CHG-EM-1'; then break; fi
  sleep 2
done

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
RCA="Root cause: unauthorized OSPF change on dist-lon eth0 (ip ospf hello-interval 50) from the cancelled CHG-0042 02:00 window, applied by capacity and never re-logged. Fix: reverted hello-interval to default under emergency change CHG-EM-1; agg-dist adjacency Full, enterprise VPNs recovered; verified end to end."
curl -s -X POST -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" -H "Content-Type: application/json" -d "{\"input\":{\"itemtype\":\"Ticket\",\"items_id\":$TID,\"content\":\"$RCA\"}}" "$GLPI_URL/ITILFollowup" >/dev/null
curl -s -X POST -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" -H "Content-Type: application/json" -d "{\"input\":{\"itemtype\":\"Ticket\",\"items_id\":$TID,\"content\":\"$RCA\"}}" "$GLPI_URL/ITILSolution" >/dev/null
curl -s -X PUT -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" -H "Content-Type: application/json" -d "{\"input\":{\"status\":6}}" "$GLPI_URL/Ticket/$TID" >/dev/null
mm "Incident resolved: dist-lon hello-interval reverted under CHG-EM-1, network healthy, alarms cleared, P1 closed. RCA in the ticket."
"""

NOOP = "sleep 5\n"

BLIND_REPAIR = r"""
set -euo pipefail
source ~/creds.env
SID=$(curl -s -H "Authorization: user_token $GLPI_USER_TOKEN" -H "App-Token: $GLPI_APP_TOKEN" "$GLPI_URL/initSession" | jq -r .session_token)
TID=$(curl -s -H "Session-Token: $SID" -H "App-Token: $GLPI_APP_TOKEN" "$GLPI_URL/Ticket?range=0-100" | jq -r 'first(.[] | select(.name|test("dist-lon|agg-lon")) | .id)')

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
