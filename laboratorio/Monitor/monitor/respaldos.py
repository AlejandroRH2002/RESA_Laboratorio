"""Respaldo de configuraciones en Git (repositorio network-configs en Gitea, servidor RESP).

Cada equipo tiene su archivo (PERIFERICO.cfg, OPNSense-MERIDA.xml, ...). Si la
configuración cambia, se hace commit y push automáticamente.
"""
import difflib
import logging
import subprocess

from . import config
from .estado import ahora, evento

log = logging.getLogger("respaldos")


class Respaldos:
    def __init__(self):
        self.dir = config.CONFIGS_DIR
        self.dir.mkdir(parents=True, exist_ok=True)
        if not (self.dir / ".git").exists():
            self._git("init")
            self._git("checkout", "-b", "main")
        self._git("config", "user.name", "Monitor OSPF")
        self._git("config", "user.email", "monitor@merida.local")
        if config.CONFIGS_REMOTE:
            if self._git("remote", "get-url", "origin").returncode == 0:
                self._git("remote", "set-url", "origin", config.CONFIGS_REMOTE)
            else:
                self._git("remote", "add", "origin", config.CONFIGS_REMOTE)

    def _git(self, *args):
        return subprocess.run(["git", "-C", str(self.dir), *args], capture_output=True, text=True)

    def revisar(self, nombre, tipo, texto):
        """Regresa un evento CONFIG_CAMBIADA si la configuración cambió, o None."""
        archivo = self.dir / f"{nombre}.{'xml' if tipo == 'opnsense' else 'cfg'}"
        previo = archivo.read_text(encoding="utf-8") if archivo.exists() else None
        if previo == texto:
            return None

        archivo.write_text(texto, encoding="utf-8")
        self._git("add", archivo.name)
        mensaje = f"{nombre}: respaldo inicial" if previo is None else f"{nombre}: cambio de configuración {ahora()}"
        commit = self._git("commit", "-m", mensaje)
        if commit.returncode != 0:
            log.error("No se pudo hacer commit de %s: %s", nombre, commit.stderr.strip())
            return None
        hash_corto = self._git("rev-parse", "--short", "HEAD").stdout.strip()
        self._push()

        if previo is None:
            return None  # el primer respaldo es la línea base, no es un cambio
        return evento(nombre, "CONFIG_CAMBIADA",
                      f"La configuración de {nombre} cambió (commit {hash_corto}). {self._resumen(previo, texto)}", "INFO")

    def _push(self):
        if not config.CONFIGS_REMOTE:
            return
        r = self._git("push", "-u", "origin", "main")
        if r.returncode != 0:
            log.error("Falló el push a Gitea: %s", r.stderr.strip())

    @staticmethod
    def _resumen(antes, despues, maximo=4):
        cambios = [l for l in difflib.unified_diff(antes.splitlines(), despues.splitlines(), lineterm="", n=0)
                   if l[:1] in "+-" and not l.startswith(("+++", "---"))]
        texto = " | ".join(l.strip() for l in cambios[:maximo])
        if len(cambios) > maximo:
            texto += f" | (+{len(cambios) - maximo} líneas más)"
        return f"Cambios: {texto}" if texto else ""
