import json
import os
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = os.environ.get("MOCK_API_URL", "http://127.0.0.1:8000")
KEY = os.environ["MOCK_API_KEY"]


def call(path, method="GET", status=200, key=KEY, **params):
    query = "?" + urlencode(params) if params else ""
    request = Request(BASE + path + query, method=method, headers={"X-API-Key": key})
    try:
        with urlopen(request, timeout=5) as response:
            assert response.status == status, (path, response.status)
            return json.load(response)
    except HTTPError as error:
        assert error.code == status, (path, error.code, error.read())


def api(name, **params):
    return call("/api/v1/" + name, **params)


def simulate(name):
    call("/simulation/" + name, method="POST")


def main_link():
    return next(link for link in api("topology")["links"] if link["id"] == "principal")


def active_for(device):
    return [route["link_id"] for route in api("routes", device=device)["routes"] if route["status"] == "ACTIVE"]


simulate("normal")
try:
    call("/api/v1/topology", status=401, key="incorrecta")
    assert len(api("topology")["nodes"]) == 4
    assert len(api("topology")["links"]) == 5
    assert main_link()["status"] == "UP"
    assert active_for("uady") == ["principal"]
    assert not api("events")["events"]
    simulate("failure")
    simulate("failure")
    assert main_link()["status"] == "DOWN" and main_link()["recent_change"]
    assert active_for("uady") == ["respaldo"]
    incidents = api("events", type="LINK_DOWN", device="periferico", since="2020-01-01T00:00:00Z")["events"]
    assert len(incidents) == 1 and incidents[0]["severity"] == "CRITICAL"
    assert not api("events", until="2020-01-01T00:00:00Z")["events"]
    assert len(api("events", type="ADJACENCY_DOWN")["events"]) == 1
    simulate("recovery")
    assert main_link()["status"] == "UP" and main_link()["recent_change"]
    assert active_for("periferico") == ["principal"]
    assert len(api("events", type="LINK_UP")["events"]) == 1
    simulate("discovery")
    simulate("discovery")
    assert len(api("topology")["nodes"]) == 5 and len(api("topology")["links"]) == 6
    simulate("outage")
    for name in ("topology", "routes", "events"):
        call("/api/v1/" + name, status=503)
    simulate("restore")
    assert len(api("topology")["links"]) == 6
    simulate("stale")
    from datetime import datetime, timedelta, timezone
    sampled = datetime.fromisoformat(api("topology")["collected_at"])
    assert datetime.now(timezone.utc) - sampled > timedelta(minutes=4)
    simulate("empty")
    assert api("topology")["nodes"] == []
    assert api("routes")["routes"] == []
    assert api("events")["events"] == []
finally:
    simulate("normal")
print("Escenarios REST y autenticación correctos.")
