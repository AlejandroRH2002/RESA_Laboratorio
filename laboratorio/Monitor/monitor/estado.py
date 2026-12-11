"""Estado en memoria y motor de detección de cambios (diff).

Regla del proyecto: solo se genera un evento (y se escribe en la BD) cuando algo
cambia respecto a la lectura anterior. La primera lectura de cada equipo es la
"línea base" y no genera eventos.
"""
import ipaddress
from datetime import datetime

from . import config

FALLOS_PARA_CAIDO = 2          # lecturas fallidas seguidas antes de marcar un equipo como caído
SEGUNDOS_CAMBIO_RECIENTE = 120  # para pintar en amarillo en el dashboard


def ahora():
    return datetime.now().replace(microsecond=0)


def evento(equipo, tipo, detalle, severidad):
    return {"fecha": ahora(), "equipo": equipo, "evento": tipo, "detalle": detalle, "severidad": severidad}


def velocidad(equipo, interfaz):
    forzada = config.VELOCIDADES.get(f"{equipo}:{interfaz}")
    if forzada:
        return forzada
    i = (interfaz or "").lower()
    if i.startswith(("tengig", "te")):
        return "10 Gbps"
    if i.startswith(("gigabit", "gi", "vtnet", "em", "igb")):
        return "1 Gbps"
    if i.startswith(("fastethernet", "fa")):
        return "100 Mbps"
    return "desconocida"


def _ruta_txt(saltos):
    return ", ".join(f"via {s['siguiente_salto']} ({s['interfaz']}) costo {s['costo']}" for s in saltos)


