"""Lee la configuración del archivo .env y del inventario equipos.yaml."""
import os
from pathlib import Path

import yaml

BASE = Path(__file__).resolve().parent.parent


def _cargar_env():
    archivo = BASE / ".env"
    if not archivo.exists():
        return
    for linea in archivo.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        os.environ.setdefault(clave.strip(), valor.strip())


_cargar_env()


def env(nombre, defecto=""):
    return os.getenv(nombre, defecto)


MODO = env("MODO", "simulado")
INTERVALO = int(env("INTERVALO", "30"))
DB_URL = env("DB_URL", f"sqlite:///{BASE / 'monitoreo.db'}")
API_KEY = env("API_KEY", "cambia-esta-llave")
SSH_USUARIO = env("SSH_USUARIO")
SSH_CLAVE = env("SSH_CLAVE")
CONFIGS_DIR = BASE / env("CONFIGS_DIR", "network-configs")
CONFIGS_REMOTE = env("CONFIGS_REMOTE")
BOT_WEBHOOK_URL = env("BOT_WEBHOOK_URL")
BOT_WEBHOOK_KEY = env("BOT_WEBHOOK_KEY")
MOCKS_DIR = BASE / "mocks"

INVENTARIO = BASE / env("EQUIPOS_FILE", "equipos.yaml")
_inventario = yaml.safe_load(INVENTARIO.read_text(encoding="utf-8"))
EQUIPOS = _inventario["equipos"]
VELOCIDADES = _inventario.get("velocidades") or {}
RID_A_NOMBRE = {e["router_id"]: e["nombre"] for e in EQUIPOS if e.get("router_id")}
