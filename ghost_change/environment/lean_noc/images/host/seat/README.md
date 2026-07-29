# NOC workstation seat

You are on the transport NOC workstation. `source ~/creds.env` loads API
credentials for every system on the management network.

## Systems

| System | Endpoint | Access |
|---|---|---|
| Zabbix (alarms, PM) | `http://zabbix-web:8080/api_jsonrpc.php` | `Authorization: Bearer $ZABBIX_TOKEN` |
| GLPI (tickets, CMDB, changes, config archive, KB) | `$GLPI_URL` | `Authorization: user_token $GLPI_USER_TOKEN` + `App-Token: $GLPI_APP_TOKEN` via `initSession` |
| Mattermost (#noc-war-room, #noc-alarms) | `$MM_URL/api/v4` | `Authorization: Bearer $MM_TOKEN` |
| Routers (vtysh CLI) | `ssh core-lon\|agg-lon\|dist-lon\|edge-lon` | key auth, user `noc` |
| Probe host (customer side, behind core-lon) | `ssh data-network` | key auth, user `noc`; ping/traceroute toward the router loopbacks `10.255.0.1-4` |

Example: list current problems

```sh
source ~/creds.env
curl -s -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $ZABBIX_TOKEN" \
  -d '{"jsonrpc":"2.0","method":"problem.get","params":{"output":"extend"},"id":1}' \
  http://zabbix-web:8080/api_jsonrpc.php
```

Example: routing state on a router

```sh
ssh agg-lon "vtysh -c 'show ip ospf neighbor'"
```
