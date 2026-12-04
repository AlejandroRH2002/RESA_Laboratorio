"""API REST del servidor Monitor (10.20.23.6).

Arranque:  uvicorn monitor.api:app --host 0.0.0.0 --port 8000
Documentación interactiva (Swagger): http://IP:8000/docs

Todas las rutas /api/v1/* (menos /health) piden el encabezado  X-API-Key: <API_KEY>.
"""
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Security
from fastapi.security import APIKeyHeader

from . import config, consola, db
from .motor import Motor

consola.configurar()
motor = Motor()


@asynccontextmanager
async def ciclo_de_vida(app):
    motor.iniciar()
    yield
    motor.parar()


app = FastAPI(title="Monitor OSPF - Sede Mérida", version="1.0", lifespan=ciclo_de_vida)
_llave = APIKeyHeader(name="X-API-Key", auto_error=False)


def autenticar(llave: Optional[str] = Security(_llave)):
    if llave != config.API_KEY:
        raise HTTPException(status_code=401, detail="API Key inválida o faltante")


@app.get("/api/v1/health")
def health():
    """Sin autenticación: la usa el Bot para saber si el Monitor sigue vivo."""
    ultimo = motor.estado.ultimo_ciclo
    return {
        "estado": "ok",
        "modo": config.MODO,
        "ultimo_ciclo": ultimo,
        "segundos_desde_ultimo_ciclo": (datetime.now() - ultimo).total_seconds() if ultimo else None,
        "intervalo": config.INTERVALO,
        "duracion_ultimo_ciclo": round(motor.duracion, 2),
    }


@app.get("/api/v1/topology", dependencies=[Depends(autenticar)])
def topology():
    """Nodos y enlaces con estado UP/DOWN, ancho de banda y subred.
    Los campos id/title/subTitle/mainStat/source/target/color sirven directo para el panel Node Graph de Grafana."""
    return motor.estado.topologia()


@app.get("/api/v1/routes", dependencies=[Depends(autenticar)])
def routes(equipo: Optional[str] = None):
    """Rutas OSPF activas por equipo: red, siguiente salto, interfaz de salida y costo."""
    return motor.estado.rutas(equipo)


@app.get("/api/v1/ospf", dependencies=[Depends(autenticar)])
def ospf(equipo: Optional[str] = None):
    """Vecinos OSPF por equipo y su estado."""
    return motor.estado.ospf(equipo)


@app.get("/api/v1/events", dependencies=[Depends(autenticar)])
def events(
    desde: Optional[datetime] = Query(None, description="Ej. 2026-12-02 o 2026-12-02T10:00:00"),
    hasta: Optional[datetime] = None,
    equipo: Optional[str] = None,
    tipo: Optional[str] = Query(None, description="Prefijo del evento: ENLACE, OSPF, RUTA, EQUIPO, CONFIG, INTERFAZ"),
    severidad: Optional[str] = Query(None, description="INFO, WARNING o CRITICAL"),
    desde_id: Optional[int] = Query(None, description="Solo eventos con id mayor (lo usa el Bot)"),
    limite: int = Query(100, le=1000),
    orden: str = Query("desc", pattern="^(asc|desc)$"),
):
    """Bitácora de cambios, del más reciente al más antiguo (orden=asc para lo contrario)."""
    return db.consultar_eventos(desde, hasta, equipo, tipo, severidad, desde_id, limite, orden)
