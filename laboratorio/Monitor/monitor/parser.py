"""Convierte las salidas de texto en datos estructurados.

Resultado de parsear un equipo:
{
  "interfaces": {"Gi0/0/1": {"ip": "...", "estado": "UP" | "DOWN" | "ADMIN_DOWN"}},
  "ospf":       {"2.2.2.2|TenGigabitEthernet0/1/0": {"vecino_id", "ip", "interfaz", "estado"}},
  "rutas":      {"10.20.23.0/24": [{"siguiente_salto", "interfaz", "costo"}]},
  "cdp":        [{"vecino", "intf_local", "intf_remota", "ip"}],
  "subredes":   {"GigabitEthernet0/0/1": "192.158.60.0/30"},
  "config":     "texto normalizado de la configuración",
}
"""
import ipaddress
import json
import re
import xml.etree.ElementTree as ET

from ntc_templates.parse import parse_output

from .fuentes import COMANDOS_CISCO


def _textfsm(clave, texto):
    if not texto or not texto.strip():
        return []

    comando = COMANDOS_CISCO[clave]

    try:
        filas = parse_output(
            platform="cisco_ios",
            command=comando,
            data=texto
        )
    except Exception as e:
        if clave != "rutas" or "No template found" not in str(e):
            raise

        filas = parse_output(
            platform="cisco_ios",
            command="show ip route",
            data=texto
        )

    equivalencias = {
        "interfaces": {
            "interface": "intf",
            "ip_address": "ipaddr"
        },
        "ospf": {
            "ip_address": "address"
        },
        "rutas": {
            "prefix_length": "mask"
        },
        "cdp": {
            "neighbor_name": "destination_host",
            "local_interface": "local_port",
            "neighbor_interface": "remote_port",
            "mgmt_address": "management_ip"
        }
    }

    for fila in filas:
        for actual, anterior in equivalencias.get(clave, {}).items():
            if actual not in fila and anterior in fila:
                fila[actual] = fila[anterior]

    return filas


def _estado_interfaz(status, proto):
    if status == "administratively down":
        return "ADMIN_DOWN"
    return "UP" if status == "up" and proto == "up" else "DOWN"


def _estado_ospf(estado):
    # "FULL/DR", "FULL/  -", "Full/Backup" -> "FULL". Así un cambio de DR/BDR no cuenta como falla.
    return estado.split("/")[0].strip().upper()


# Líneas que cambian solas y provocarían respaldos falsos.
_LINEAS_VARIABLES = re.compile(
    r"^(Building configuration|Current configuration|! Last configuration change"
    r"|! NVRAM config last updated|! No configuration change since|ntp clock-period)"
)


def normalizar_config(texto):
    lineas = [l.rstrip() for l in (texto or "").splitlines() if not _LINEAS_VARIABLES.match(l.strip())]
    return "\n".join(lineas).strip() + "\n"


def _subredes_cisco(config_texto):
    subredes, actual = {}, None
    for linea in (config_texto or "").splitlines():
        if linea.startswith("interface "):
            actual = linea.split(" ", 1)[1].strip()
        elif actual and linea.strip().startswith("ip address ") and "secondary" not in linea:
            partes = linea.split()
            try:
                red = ipaddress.ip_interface(f"{partes[2]}/{partes[3]}").network
                subredes[actual] = str(red)
            except (IndexError, ValueError):
                pass
        elif not linea.startswith(" "):
            actual = None
    return subredes


def parsear_cisco(salidas):
    datos = {"interfaces": {}, "ospf": {}, "rutas": {}, "cdp": [], "subredes": {}, "config": None}

    for f in _textfsm("interfaces", salidas.get("interfaces")):
        datos["interfaces"][f["interface"]] = {
            "ip": f["ip_address"],
            "estado": _estado_interfaz(f["status"], f["proto"]),
        }

    for f in _textfsm("ospf", salidas.get("ospf")):
        clave = f"{f['neighbor_id']}|{f['interface']}"
        datos["ospf"][clave] = {
            "vecino_id": f["neighbor_id"],
            "ip": f["ip_address"],
            "interfaz": f["interface"],
            "estado": _estado_ospf(f["state"]),
        }

    for f in _textfsm("rutas", salidas.get("rutas")):
        if f["protocol"] != "O":
            continue
        red = f"{f['network']}/{f['prefix_length']}"
        datos["rutas"].setdefault(red, []).append({
            "siguiente_salto": f["nexthop_ip"],
            "interfaz": f["nexthop_if"],
            "costo": int(f["metric"] or 0),
        })

    for f in _textfsm("cdp", salidas.get("cdp")):
        datos["cdp"].append({
            "vecino": f["neighbor_name"].split(".")[0],  # quita el dominio: SWC.uady.mx -> SWC
            "intf_local": f["local_interface"],
            "intf_remota": f["neighbor_interface"],
            "ip": f["mgmt_address"],
        })

    if salidas.get("config"):
        datos["config"] = normalizar_config(salidas["config"])
        datos["subredes"] = _subredes_cisco(salidas["config"])

    return _ordenar_rutas(datos)


def _json(texto):
    try:
        return json.loads(texto) if texto and texto.strip() else {}
    except json.JSONDecodeError:
        return {}


def parsear_opnsense(salidas):
    """OPNsense con el plugin os-frr: salidas JSON de vtysh."""
    datos = {"interfaces": {}, "ospf": {}, "rutas": {}, "cdp": [], "subredes": {}, "config": None}

    vecinos = _json(salidas.get("ospf")).get("neighbors", {})
    for rid, lista in vecinos.items():
        for v in lista if isinstance(lista, list) else [lista]:
            interfaz = (v.get("ifaceName") or "").split(":")[0]
            estado = v.get("nbrState") or v.get("state") or ""
            datos["ospf"][f"{rid}|{interfaz}"] = {
                "vecino_id": rid,
                "ip": v.get("ifaceAddress") or v.get("address") or "",
                "interfaz": interfaz,
                "estado": _estado_ospf(estado),
            }

    for red, lista in _json(salidas.get("rutas")).items():
        for r in lista:
            if not r.get("selected"):
                continue
            for nh in r.get("nexthops", []):
                if nh.get("directlyConnected") or not nh.get("ip"):
                    continue
                datos["rutas"].setdefault(red, []).append({
                    "siguiente_salto": nh["ip"],
                    "interfaz": nh.get("interfaceName", ""),
                    "costo": int(r.get("metric", 0)),
                })

    if salidas.get("config"):
        texto = salidas["config"]
        datos["config"] = texto.strip() + "\n"
        try:
            raiz = ET.fromstring(texto)
            for intf in raiz.findall("./interfaces/*"):
                nombre, ip, mascara = intf.findtext("if"), intf.findtext("ipaddr"), intf.findtext("subnet")
                try:
                    datos["subredes"][nombre] = str(ipaddress.ip_interface(f"{ip}/{mascara}").network)
                except (TypeError, ValueError):
                    pass  # interfaces por DHCP o sin IP
        except ET.ParseError:
            pass

    return _ordenar_rutas(datos)


def _ordenar_rutas(datos):
    for red in datos["rutas"]:
        datos["rutas"][red].sort(key=lambda r: (r["siguiente_salto"], r["interfaz"]))
    return datos


def parsear(equipo, salidas):
    if equipo["tipo"] == "opnsense":
        return parsear_opnsense(salidas)
    return parsear_cisco(salidas)
