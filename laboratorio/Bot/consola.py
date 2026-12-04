"""Formato bonito para lo que se ve en la terminal (colores, iconos y sin el ruido de cada petición HTTP).

Variables opcionales en .env:
  LOG_ACCESOS=1   vuelve a mostrar cada petición HTTP (GET /api/v1/...)
  NO_COLOR=1      quita los colores (por ejemplo, si se guarda en un archivo)
"""
import logging
import os
import sys

_COLOR = sys.stdout.isatty() and not os.getenv("NO_COLOR")
_CODIGOS = {"gris": "90", "rojo": "91", "verde": "92", "amarillo": "93", "azul": "94", "cian": "96", "negrita": "1"}
ICONOS = {"CRITICAL": "🔴", "WARNING": "🟡", "INFO": "🟢"}
COLOR_SEVERIDAD = {"CRITICAL": "rojo", "WARNING": "amarillo", "INFO": "verde"}


def c(color, texto):
    return f"\033[{_CODIGOS[color]}m{texto}\033[0m" if _COLOR else str(texto)


class _Formato(logging.Formatter):
    def format(self, registro):
        hora = c("gris", self.formatTime(registro, "%H:%M:%S"))
        mensaje = registro.getMessage()
        if registro.levelno >= logging.ERROR:
            mensaje = c("rojo", f"✖ {mensaje}")
        elif registro.levelno == logging.WARNING:
            mensaje = c("amarillo", f"⚠ {mensaje}")
        if registro.exc_info:
            mensaje += "\n" + self.formatException(registro.exc_info)
        return f"{hora}  {mensaje}"


def configurar():
    manejador = logging.StreamHandler(sys.stdout)
    manejador.setFormatter(_Formato())
    raiz = logging.getLogger()
    raiz.handlers = [manejador]
    raiz.setLevel(logging.INFO)
    for nombre in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(nombre)
        logger.handlers, logger.propagate = [], True
    logging.getLogger("uvicorn.access").disabled = not os.getenv("LOG_ACCESOS")
    for ruidoso in ("httpx", "urllib3", "paramiko", "netmiko"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)


def banner(titulo, *lineas):
    raya = c("cian", "━" * 60)
    print(f"\n{raya}\n {c('negrita', titulo)}")
    for linea in lineas:
        print(f" {c('gris', linea)}")
    print(f"{raya}\n", flush=True)


_PRIORIDAD = ("EQUIPO_", "ENLACE_", "OSPF_", "INTERFAZ_", "CONFIG_", "RUTA_")
_ORDEN_SEV = {"CRITICAL": 0, "WARNING": 1, "INFO": 2}


def ordenar(eventos):
    """Primero equipos y enlaces, luego OSPF, y al final las rutas."""
    def clave(e):
        tipo = next((i for i, p in enumerate(_PRIORIDAD) if e["evento"].startswith(p)), len(_PRIORIDAD))
        return (tipo, _ORDEN_SEV.get(e["severidad"], 3))
    return sorted(eventos, key=clave)


def linea_evento(e):
    sev = e["severidad"]
    tipo = c(COLOR_SEVERIDAD.get(sev, "gris"), e["evento"].ljust(22))
    equipo = c("negrita", e["equipo"].ljust(16))
    return f"   {ICONOS.get(sev, '•')} {tipo} {equipo} {e['detalle']}"
