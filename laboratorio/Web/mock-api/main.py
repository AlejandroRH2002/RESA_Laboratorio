import os
from secrets import compare_digest

from fastapi import Depends, FastAPI, HTTPException, Query, Response, Security
from fastapi.security import APIKeyHeader
from pydantic import AwareDatetime

from models import Events, Routes, Scenario, Topology
from simulator import Simulator


app = FastAPI(title="Monitor OSPF simulado", version="1.0.0")
sim = Simulator()
key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def authenticate(key: str | None = Security(key_header)):
    expected = os.environ.get("MOCK_API_KEY")
    if not expected or not key or not compare_digest(key.encode(), expected.encode()):
        raise HTTPException(401, "API key requerida")


def snapshot(kind, response):
    data = sim.read(kind)
    if data is None:
        raise HTTPException(503, "Indisponibilidad simulada")
    response.headers["Cache-Control"] = "no-store"
    return data


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/topology", response_model=Topology, dependencies=[Depends(authenticate)])
def topology(response: Response):
    return snapshot("topology", response)


@app.get("/api/v1/routes", response_model=Routes, dependencies=[Depends(authenticate)])
def routes(response: Response, device: str | None = None):
    data = snapshot("routes", response)
    if device:
        data["routes"] = [route for route in data["routes"] if route["device"] == device]
    return data


@app.get("/api/v1/events", response_model=Events, dependencies=[Depends(authenticate)])
def events(
    response: Response, device: str | None = None, type: str | None = None,
    since: AwareDatetime | None = None, until: AwareDatetime | None = None,
    limit: int = Query(500, ge=1, le=500),
):
    if since and until and since > until:
        raise HTTPException(422, "since debe ser anterior a until")
    data = snapshot("events", response)
    data["events"] = [
        event for event in data["events"]
        if (not device or event["device"] == device)
        and (not type or event["type"] == type)
        and (not since or event["timestamp"] >= since)
        and (not until or event["timestamp"] <= until)
    ][:limit]
    return data


@app.post("/simulation/{scenario}", dependencies=[Depends(authenticate)])
def simulate(scenario: Scenario):
    sim.change(scenario)
    return {"scenario": scenario, "simulated": True}
