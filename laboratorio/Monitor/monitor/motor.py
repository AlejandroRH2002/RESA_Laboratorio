"""Ciclo de recolección: lee todos los equipos, detecta cambios, guarda y avisa al Bot."""
import logging
import threading
import time
import json
import xml.etree.ElementTree as ET
from copy import deepcopy
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

import requests

from . import config, db
from .consola import banner, c, linea_evento, ordenar
from .estado import Estado
from .fuentes import crear_fuente, COMANDOS_CISCO, COMANDOS_OPNSENSE
from .parser import parsear
from .respaldos import Respaldos

log = logging.getLogger("motor")


class Motor:
    def __init__(self):
        self.fuente = crear_fuente()
        self.estado = Estado()
        self.respaldos = Respaldos()
        self.detener = threading.Event()
        self.duracion = 0.0
        self.hilo = None
        self.cargado_de_bd = False
        self.numero_ciclo = 0
        self.eventos_config_pendientes = []

    def _leer(self, equipo):
        try:
            salidas = self.fuente.leer_todo(equipo)
            if db.ES_POSTGRES:
                self._validar_salidas(equipo, salidas)
            datos = parsear(equipo, salidas)
            if db.ES_POSTGRES and equipo["tipo"] != "opnsense" and not datos["interfaces"]:
                raise ValueError("No se pudo interpretar ninguna interfaz Cisco")
            return equipo["nombre"], datos
        except Exception as e:  # equipo caído, SSH rechazado, salida rara...
            log.warning("No se pudo leer %s: %s", equipo["nombre"], str(e).splitlines()[0])
            return equipo["nombre"], e

    @staticmethod
    def _validar_salidas(equipo, salidas):
        # La fuente actual obtiene todo o falla. Una salida rechazada no debe
        # guardarse como snapshot exitoso vacío.
        opnsense = equipo["tipo"] == "opnsense"
        esperadas = COMANDOS_OPNSENSE if opnsense else COMANDOS_CISCO
        for clave in esperadas:
            if clave not in salidas or not isinstance(salidas[clave], str):
                raise ValueError(f"Falta salida de {clave}")
            salida = salidas[clave].strip().lower()
            if any(linea.strip().startswith(("% invalid input", "% incomplete command",
                    "% ambiguous command", "% authorization failed", "permission denied",
                    "command not found", "sudo:")) for linea in salida.splitlines()):
                raise ValueError(f"Comando rechazado: {clave}")
        if not salidas["config"].strip():
            raise ValueError("Configuración vacía")
        if opnsense:
            for clave in ("ospf", "rutas"):
                if not isinstance(json.loads(salidas[clave]), dict):
                    raise ValueError(f"JSON inesperado: {clave}")
            ET.fromstring(salidas["config"])

    def ciclo(self):
        inicio = time.monotonic()
        inicio_bd = datetime.now().astimezone()
        primera_vez = self.estado.ultimo_ciclo is None and not self.cargado_de_bd

        # Los equipos se leen en paralelo para que el ciclo dure lo del equipo más lento.
        with ThreadPoolExecutor(max_workers=len(config.EQUIPOS)) as ex:
            lecturas = dict(ex.map(self._leer, config.EQUIPOS))

        previo = deepcopy(self.estado) if db.ES_POSTGRES else None
        try:
            eventos = self.estado.procesar(lecturas)
            for equipo in config.EQUIPOS:
                datos = lecturas.get(equipo["nombre"])
                if isinstance(datos, dict) and datos.get("config"):
                    ev = self.respaldos.revisar(equipo["nombre"], equipo["tipo"], datos["config"])
                    if ev:
                        # No publicar líneas de configuración real en la API o el Bot.
                        if config.MODO == "ssh":
                            ev["detalle"] = ev["detalle"].split("Cambios:", 1)[0].rstrip(". ")
                        if db.ES_POSTGRES:
                            self.eventos_config_pendientes.append(ev)
                        else:
                            eventos.append(ev)
            if db.ES_POSTGRES:
                eventos.extend(self.eventos_config_pendientes)

            db.guardar_ciclo(self.estado, lecturas, eventos, inicio_bd,
                             datetime.now().astimezone(), todo=primera_vez)
        except Exception:
            if previo is not None:
                self.estado = previo
            raise
        self.eventos_config_pendientes.clear()
        if eventos:
            self._webhook(eventos)

        self.duracion = time.monotonic() - inicio
        self.numero_ciclo += 1
        self._mostrar(lecturas, eventos, primera_vez)
        return eventos

    def _mostrar(self, lecturas, eventos, primera_vez):
        caidos = [n for n, d in lecturas.items() if isinstance(d, Exception)]
        respondieron = f"{len(lecturas) - len(caidos)}/{len(lecturas)} equipos"
        if caidos:
            respondieron += f" (sin respuesta: {', '.join(caidos)})"
        duracion = f"{self.duracion:.1f} s"
        if primera_vez:
            log.info("%s Ciclo %d · %s · línea base guardada (%s)", c("azul", "◆"), self.numero_ciclo, respondieron, duracion)
        elif not eventos:
            log.info(c("gris", f"· Ciclo {self.numero_ciclo} · {respondieron} · sin cambios ({duracion})"))
        else:
            log.info(c("negrita", f"▶ Ciclo {self.numero_ciclo} · {respondieron} · {len(eventos)} cambio(s) detectado(s) ({duracion})"))
            for e in ordenar(eventos):
                print(linea_evento(e), flush=True)

    def _webhook(self, eventos):
        if not config.BOT_WEBHOOK_URL:
            return
        cuerpo = {"eventos": [{**e, "fecha": e["fecha"].isoformat(sep=" ")} for e in eventos]}
        try:
            requests.post(config.BOT_WEBHOOK_URL, json=cuerpo,
                          headers={"X-API-Key": config.BOT_WEBHOOK_KEY}, timeout=5)
        except requests.RequestException:
            # No pasa nada: el Bot también consulta /api/v1/events por su cuenta.
            log.warning("No se pudo avisar al Bot por webhook (¿está apagado?). Lo verá cuando consulte la API.")

    def correr(self):
        while not self.detener.is_set():
            try:
                self.ciclo()
            except Exception:
                log.exception("Error en el ciclo")
            self.detener.wait(max(1.0, config.INTERVALO - self.duracion))

    def iniciar(self):
        if db.ES_POSTGRES and config.MODO == "ssh":
            if not config.env("EQUIPOS_FILE") or config.INVENTARIO.resolve() == (config.BASE / "equipos.yaml").resolve():
                raise RuntimeError("Configura EQUIPOS_FILE con un inventario real verificado")
            if any(e["ip"] in {"1.1.1.1","2.2.2.2","3.3.3.3","10.1.1.1"} for e in config.EQUIPOS):
                raise RuntimeError("El inventario contiene IP de ejemplo")
            if any(not e.get("usuario",config.SSH_USUARIO) or not e.get("clave",config.SSH_CLAVE)
                   for e in config.EQUIPOS):
                raise RuntimeError("Faltan credenciales SSH autorizadas")
        db.crear_tablas()
        self.cargado_de_bd = self.estado.cargar(db.cargar_estado())
        modo = config.MODO
        if modo != "ssh":
            modo += f" (escenario: {self.fuente.escenario()})"
        banner("📡 Monitor OSPF · Sede Mérida",
               f"Modo: {modo} · cada {config.INTERVALO} s · {len(config.EQUIPOS)} equipos",
               f"BD: {config.DB_URL.split('@')[-1]}",
               "Estado anterior cargado de la BD" if self.cargado_de_bd else "Sin estado previo: la primera lectura será la línea base",
               "API: /docs  ·  Detener: Ctrl + C")
        self.hilo = threading.Thread(target=self.correr, name="motor", daemon=True)
        self.hilo.start()

    def parar(self):
        self.detener.set()
