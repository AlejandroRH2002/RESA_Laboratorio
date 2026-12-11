"""Persistencia PostgreSQL para la migración 001 del esquema ospf.

No crea ni elimina objetos. Una transacción por ciclo guarda observaciones y
eventos antes de notificarlos. SQLite conserva su backend anterior.
"""
import ipaddress
import json
import logging
from datetime import datetime, timezone

from sqlalchemy import text

from . import config

log = logging.getLogger(__name__)
SEVERIDADES = {"CRITICAL": 2, "WARNING": 4, "INFO": 6}
ESTADOS = {"UP": "REACHABLE", "DOWN": "UNREACHABLE"}
ESTADOS_INV = {v: k for k, v in ESTADOS.items()}
OSPF_ESTADOS = {"DOWN", "ATTEMPT", "INIT", "2-WAY", "EXSTART",
                "EXCHANGE", "LOADING", "FULL", "UNKNOWN"}
TABLAS = {"devices", "interfaces", "links", "collection_cycles",
          "device_collections", "interface_observations", "link_history",
          "ospf_neighbors", "routing_table", "events_log"}
VISTAS = {"v_collection_freshness", "v_current_interfaces",
          "v_current_ospf_neighbors", "v_current_routes",
          "v_current_topology", "v_recent_events"}


def _sql(con, sql, **params):
    return con.execute(text(sql), params)


def _utc(value):
    # El motor histórico usa fechas locales sin zona horaria.
    return value.astimezone(timezone.utc) if value is not None else None


def _local(value):
    return value.astimezone().replace(tzinfo=None) if value is not None else None


def _ip(value):
    try:
        return str(ipaddress.ip_address(value))
    except (ValueError, TypeError):
        return None


def _red(value):
    return str(ipaddress.ip_network(value, strict=False))


def _bps(value):
    partes = str(value or "").split()
    unidades = {"bps": 1, "kbps": 1000, "mbps": 1000000, "gbps": 1000000000}
    try:
        n = int(float(partes[0]) * unidades[partes[1].lower()])
        return n if n > 0 else None
    except (IndexError, KeyError, ValueError, OverflowError):
        return None


def _velocidad(value):
    if not value:
        return "desconocida"
    for unidad, escala in (("Gbps", 1000000000), ("Mbps", 1000000), ("Kbps", 1000)):
        if value >= escala:
            return f"{value / escala:g} {unidad}"
    return f"{value} bps"


def _tipo(info):
    declarado = info.get("device_type")
    if declarado in {"ROUTER", "SWITCH", "FIREWALL", "SERVER"}:
        return declarado
    if info["tipo"] == "opnsense":
        return "FIREWALL"
    if info["nombre"].upper().startswith(("SW", "SWITCH")):
        return "SWITCH"
    return "ROUTER"


def _ips(info, subred):
    ip = _ip(info.get("ip"))
    if not ip:
        return []
    if subred:
        red = ipaddress.ip_network(subred, strict=False)
        if ipaddress.ip_address(ip) in red:
            return [f"{ip}/{red.prefixlen}"]
    return [ip]


