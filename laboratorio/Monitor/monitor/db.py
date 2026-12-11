"""Base de datos (MariaDB en el servidor 10.20.23.10, o SQLite para pruebas).

Solo se escribe cuando hay cambios: el motor llama a estas funciones únicamente
cuando el diff produjo eventos (más una sincronización al arrancar).
"""
from datetime import datetime

from sqlalchemy import (Boolean, Column, DateTime, Index, Integer, MetaData, String, Table, Text,
                        UniqueConstraint, create_engine, delete, insert, select)

from . import config

engine = create_engine(config.DB_URL, pool_pre_ping=True, pool_recycle=3600)
meta = MetaData()

devices = Table(
    "devices", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("hostname", String(50), unique=True, nullable=False),
    Column("ip", String(45)),
    Column("tipo", String(20)),
    Column("router_id", String(45)),
    Column("estado", String(12)),
    Column("ultimo_contacto", DateTime),
)

links = Table(
    "links", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("subred", String(20), unique=True, nullable=False),
    Column("origen", String(50)), Column("intf_origen", String(50)),
    Column("destino", String(50)), Column("intf_destino", String(50)),
    Column("ancho_banda", String(20)),
    Column("estado", String(12)),
    Column("descubierto_por", String(10)),
    Column("actualizado", DateTime),
)

ospf_neighbors = Table(
    "ospf_neighbors", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("equipo", String(50), nullable=False),
    Column("vecino_id", String(45), nullable=False),
    Column("vecino_nombre", String(50)),
    Column("ip", String(45)),
    Column("interfaz", String(50), nullable=False),
    Column("estado", String(20)),
    Column("actualizado", DateTime),
    UniqueConstraint("equipo", "vecino_id", "interfaz"),
)

routing_table = Table(
    "routing_table", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("equipo", String(50), nullable=False),
    Column("red", String(20), nullable=False),
    Column("siguiente_salto", String(45), nullable=False),
    Column("interfaz", String(50), nullable=False),
    Column("costo", Integer),
    Column("activa", Boolean, default=True),
    Column("actualizado", DateTime),
    UniqueConstraint("equipo", "red", "siguiente_salto", "interfaz"),
)

events_log = Table(
    "events_log", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("fecha", DateTime, nullable=False),
    Column("equipo", String(50)),
    Column("evento", String(40)),
    Column("detalle", Text),
    Column("severidad", String(10)),
    Index("ix_events_fecha", "fecha"),
    Index("ix_events_equipo", "equipo"),
)


def crear_tablas():
    meta.create_all(engine)


def guardar_eventos(eventos):
    """Inserta los eventos y les agrega su id (lo usa el Bot para no repetir avisos)."""
    if not eventos:
        return []
    with engine.begin() as con:
        for e in eventos:
            e["id"] = con.execute(insert(events_log).values(**{k: e[k] for k in
                                  ("fecha", "equipo", "evento", "detalle", "severidad")})).inserted_primary_key[0]
    return eventos


def _sincronizar_equipo(con, nombre, eq, ahora):
    info = eq["info"]
    con.execute(delete(devices).where(devices.c.hostname == nombre))
    con.execute(insert(devices).values(hostname=nombre, ip=info["ip"], tipo=info["tipo"],
                                       router_id=info.get("router_id"), estado=eq["estado"],
                                       ultimo_contacto=eq["ultimo_contacto"]))
    datos = eq["datos"]
    if not datos:
        return
    con.execute(delete(ospf_neighbors).where(ospf_neighbors.c.equipo == nombre))
    for v in datos["ospf"].values():
        con.execute(insert(ospf_neighbors).values(
            equipo=nombre, vecino_id=v["vecino_id"], vecino_nombre=config.RID_A_NOMBRE.get(v["vecino_id"]),
            ip=v["ip"], interfaz=v["interfaz"], estado=v["estado"], actualizado=ahora))
    con.execute(delete(routing_table).where(routing_table.c.equipo == nombre))
    for red, saltos in datos["rutas"].items():
        for s in saltos:
            con.execute(insert(routing_table).values(equipo=nombre, red=red, activa=True, actualizado=ahora, **s))


def _sincronizar_enlaces(con, enlaces, ahora):
    con.execute(delete(links))
    for l in enlaces.values():
        con.execute(insert(links).values(
            subred=l["subred"], origen=l["origen"], intf_origen=l["intf_origen"], destino=l["destino"],
            intf_destino=l["intf_destino"], ancho_banda=l["ancho_banda"], estado=l["estado"],
            descubierto_por=l["descubierto_por"], actualizado=l["desde"] or ahora))


def sincronizar(estado, eventos=None, todo=False):
    """Guarda el estado actual solo de lo que cambió (o todo, al arrancar)."""
    if not todo and not eventos:
        return
    ahora = datetime.now().replace(microsecond=0)
    equipos = set(estado.equipos) if todo else {e["equipo"] for e in eventos}
    with engine.begin() as con:
        for nombre in equipos & set(estado.equipos):
            _sincronizar_equipo(con, nombre, estado.equipos[nombre], ahora)
        if todo or any(e["evento"].startswith(("ENLACE_", "EQUIPO_")) for e in eventos):
            _sincronizar_enlaces(con, estado.enlaces, ahora)


def cargar_estado():
    """Lee el último estado guardado, para que al reiniciar el Monitor se comparen las nuevas
    lecturas contra lo que había antes y no se pierdan los cambios ocurridos mientras estuvo apagado."""
    with engine.connect() as con:
        return {
            "devices": [dict(f._mapping) for f in con.execute(select(devices))],
            "links": [dict(f._mapping) for f in con.execute(select(links))],
            "ospf": [dict(f._mapping) for f in con.execute(select(ospf_neighbors))],
            "rutas": [dict(f._mapping) for f in con.execute(select(routing_table).where(routing_table.c.activa))],
        }


def consultar_eventos(desde=None, hasta=None, equipo=None, tipo=None, severidad=None,
                      desde_id=None, limite=100, orden="desc"):
    q = select(events_log)
    if desde:
        q = q.where(events_log.c.fecha >= desde)
    if hasta:
        q = q.where(events_log.c.fecha <= hasta)
    if equipo:
        q = q.where(events_log.c.equipo == equipo)
    if tipo:
        q = q.where(events_log.c.evento.like(f"{tipo.upper()}%"))
    if severidad:
        q = q.where(events_log.c.severidad == severidad.upper())
    if desde_id is not None:
        q = q.where(events_log.c.id > desde_id)
    q = q.order_by(events_log.c.id.asc() if orden == "asc" else events_log.c.id.desc()).limit(limite)
    with engine.connect() as con:
        return [dict(f._mapping) for f in con.execute(q)]


# El backend legado sigue intacto para SQLite y MariaDB.
ES_POSTGRES = engine.dialect.name == "postgresql"

if ES_POSTGRES:
    from .db_postgres import Postgres

    _postgres = Postgres(engine)
    crear_tablas = _postgres.crear_tablas
    cargar_estado = _postgres.cargar_estado
    consultar_eventos = _postgres.consultar_eventos


def guardar_ciclo(estado, lecturas, eventos, inicio, fin, todo=False):
    if ES_POSTGRES:
        return _postgres.guardar_ciclo(estado, lecturas, eventos, inicio, fin)
    guardar_eventos(eventos)
    sincronizar(estado, eventos, todo=todo)
    return eventos
