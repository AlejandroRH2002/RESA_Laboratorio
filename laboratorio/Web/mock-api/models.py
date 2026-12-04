from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field


class Device(BaseModel):
    id: str
    name: str
    type: str


class Link(BaseModel):
    id: str
    source: str
    target: str
    source_interface: str | None = None
    target_interface: str | None = None
    bandwidth_mbps: int | None = Field(default=None, gt=0)
    subnet: str | None = None
    status: Literal["UP", "DOWN", "UNKNOWN"]
    last_change: AwareDatetime | None = None
    recent_change: bool = False


class Route(BaseModel):
    device: str
    destination: str
    next_hop: str | None = None
    interface: str | None = None
    cost: int | None = Field(default=None, ge=0)
    protocol: Literal["OSPF"]
    status: Literal["ACTIVE", "STANDBY", "INACTIVE"]
    link_id: str | None = None


class Event(BaseModel):
    id: str
    timestamp: AwareDatetime
    device: str
    type: str
    description: str
    severity: Literal["CRITICAL", "WARNING", "INFO"]
    current_status: str | None = None


class Snapshot(BaseModel):
    collected_at: AwareDatetime
    simulated: bool = False


class Topology(Snapshot):
    nodes: list[Device]
    links: list[Link]


class Routes(Snapshot):
    routes: list[Route]


class Events(Snapshot):
    events: list[Event]


Scenario = Literal["normal", "failure", "recovery", "discovery", "outage", "restore", "stale", "empty"]
