"""One-shot seat seeder: publish the episode's work order, warm the WebUI.

Selects the customer request by the SAMPLE_DOMAIN env var (domains are unique
across the operator's requests) and writes only its public fields to
/seat/order.json for the Customer tab. The hidden SLA bounds never leave this
process. Then polls the WebUI until it serves, so the first human click does
not land on a cold Next.js compile.
"""

import json
import os
import time
import urllib.error
import urllib.request

REQUESTS = "/operator/service_requests.json"
OUT = "/seat/order.json"
WEBUI = "http://webui:3000/"


def main() -> None:
    data = json.load(open(REQUESTS))
    domain = os.environ.get("SAMPLE_DOMAIN", "")
    match = next((r for r in data["requests"] if r["domain"] == domain), None)
    order = {
        "operator": data["operator"],
        "id": match["id"] if match else None,
        "domain": domain or None,
        "work_order": match["work_order"] if match else None,
    }
    with open(OUT, "w") as f:
        json.dump(order, f)
    print(f"order published: {order['id']}")

    deadline = time.time() + 180
    while time.time() < deadline:
        try:
            urllib.request.urlopen(WEBUI, timeout=5)
            print("webui warm")
            return
        except urllib.error.HTTPError:
            print("webui warm")
            return
        except OSError:
            time.sleep(3)
    print("webui not reachable; seat starts anyway")


if __name__ == "__main__":
    main()
