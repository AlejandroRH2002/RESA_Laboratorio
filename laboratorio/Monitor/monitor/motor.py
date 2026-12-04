"""Ciclo de recolección: lee todos los equipos, detecta cambios, guarda y avisa al Bot."""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from . import config, db
from .consola import banner, c, linea_evento, ordenar
from .estado import Estado
from .fuentes import crear_fuente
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

    def _leer(self, equipo):
        try:
            return equipo["nombre"], parsear(equipo, self.fuente.leer_todo(equipo))
        except Exception as e:  # equipo caído, SSH rechazado, salida rara...
            log.warning("No se pudo leer %s: %s", equipo["nombre"], str(e).splitlines()[0])
            return equipo["nombre"], e

    def ciclo(self):
        inicio = time.monotonic()
        primera_vez = self.estado.ultimo_ciclo is None and not self.cargado_de_bd

        # Los equipos se leen en paralelo para que el ciclo dure lo del equipo más lento.
        with ThreadPoolExecutor(max_workers=len(config.EQUIPOS)) as ex:
            lecturas = dict(ex.map(self._leer, config.EQUIPOS))

        eventos = self.estado.procesar(lecturas)
        for equipo in config.EQUIPOS:
            datos = lecturas.get(equipo["nombre"])
            if isinstance(datos, dict) and datos.get("config"):
                ev = self.respaldos.revisar(equipo["nombre"], equipo["tipo"], datos["config"])
                if ev:
                    eventos.append(ev)

        db.guardar_eventos(eventos)
        db.sincronizar(self.estado, eventos, todo=primera_vez)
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
