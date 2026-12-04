import json
import os
import sys
from pathlib import Path
from base64 import b64encode
from urllib.error import HTTPError
from urllib.request import Request, urlopen

config = json.load(sys.stdin)
env = config["services"]["grafana"]["environment"]
encoded = b64encode(
    f"{env['GF_SECURITY_ADMIN_USER']}:{env['GF_SECURITY_ADMIN_PASSWORD']}".encode()
).decode()
port = next(port["published"] for port in config["services"]["grafana"]["ports"] if port["target"] == 3000)
base = os.environ.get("GRAFANA_TEST_URL", f"http://127.0.0.1:{port}")


def call(path, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = Request(base + path, data=body, headers={
        "Authorization": f"Basic {encoded}",
        "Content-Type": "application/json",
    })
    try:
        with urlopen(req, timeout=20) as result:
            return json.load(result)
    except HTTPError as error:
        sys.exit(f"Grafana {path}: HTTP {error.code} {error.read().decode()[:1500]}")


assert call("/api/health")["database"] == "ok"
panel = json.loads((Path(__file__).resolve().parents[1] / "grafana/panel/plugin.json").read_text(encoding="utf-8"))
for plugin, version in (("yesoreyeram-infinity-datasource", "3.8.0"), (panel["id"], panel["info"]["version"])):
    assert call(f"/api/plugins/{plugin}/settings")["info"]["version"] == version, plugin
source = call("/api/datasources/uid/monitor-ospf")
assert source["type"] == "yesoreyeram-infinity-datasource"
assert source["secureJsonFields"]["httpHeaderValue1"]
dashboard = call("/api/dashboards/uid/ospf-monitor")["dashboard"]
assert dashboard["refresh"] == "10s"
assert dashboard["panels"][0]["type"] == "ospf-network-panel"
targets = [dict(query, intervalMs=10000, maxDataPoints=500) for query in dashboard["panels"][0]["targets"]]
results = call("/api/ds/query", {"from": "now-24h", "to": "now", "queries": targets})["results"]
for ref, fields in (("A", ("nodes", "links")), ("B", ("routes",)), ("C", ("events",))):
    result = results[ref]
    assert result.get("status", 200) == 200 and not result.get("error"), result
    frame = result["frames"][0]
    assert frame["schema"]["refId"] == ref
    index = next(i for i, field in enumerate(frame["schema"]["fields"]) if field["name"] == "payload")
    snapshot = json.loads(frame["data"]["values"][index][0])
    assert snapshot["simulated"] and all(isinstance(snapshot[field], list) for field in fields), snapshot
print("Grafana, plugins, aprovisionamiento y consultas reales Infinity A/B/C correctos.")