class Estado:
    def __init__(self):
        self.equipos = {
            e["nombre"]: {"info": e, "estado": "DESCONOCIDO", "fallos": 0, "ultimo_contacto": None, "datos": None}
            for e in config.EQUIPOS
        }
        self.enlaces = {}
        self.enlaces_listos = False
        self.vecinos_vistos = {e["nombre"]: set() for e in config.EQUIPOS}
        self.ultimo_ciclo = None

    def cargar(self, guardado):
        """Usa el estado guardado en la BD como "lectura anterior" (ver db.cargar_estado)."""
        if not guardado["devices"]:
            return False
        for d in guardado["devices"]:
            eq = self.equipos.get(d["hostname"])
            if eq is None:
                continue
            eq["estado"] = d["estado"] or "DESCONOCIDO"
            eq["fallos"] = FALLOS_PARA_CAIDO if eq["estado"] == "DOWN" else 0
            eq["ultimo_contacto"] = d["ultimo_contacto"]
            eq["datos"] = ({"interfaces": {}, "ospf": {}, "rutas": {}, "cdp": [], "subredes": {}, "config": None}
                           if d.get("tiene_datos", True) else None)
        for i in guardado.get("interfaces", []):
            eq = self.equipos.get(i["equipo"])
            if eq and eq["datos"] is not None:
                eq["datos"]["interfaces"][i["interfaz"]] = {"ip": i["ip"], "estado": i["estado"]}
                if i.get("subred"):
                    eq["datos"]["subredes"][i["interfaz"]] = i["subred"]
        for v in guardado["ospf"]:
            eq = self.equipos.get(v["equipo"])
            if eq and eq["datos"] is not None:
                clave = f"{v['vecino_id']}|{v['interfaz']}"
                eq["datos"]["ospf"][clave] = {k: v[k] for k in ("vecino_id", "ip", "interfaz", "estado")}
                self.vecinos_vistos[v["equipo"]].add(clave)
        for r in guardado["rutas"]:
            eq = self.equipos.get(r["equipo"])
            if eq and eq["datos"] is not None:
                eq["datos"]["rutas"].setdefault(r["red"], []).append(
                    {"siguiente_salto": r["siguiente_salto"], "interfaz": r["interfaz"], "costo": r["costo"]})
        for eq in self.equipos.values():
            for saltos in (eq["datos"] or {}).get("rutas", {}).values():
                saltos.sort(key=lambda x: (x["siguiente_salto"], x["interfaz"]))
        for l in guardado["links"]:
            self.enlaces[l["subred"]] = {k: l[k] for k in ("subred", "origen", "intf_origen", "destino", "intf_destino",
                                                            "ancho_banda", "estado", "descubierto_por")}
            self.enlaces[l["subred"]]["desde"] = l["actualizado"]
            if "interfaces" in guardado:
                for nombre, intf in ((l["origen"], l["intf_origen"]), (l["destino"], l["intf_destino"])):
                    eq = self.equipos.get(nombre)
                    if eq and eq["datos"] is not None:
                        eq["datos"]["subredes"].setdefault(intf, l["subred"])
        self.enlaces_listos = bool(self.enlaces)
        return True

    # ------------------------------------------------------------------ ciclo
    def procesar(self, lecturas):
        """lecturas = {nombre_equipo: datos_parseados | Exception}. Regresa la lista de eventos."""
        eventos, anteriores = [], {}

        for nombre, res in lecturas.items():
            eq = self.equipos[nombre]
            if isinstance(res, Exception):
                eq["fallos"] += 1
                if eq["fallos"] >= FALLOS_PARA_CAIDO and eq["estado"] != "DOWN":
                    eq["estado"] = "DOWN"
                    eventos.append(evento(nombre, "EQUIPO_CAIDO",
                                          f"{nombre} no responde ({res}). Estado actual: DOWN", "CRITICAL"))
                continue
            eq["fallos"] = 0
            eq["ultimo_contacto"] = ahora()
            if eq["estado"] == "DOWN":
                eventos.append(evento(nombre, "EQUIPO_RECUPERADO",
                                      f"{nombre} vuelve a responder. Estado actual: UP", "INFO"))
            eq["estado"] = "UP"
            anteriores[nombre] = eq["datos"]
            eq["datos"] = res

        eventos += self._actualizar_enlaces()
        puntas = {(l["origen"], l["intf_origen"]) for l in self.enlaces.values()} | \
                 {(l["destino"], l["intf_destino"]) for l in self.enlaces.values()}

        for nombre, previo in anteriores.items():
            if previo is None:
                self.vecinos_vistos[nombre] |= set(self.equipos[nombre]["datos"]["ospf"])
                continue  # línea base
            actual = self.equipos[nombre]["datos"]
            eventos += self._diff_interfaces(nombre, previo, actual, puntas)
            eventos += self._diff_ospf(nombre, previo, actual)
            eventos += self._diff_rutas(nombre, previo, actual)

        self.ultimo_ciclo = ahora()
        return eventos

    # --------------------------------------------------------------- enlaces
    def _actualizar_enlaces(self):
        """Arma los enlaces punto a punto agrupando las interfaces que están en la misma subred /30 o /31.
        CDP y OSPF se usan para confirmar el enlace y para nombrar vecinos que no están en el inventario."""
        puntas = {}
        for nombre, eq in self.equipos.items():
            datos = eq["datos"]
            if not datos:
                continue
            for intf, red in datos["subredes"].items():
                if 30 <= ipaddress.ip_network(red).prefixlen <= 31:
                    puntas.setdefault(red, []).append((nombre, intf))

        nuevos = {}
        for red, lista in puntas.items():
            lista = sorted(lista)
            a = lista[0]
            b = lista[1] if len(lista) > 1 else self._vecino_externo(*a)
            if not b:
                continue
            nuevos[red] = {
                "subred": red,
                "origen": a[0], "intf_origen": a[1],
                "destino": b[0], "intf_destino": b[1],
                "ancho_banda": self._velocidad_enlace(a, b),
                "estado": self._estado_enlace(a, b),
                "descubierto_por": self._como_se_descubrio(a, b),
            }

        eventos = []
        for red, enlace in nuevos.items():
            previo = self.enlaces.get(red)
            if not self.enlaces_listos:
                enlace["desde"] = None  # línea base: no se sabe desde cuándo está así
                continue
            enlace["desde"] = previo["desde"] if previo and previo["estado"] == enlace["estado"] else ahora()
            nombre = f"{enlace['origen']} {enlace['intf_origen']} <-> {enlace['destino']} {enlace['intf_destino']}"
            datos_enlace = f"{red}, {enlace['ancho_banda']}"
            if previo is None:
                eventos.append(evento(enlace["origen"], "ENLACE_NUEVO",
                                      f"Nuevo enlace {nombre} ({datos_enlace}). Estado actual: {enlace['estado']}", "INFO"))
            elif previo["estado"] != enlace["estado"]:
                if enlace["estado"] == "DOWN":
                    eventos.append(evento(enlace["origen"], "ENLACE_CAIDO",
                                          f"Se cayó el enlace {nombre} ({datos_enlace}). Estado actual: DOWN", "CRITICAL"))
                else:
                    eventos.append(evento(enlace["origen"], "ENLACE_RECUPERADO",
                                          f"Se recuperó el enlace {nombre} ({datos_enlace}). Estado actual: UP", "INFO"))
        if self.enlaces_listos:
            for red, previo in self.enlaces.items():
                if red not in nuevos:
                    eventos.append(evento(previo["origen"], "ENLACE_ELIMINADO",
                                          f"El enlace {red} ya no aparece en la configuración", "WARNING"))
        self.enlaces = nuevos
        self.enlaces_listos = True
        return eventos

    def _vecino_externo(self, equipo, intf):
        datos = self.equipos[equipo]["datos"]
        for c in datos["cdp"]:
            if c["intf_local"] == intf:
                return (c["vecino"], c["intf_remota"])
        for v in datos["ospf"].values():
            if v["interfaz"] == intf:
                return (config.RID_A_NOMBRE.get(v["vecino_id"], v["vecino_id"]), "?")
        return None

    def _estado_punta(self, equipo, intf):
        eq = self.equipos.get(equipo)
        if eq is None:
            return "UP"  # vecino fuera del inventario: no lo podemos revisar
        if eq["estado"] == "DOWN":
            return "DOWN"
        info = (eq["datos"] or {}).get("interfaces", {}).get(intf)
        return info["estado"] if info else "UP"

    def _estado_enlace(self, a, b):
        return "UP" if self._estado_punta(*a) == "UP" and self._estado_punta(*b) == "UP" else "DOWN"

    def _velocidad_enlace(self, a, b):
        for punta in (a, b):
            forzada = config.VELOCIDADES.get(f"{punta[0]}:{punta[1]}")
            if forzada:
                return forzada
        return velocidad(*a)

    def _como_se_descubrio(self, a, b):
        datos = self.equipos[a[0]]["datos"]
        if any(c["intf_local"] == a[1] and c["vecino"] == b[0] for c in datos["cdp"]):
            return "CDP"
        if any(v["interfaz"] == a[1] for v in datos["ospf"].values()):
            return "OSPF"
        return "CONFIG"

    # ----------------------------------------------------------------- diffs
    def _diff_interfaces(self, nombre, previo, actual, puntas):
        eventos = []
        if not previo["interfaces"]:
            return eventos  # estado cargado de la BD: no guarda interfaces, no hay con qué comparar
        for intf, info in actual["interfaces"].items():
            if (nombre, intf) in puntas:
                continue  # ya lo reporta el evento del enlace
            antes = previo["interfaces"].get(intf)
            if antes is None:
                eventos.append(evento(nombre, "INTERFAZ_NUEVA", f"{nombre} {intf} ({info['ip']}). Estado actual: {info['estado']}", "INFO"))
            elif antes["estado"] != info["estado"]:
                sev = "INFO" if info["estado"] == "UP" else ("WARNING" if info["estado"] == "ADMIN_DOWN" else "CRITICAL")
                eventos.append(evento(nombre, "INTERFAZ_CAMBIO",
                                      f"{nombre} {intf}: {antes['estado']} -> {info['estado']}. Estado actual: {info['estado']}", sev))
        for intf in previo["interfaces"].keys() - actual["interfaces"].keys():
            eventos.append(evento(nombre, "INTERFAZ_ELIMINADA", f"{nombre} {intf} ya no existe", "INFO"))
        return eventos

    def _diff_ospf(self, nombre, previo, actual):
        eventos = []
        for clave, v in actual["ospf"].items():
            vecino = config.RID_A_NOMBRE.get(v["vecino_id"], v["vecino_id"])
            antes = previo["ospf"].get(clave)
            if antes is None and clave in self.vecinos_vistos[nombre]:
                eventos.append(evento(nombre, "OSPF_VECINO_RECUPERADO",
                                      f"{nombre} recuperó la adyacencia OSPF con {vecino} ({v['vecino_id']}) por {v['interfaz']}. Estado actual: {v['estado']}", "INFO"))
            elif antes is None:
                eventos.append(evento(nombre, "OSPF_VECINO_NUEVO",
                                      f"{nombre} formó adyacencia OSPF con {vecino} ({v['vecino_id']}) por {v['interfaz']}. Estado actual: {v['estado']}", "INFO"))
            elif antes["estado"] != v["estado"]:
                sev = "INFO" if v["estado"] == "FULL" else "WARNING"
                eventos.append(evento(nombre, "OSPF_VECINO_ESTADO",
                                      f"{nombre} - {vecino} por {v['interfaz']}: {antes['estado']} -> {v['estado']}", sev))
        for clave in previo["ospf"].keys() - actual["ospf"].keys():
            v = previo["ospf"][clave]
            vecino = config.RID_A_NOMBRE.get(v["vecino_id"], v["vecino_id"])
            eventos.append(evento(nombre, "OSPF_VECINO_PERDIDO",
                                  f"{nombre} perdió la adyacencia OSPF con {vecino} ({v['vecino_id']}) por {v['interfaz']}. Estado actual: DOWN", "CRITICAL"))
        self.vecinos_vistos[nombre] |= set(actual["ospf"])
        return eventos

    def _diff_rutas(self, nombre, previo, actual):
        eventos = []
        for red, saltos in actual["rutas"].items():
            antes = previo["rutas"].get(red)
            if antes is None:
                eventos.append(evento(nombre, "RUTA_NUEVA", f"{nombre} aprendió {red} {_ruta_txt(saltos)}", "INFO"))
            elif antes != saltos:
                eventos.append(evento(nombre, "RUTA_CAMBIADA",
                                      f"{nombre} {red}: {_ruta_txt(antes)} -> {_ruta_txt(saltos)}", "WARNING"))
        for red in previo["rutas"].keys() - actual["rutas"].keys():
            eventos.append(evento(nombre, "RUTA_ELIMINADA",
                                  f"{nombre} ya no tiene ruta a {red} (antes {_ruta_txt(previo['rutas'][red])})", "WARNING"))
        return eventos

    # ------------------------------------------------------- vistas para API
    def topologia(self):
        nodos = []
        for nombre, eq in self.equipos.items():
            datos = eq["datos"] or {}
            redes = sorted({r for r in datos.get("subredes", {}).values() if ipaddress.ip_network(r).prefixlen < 30})
            nodos.append({
                "id": nombre, "title": nombre, "subTitle": eq["info"]["ip"],
                "tipo": eq["info"]["tipo"], "router_id": eq["info"].get("router_id"),
                "estado": eq["estado"], "mainStat": eq["estado"],
                "ultimo_contacto": eq["ultimo_contacto"], "redes": redes,
                "color": "green" if eq["estado"] == "UP" else "red",
            })
        conocidos = {n["id"] for n in nodos}
        aristas = []
        for red, l in sorted(self.enlaces.items()):
            for extremo in (l["origen"], l["destino"]):
                if extremo not in conocidos:  # vecino descubierto por CDP/OSPF que no está en el inventario
                    conocidos.add(extremo)
                    nodos.append({"id": extremo, "title": extremo, "subTitle": "descubierto", "tipo": "externo",
                                  "estado": "DESCONOCIDO", "mainStat": "DESCONOCIDO", "color": "gray", "redes": []})
            reciente = bool(l["desde"]) and (ahora() - l["desde"]).total_seconds() < SEGUNDOS_CAMBIO_RECIENTE
            color = "red" if l["estado"] == "DOWN" else ("yellow" if reciente else "green")
            aristas.append({
                "id": red, "source": l["origen"], "target": l["destino"], **l,
                "mainStat": l["ancho_banda"], "secondaryStat": red,
                "cambio_reciente": reciente, "color": color,
            })
        return {"nodes": nodos, "edges": aristas, "actualizado": self.ultimo_ciclo}

    def rutas(self, equipo=None):
        filas = []
        for nombre, eq in self.equipos.items():
            if equipo and nombre != equipo or not eq["datos"]:
                continue
            for red, saltos in sorted(eq["datos"]["rutas"].items()):
                for s in saltos:
                    filas.append({"equipo": nombre, "red": red, **s})
        return filas

    def ospf(self, equipo=None):
        filas = []
        for nombre, eq in self.equipos.items():
            if equipo and nombre != equipo or not eq["datos"]:
                continue
            for v in eq["datos"]["ospf"].values():
                filas.append({"equipo": nombre, "vecino": config.RID_A_NOMBRE.get(v["vecino_id"], v["vecino_id"]), **v})
        return filas
