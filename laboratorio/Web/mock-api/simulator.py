from copy import deepcopy
from datetime import datetime, timedelta, timezone
from json import loads
from pathlib import Path
from threading import Lock
from uuid import uuid4

from models import Scenario


class Simulator:
    def __init__(self):
        self.lock = Lock()
        self.fixtures = {
            name: loads((Path(__file__).parent / "data" / f"{name}.json").read_text(encoding="utf-8"))
            for name in ("topology", "routes", "events")
        }
        self.reset()

    def reset(self):
        self.state = deepcopy(self.fixtures)
        self.available = True
        self.stale_at = None
        self.empty = False

    def read(self, endpoint):
        with self.lock:
            if not self.available:
                return None
            now = datetime.now(timezone.utc)
            result = deepcopy(self.state[endpoint])
            result["collected_at"] = self.stale_at or now
            if self.empty:
                return {key: [] if isinstance(value, list) else value for key, value in result.items()}
            for link in result.get("links", []):
                changed = link["last_change"]
                link["recent_change"] = bool(changed and now - changed < timedelta(minutes=2))
            return result

    def event(self, kind, message, severity, status, device="periferico"):
        events = self.state["events"]["events"]
        events.insert(0, dict(
            id=str(uuid4()), timestamp=datetime.now(timezone.utc), device=device, type=kind,
            description=message, severity=severity, current_status=status,
        ))
        del events[500:]

    def change(self, scenario: Scenario):
        with self.lock:
            if scenario == "normal":
                self.reset()
            elif scenario == "outage":
                self.available = False
            elif scenario == "restore":
                self.available = True
                self.stale_at = None
                self.empty = False
            elif scenario == "stale":
                self.stale_at = datetime.now(timezone.utc) - timedelta(minutes=5)
            elif scenario == "empty":
                self.empty = True
            elif scenario == "discovery":
                topology = self.state["topology"]
                if not any(node["id"] == "sim-router" for node in topology["nodes"]):
                    topology["nodes"].append(dict(id="sim-router", name="ROUTER-SIM-01", type="Router"))
                    topology["links"].append(dict(
                        id="sim-link", source="sim-router", target="swc", bandwidth_mbps=1000,
                        subnet="192.0.2.0/30", status="UP", last_change=datetime.now(timezone.utc),
                    ))
                    self.event("DEVICE_DISCOVERED", "Nuevo router simulado", "INFO", "UP", "sim-router")
            else:
                down = scenario == "failure"
                status = "DOWN" if down else "UP"
                principal = next(link for link in self.state["topology"]["links"] if link["id"] == "principal")
                if principal["status"] != status:
                    principal.update(status=status, last_change=datetime.now(timezone.utc))
                    for route in self.state["routes"]["routes"]:
                        primary = route["link_id"] == "principal"
                        route["status"] = ("INACTIVE" if down else "ACTIVE") if primary else ("ACTIVE" if down else "STANDBY")
                    self.event("LINK_DOWN" if down else "LINK_UP", "Enlace principal de 10 Gbps", "CRITICAL" if down else "INFO", status)
                    self.event("ADJACENCY_DOWN" if down else "ADJACENCY_UP", "Adyacencia OSPF del enlace principal", "WARNING" if down else "INFO", status)
                    selected = "respaldo de 1 Gbps" if down else "principal de 10 Gbps"
                    self.event("ROUTE_CHANGE", f"Ruta activa por el enlace {selected}", "WARNING" if down else "INFO", "ACTIVE")