class Postgres:
    def __init__(self, engine):
        self.engine = engine

    def crear_tablas(self):
        # Un esquema de producción no debe recibir datos de los mocks.
        with self.engine.connect() as con:
            nombre = _sql(con, "SELECT current_database()").scalar_one()
            if config.MODO != "ssh":
                if config.MODO != "simulado" or not nombre.endswith("_test"):
                    raise RuntimeError("Simulación PostgreSQL solo permitida en una BD terminada en _test")
                if config.env("PG_ALLOW_SIMULATED") != "1":
                    raise RuntimeError("La prueba PostgreSQL requiere PG_ALLOW_SIMULATED=1")
                if config.CONFIGS_REMOTE or config.BOT_WEBHOOK_URL:
                    raise RuntimeError("Desactiva el remoto de respaldos y el webhook para la prueba")
            elif nombre.endswith("_test"):
                raise RuntimeError("No se permite monitoreo real en la BD de prueba")
            existentes = {r[0] for r in _sql(con, """
                SELECT table_name FROM information_schema.tables WHERE table_schema='ospf'
            """)}
            faltan = (TABLAS | VISTAS) - existentes
            if faltan:
                raise RuntimeError("Faltan objetos de la migración 001: " + ", ".join(sorted(faltan)))
            for tabla in sorted(TABLAS):
                permisos = ("SELECT", "INSERT", "UPDATE") if tabla in {
                    "devices", "interfaces", "links", "collection_cycles", "device_collections"
                } else ("SELECT", "INSERT")
                for permiso in permisos:
                    if not _sql(con, "SELECT has_table_privilege(:tabla, :permiso)",
                                tabla="ospf." + tabla, permiso=permiso).scalar_one():
                        raise RuntimeError(f"Falta permiso {permiso} en ospf.{tabla}")
            for vista in sorted(VISTAS):
                if not _sql(con, "SELECT has_table_privilege(:tabla, 'SELECT')",
                            tabla="ospf." + vista).scalar_one():
                    raise RuntimeError(f"Falta permiso SELECT en ospf.{vista}")
            # Las secuencias de identidad requieren acceso según la migración.
            sin_permiso = _sql(con, """
                SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname='ospf' AND c.relkind='S'
                  AND CASE WHEN c.relkind = 'S'
                           THEN NOT has_sequence_privilege(c.oid, 'USAGE')
                           ELSE false END
            """).scalars().all()
            if sin_permiso:
                raise RuntimeError("Falta USAGE en secuencias de ospf")

    def guardar_ciclo(self, estado, lecturas, eventos, inicio, fin):
        correctos = {n for n, d in lecturas.items() if isinstance(d, dict)}
        total = len(estado.equipos)
        status = "COMPLETED" if len(correctos) == total else ("PARTIAL" if correctos else "FAILED")
        ids_eventos = []
        with self.engine.begin() as con:
            ciclo = _sql(con, """
                INSERT INTO ospf.collection_cycles (started_at)
                VALUES (:inicio) RETURNING cycle_id
            """, inicio=_utc(inicio)).scalar_one()

            ids, interfaces = {}, {}
            # Primero todo el inventario, para resolver las FK de vecinos y enlaces.
            for nombre, eq in estado.equipos.items():
                info = eq["info"]
                ids[nombre] = _sql(con, """
                    INSERT INTO ospf.devices
                        (hostname,management_ip,router_id,device_type,vendor,status,last_seen)
                    VALUES (:nombre,CAST(:ip AS inet),CAST(:rid AS inet),:tipo,:vendor,:estado,:visto)
                    ON CONFLICT (management_ip) DO UPDATE SET
                        hostname=EXCLUDED.hostname, router_id=EXCLUDED.router_id,
                        device_type=EXCLUDED.device_type, vendor=EXCLUDED.vendor,
                        status=EXCLUDED.status, last_seen=EXCLUDED.last_seen
                    RETURNING device_id
                """, nombre=nombre, ip=str(ipaddress.ip_address(info["ip"])),
                    rid=_ip(info.get("router_id")), tipo=_tipo(info),
                    vendor="OPNsense" if info["tipo"] == "opnsense" else "Cisco",
                    estado=ESTADOS.get(eq["estado"], "UNKNOWN"),
                    visto=_utc(eq["ultimo_contacto"])).scalar_one()

            def interfaz(nombre, intf):
                if nombre not in ids or not intf or intf == "?":
                    return None
                clave = (nombre, intf)
                if clave not in interfaces:
                    interfaces[clave] = _sql(con, """
                        INSERT INTO ospf.interfaces (device_id,interface_name)
                        VALUES (:device,:intf)
                        ON CONFLICT (device_id,interface_name) DO UPDATE
                        SET interface_name=EXCLUDED.interface_name
                        RETURNING interface_id
                    """, device=ids[nombre], intf=intf).scalar_one()
                return interfaces[clave]

            for nombre, eq in estado.equipos.items():
                res = lecturas.get(nombre)
                ok = nombre in correctos
                opnsense = eq["info"]["tipo"] == "opnsense"
                resultado = "SUCCESS" if ok else "FAILED"
                coleccion = _sql(con, """
                    INSERT INTO ospf.device_collections
                      (cycle_id,device_id,started_at,finished_at,connection_status,
                       interfaces_status,neighbors_status,routes_status,discovery_status,error_message)
                    VALUES (:ciclo,:device,:inicio,:fin,:conexion,:intfs,:vecinos,:rutas,:discovery,:error)
                    RETURNING collection_id
                """, ciclo=ciclo, device=ids[nombre], inicio=_utc(inicio), fin=_utc(fin),
                    conexion=resultado, intfs="NOT_ATTEMPTED" if opnsense else resultado,
                    vecinos=resultado, rutas=resultado,
                    discovery="NOT_ATTEMPTED" if opnsense else resultado,
                    error=None if ok else type(res).__name__).scalar_one()
                if not ok:
                    continue  # no convertir datos antiguos en observaciones nuevas

                for intf, info in res["interfaces"].items():
                    iid = interfaz(nombre, intf)
                    if iid is None:
                        raise ValueError("Interfaz observada sin nombre")
                    est = info["estado"]
                    admin = {"UP": "UP", "ADMIN_DOWN": "DOWN"}.get(est, "UNKNOWN")
                    oper = {"UP": "UP", "DOWN": "DOWN", "ADMIN_DOWN": "DOWN"}.get(est, "UNKNOWN")
                    _sql(con, """
                        INSERT INTO ospf.interface_observations
                          (collection_id,device_id,interface_id,administrative_status,
                           operational_status,ip_addresses)
                        VALUES (:col,:dev,:intf,:admin,:oper,CAST(:ips AS inet[]))
                    """, col=coleccion, dev=ids[nombre], intf=iid,
                        admin=admin, oper=oper, ips=_ips(info, res["subredes"].get(intf)))

                # La interfaz puede aparecer únicamente en rutas, CDP o FRR.
                for intf in res["subredes"]:
                    interfaz(nombre, intf)
                for v in res["ospf"].values():
                    iid = interfaz(nombre, v["interfaz"])
                    rid = _ip(v["vecino_id"])
                    if iid is None or not rid or ipaddress.ip_address(rid).version != 4:
                        raise ValueError("Vecino OSPF sin interfaz o router-id IPv4 válido")
                    vecino = config.RID_A_NOMBRE.get(rid)
                    est = v["estado"].upper()
                    _sql(con, """
                        INSERT INTO ospf.ospf_neighbors
                          (collection_id,device_id,interface_id,neighbor_device_id,
                           neighbor_router_id,neighbor_address,state)
                        VALUES (:col,:dev,:intf,:vecino,CAST(:rid AS inet),CAST(:ip AS inet),:estado)
                        ON CONFLICT DO NOTHING
                    """, col=coleccion, dev=ids[nombre], intf=iid, vecino=ids.get(vecino),
                        rid=rid, ip=_ip(v["ip"]), estado=est if est in OSPF_ESTADOS else "UNKNOWN")
                for red, saltos in res["rutas"].items():
                    for s in saltos:
                        _sql(con, """
                            INSERT INTO ospf.routing_table
                              (collection_id,device_id,destination,next_hop,exit_interface_id,
                               protocol,metric,is_active)
                            VALUES (:col,:dev,CAST(:red AS cidr),CAST(:ip AS inet),:intf,'OSPF',:costo,true)
                            ON CONFLICT DO NOTHING
                        """, col=coleccion, dev=ids[nombre], red=_red(red),
                            ip=_ip(s["siguiente_salto"]), intf=interfaz(nombre,s["interfaz"]),
                            costo=s["costo"])

            vistos = set()
            for l in estado.enlaces.values():
                a = interfaz(l["origen"], l["intf_origen"])
                b = interfaz(l["destino"], l["intf_destino"])
                if a is None or b is None or a == b:
                    # No inventar una IP ni una interfaz para un nodo externo.
                    log.warning("Enlace no persistido: extremos fuera del inventario o sin interfaz")
                    continue
                a, b = sorted((a,b))
                ancho = _bps(l["ancho_banda"])
                lid = _sql(con, """
                    INSERT INTO ospf.links
                      (interface_a_id,interface_b_id,bandwidth_bps,subnet,status,
                       last_observed_at,last_change_at)
                    VALUES (:a,:b,:ancho,CAST(:red AS cidr),:estado,:fin,:cambio)
                    ON CONFLICT (interface_a_id,interface_b_id) DO UPDATE SET
                      bandwidth_bps=EXCLUDED.bandwidth_bps,subnet=EXCLUDED.subnet,
                      status=EXCLUDED.status,last_observed_at=EXCLUDED.last_observed_at,
                      last_change_at=CASE WHEN links.status IS DISTINCT FROM EXCLUDED.status
                        OR links.subnet IS DISTINCT FROM EXCLUDED.subnet
                        THEN COALESCE(EXCLUDED.last_change_at,EXCLUDED.last_observed_at)
                        ELSE links.last_change_at END
                    RETURNING link_id
                """, a=a,b=b,ancho=ancho,red=_red(l["subred"]),estado=l["estado"],
                    fin=_utc(fin),cambio=_utc(l["desde"])).scalar_one()
                vistos.add(lid)
                _sql(con, """
                    INSERT INTO ospf.link_history
                      (link_id,cycle_id,status,bandwidth_bps,subnet,evidence)
                    VALUES (:link,:ciclo,:estado,:ancho,CAST(:red AS cidr),CAST(:evidence AS jsonb))
                """, link=lid,ciclo=ciclo,estado=l["estado"],ancho=ancho,red=_red(l["subred"]),
                    evidence=json.dumps({"present": True,"descubierto_por": l["descubierto_por"],
                        "origen": l["origen"],"destino": l["destino"],
                        "lectura_origen_ok": l["origen"] in correctos,
                        "lectura_destino_ok": l["destino"] in correctos}))

            # Eliminar de la vista del motor, no de la historia SQL.
            # Solo declarar desaparición si ambos extremos se leyeron correctamente.
            for l in _sql(con, """
                SELECT t.link_id,t.status,t.bandwidth_bps,t.subnet::text AS subnet,
                       t.device_a_hostname,t.device_b_hostname
                FROM ospf.v_current_topology t
            """).mappings():
                if (l["link_id"] in vistos or l["status"] == "UNKNOWN"
                        or not {l["device_a_hostname"],l["device_b_hostname"]} <= correctos):
                    continue
                _sql(con, """
                    UPDATE ospf.links SET status='UNKNOWN',last_change_at=:fin,last_observed_at=:fin
                    WHERE link_id=:id
                """, fin=_utc(fin),id=l["link_id"])
                _sql(con, """
                    INSERT INTO ospf.link_history
                      (link_id,cycle_id,status,bandwidth_bps,subnet,evidence)
                    VALUES (:id,:ciclo,'UNKNOWN',:ancho,CAST(:red AS cidr),
                            CAST(:evidence AS jsonb))
                """, id=l["link_id"],ciclo=ciclo,ancho=l["bandwidth_bps"],red=l["subnet"],
                    evidence=json.dumps({"present": False}))

            for e in eventos:
                eid = _sql(con, """
                    INSERT INTO ospf.events_log
                      (cycle_id,device_id,event_type,severity,description,detected_at)
                    VALUES (:ciclo,:dev,:tipo,:sev,:detalle,:fecha) RETURNING event_id
                """, ciclo=ciclo,dev=ids.get(e["equipo"]),tipo=e["evento"],
                    sev=SEVERIDADES[e["severidad"]],detalle=e["detalle"],
                    fecha=_utc(e["fecha"])).scalar_one()
                ids_eventos.append(eid)
            _sql(con, """
                UPDATE ospf.collection_cycles SET finished_at=:fin,status=:estado WHERE cycle_id=:ciclo
            """, fin=_utc(fin),estado=status,ciclo=ciclo)

        # No entregar identificadores de eventos que no llegaron a commit.
        for e, eid in zip(eventos, ids_eventos):
            e["id"] = eid
        return eventos

    def cargar_estado(self):
        salida = {"devices": [], "links": [], "ospf": [], "rutas": [],
                  "interfaces": []}
        inventario = {e["nombre"]: str(ipaddress.ip_address(e["ip"])) for e in config.EQUIPOS}
        with self.engine.connect() as con:
            for d in _sql(con, """
                SELECT d.device_id,d.hostname,host(d.management_ip) AS ip,d.status,d.last_seen,
                    EXISTS (SELECT 1 FROM ospf.v_collection_freshness f
                            WHERE f.device_id=d.device_id AND f.successful_collection_id IS NOT NULL) AS tiene_datos
                FROM ospf.devices d
            """).mappings():
                if inventario.get(d["hostname"]) == d["ip"]:
                    salida["devices"].append({"hostname":d["hostname"],"estado":ESTADOS_INV.get(d["status"],"DESCONOCIDO"),
                        "ultimo_contacto":_local(d["last_seen"]),"tiene_datos":d["tiene_datos"]})
            nombres = {d["hostname"] for d in salida["devices"]}
            for v in _sql(con, """
                SELECT hostname AS equipo,host(neighbor_router_id) AS vecino_id,
                       COALESCE(host(neighbor_address),'') AS ip,interface_name AS interfaz,state AS estado
                FROM ospf.v_current_ospf_neighbors
            """).mappings():
                if v["equipo"] in nombres:
                    salida["ospf"].append(dict(v))
            for r in _sql(con, """
                SELECT hostname AS equipo,destination::text AS red,
                       COALESCE(host(next_hop),'') AS siguiente_salto,
                       COALESCE(exit_interface_name,'') AS interfaz,metric AS costo
                FROM ospf.v_current_routes WHERE is_active IS TRUE
            """).mappings():
                if r["equipo"] in nombres:
                    salida["rutas"].append(dict(r))
            for i in _sql(con, """
                SELECT hostname AS equipo,interface_name AS interfaz,
                       administrative_status,operational_status,
                       ip_addresses::text[] AS ips
                FROM ospf.v_current_interfaces
            """).mappings():
                if i["equipo"] in nombres:
                    ip = i["ips"][0] if i["ips"] else None
                    direccion = ipaddress.ip_interface(ip) if ip else None
                    salida["interfaces"].append({"equipo":i["equipo"],"interfaz":i["interfaz"],
                        "ip":str(direccion.ip) if direccion else "unassigned",
                        "estado":"ADMIN_DOWN" if i["administrative_status"]=="DOWN" else i["operational_status"],
                        "subred":str(direccion.network) if direccion and direccion.network.prefixlen < direccion.max_prefixlen else None})
            for l in _sql(con, """
                SELECT t.*,t.subnet::text AS red,h.evidence
                FROM ospf.v_current_topology t
                LEFT JOIN LATERAL (
                    SELECT evidence FROM ospf.link_history h WHERE h.link_id=t.link_id
                    ORDER BY cycle_id DESC LIMIT 1
                ) h ON true
                WHERE t.status IN ('UP','DOWN') AND t.subnet IS NOT NULL
            """).mappings():
                a=(l["device_a_hostname"],l["interface_a_name"])
                b=(l["device_b_hostname"],l["interface_b_name"])
                if not {a[0],b[0]} <= nombres:
                    continue
                evidence=l["evidence"] or {}
                if evidence.get("present") is False:
                    continue
                if evidence.get("origen")==b[0]:
                    a,b=b,a
                elif not evidence.get("origen"):
                    a,b=sorted((a,b))
                salida["links"].append({"subred":l["red"],"origen":a[0],"intf_origen":a[1],
                    "destino":b[0],"intf_destino":b[1],"ancho_banda":_velocidad(l["bandwidth_bps"]),
                    "estado":l["status"],"descubierto_por":evidence.get("descubierto_por","CONFIG"),
                    "actualizado":_local(l["last_change_at"])})
        return salida

    def consultar_eventos(self, desde=None, hasta=None, equipo=None, tipo=None,
                          severidad=None, desde_id=None, limite=100, orden="desc"):
        condiciones, params = [], {"limite":max(0,min(limite,1000))}
        for clave, valor, predicado in (
            ("desde",_utc(desde),"e.detected_at >= :desde"),
            ("hasta",_utc(hasta),"e.detected_at <= :hasta"),
            ("equipo",equipo,"d.hostname = :equipo"),
            ("tipo",tipo.upper()+"%" if tipo else None,"e.event_type LIKE :tipo"),
            ("sev",SEVERIDADES.get(severidad.upper(),-1) if severidad else None,"e.severity = :sev"),
            ("desde_id",desde_id,"e.event_id > :desde_id"),
        ):
            if valor is not None:
                condiciones.append(predicado)
                params[clave]=valor
        where=" WHERE "+" AND ".join(condiciones) if condiciones else ""
        direccion="ASC" if orden=="asc" else "DESC"
        with self.engine.connect() as con:
            filas=_sql(con, """
                SELECT e.event_id AS id,e.detected_at AS fecha,d.hostname AS equipo,
                       e.event_type AS evento,e.description AS detalle,e.severity
                FROM ospf.events_log e LEFT JOIN ospf.devices d USING(device_id)
            """+where+" ORDER BY e.event_id "+direccion+" LIMIT :limite",**params).mappings()
            inversa={v:k for k,v in SEVERIDADES.items()}
            return [{**{k: v for k, v in f.items() if k != "severity"},"fecha":_local(f["fecha"]),
                     "severidad":inversa.get(f["severity"],"CRITICAL" if f["severity"]<=3 else "WARNING" if f["severity"]<=5 else "INFO")}
                    for f in filas]
