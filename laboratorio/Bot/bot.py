"""Servidor Bot (10.10.23.161): avisa por Telegram y correo cada cambio de la red.

Arranque (dentro de laboratorio/Bot):  uvicorn bot:app --host 0.0.0.0 --port 8001

Cómo se entera de los cambios (las dos formas a la vez, por si una falla):
  1. Webhook: el Monitor le manda POST /webhook en cuanto detecta algo.
  2. Respaldo: cada 15 s consulta /api/v1/events del Monitor.
Nunca repite un aviso: guarda los id de eventos ya notificados en notificados.db.
También avisa si el propio Monitor deja de responder.
"""
import logging
import os
import smtplib
import sqlite3
import threading
from contextlib import asynccontextmanager
from email.message import EmailMessage
from pathlib import Path
from typing import Optional

import requests
from fastapi import FastAPI, Header, HTTPException

from consola import banner, c, configurar

BASE = Path(__file__).resolve().parent
configurar()
log = logging.getLogger("bot")


def _cargar_env():
    archivo = BASE / ".env"
    if archivo.exists():
        for linea in archivo.read_text(encoding="utf-8").splitlines():
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                clave, valor = linea.split("=", 1)
                os.environ.setdefault(clave.strip(), valor.strip())


_cargar_env()
MONITOR_URL = os.getenv("MONITOR_URL", "http://127.0.0.1:8000").rstrip("/")
API_KEY = os.getenv("API_KEY", "")
WEBHOOK_KEY = os.getenv("BOT_WEBHOOK_KEY", "")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PUERTO = int(os.getenv("SMTP_PUERTO", "587"))
SMTP_USUARIO = os.getenv("SMTP_USUARIO", "")
SMTP_CLAVE = os.getenv("SMTP_CLAVE", "")
CORREO_DESTINO = os.getenv("CORREO_DESTINO", "")

CADA_CUANTO_CONSULTA = 15
FALLOS_MONITOR = 2
ICONOS = {"CRITICAL": "🔴", "WARNING": "🟡", "INFO": "🟢"}
ORDEN = {"CRITICAL": 0, "WARNING": 1, "INFO": 2}
PRIORIDAD = ("EQUIPO_", "ENLACE_", "OSPF_", "INTERFAZ_", "CONFIG_", "RUTA_")


def _importancia(e):
    """Primero equipos y enlaces, luego OSPF, y al final las rutas (que suelen ser muchas)."""
    tipo = next((i for i, p in enumerate(PRIORIDAD) if e["evento"].startswith(p)), len(PRIORIDAD))
    return (tipo, ORDEN.get(e["severidad"], 3), e["id"])

# --------------------------------------------------------------- duplicados
_bd = sqlite3.connect(BASE / "notificados.db", check_same_thread=False)
_bd.execute("CREATE TABLE IF NOT EXISTS notificados (id INTEGER PRIMARY KEY, fecha TEXT DEFAULT CURRENT_TIMESTAMP)")
_bd.execute("CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT)")
_candado = threading.Lock()


def _ultimo_id():
    fila = _bd.execute("SELECT MAX(id) FROM notificados").fetchone()
    base = _bd.execute("SELECT valor FROM meta WHERE clave='base'").fetchone()
    return max(fila[0] or 0, int(base[0]) if base else 0)


def procesar(eventos):
    """Filtra los ya notificados, avisa y los marca. Se puede llamar desde el webhook o el sondeo."""
    with _candado:
        nuevos = [e for e in eventos if not _bd.execute("SELECT 1 FROM notificados WHERE id=?", (e["id"],)).fetchone()]
        if not nuevos:
            return 0
        if enviar(nuevos):
            _bd.executemany("INSERT OR IGNORE INTO notificados (id) VALUES (?)", [(e["id"],) for e in nuevos])
            _bd.commit()
        return len(nuevos)


# ------------------------------------------------------------------ mensajes
def formatear(eventos, maximo=12):
    eventos = sorted(eventos, key=_importancia)
    criticos = sum(e["severidad"] == "CRITICAL" for e in eventos)
    titulo = f"📡 Monitoreo OSPF Mérida: {len(eventos)} cambio(s)" + (f", {criticos} crítico(s)" if criticos else "")
    lineas = [titulo, ""]
    for e in eventos[:maximo]:
        lineas.append(f"{ICONOS.get(e['severidad'], '•')} {e['evento']} · {e['equipo']}")
        lineas.append(f"   {e['detalle']}")
        lineas.append(f"   🕒 {e['fecha']}")
    if len(eventos) > maximo:
        lineas.append(f"… y {len(eventos) - maximo} cambio(s) más. Revisen el dashboard.")
    asunto = f"[{eventos[0]['severidad']}] {eventos[0]['evento']} en {eventos[0]['equipo']}"
    if len(eventos) > 1:
        asunto += f" (+{len(eventos) - 1} cambios)"
    return asunto, "\n".join(lineas)


def enviar_telegram(texto):
    if not (TELEGRAM_TOKEN and TELEGRAM_CHAT_ID):
        vista = "\n".join(f"   {c('gris', '│')} {l}" for l in texto.splitlines())
        log.info("%s\n%s", c("gris", "Vista previa (Telegram sin configurar):"), vista)
        return True
    r = requests.post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
                      json={"chat_id": TELEGRAM_CHAT_ID, "text": texto[:4000]}, timeout=10)
    if not r.ok:
        log.error("Telegram respondió %s: %s", r.status_code, r.text)
    return r.ok


def enviar_correo(asunto, texto):
    if not (SMTP_HOST and SMTP_USUARIO and CORREO_DESTINO):
        return True
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = asunto, SMTP_USUARIO, CORREO_DESTINO
    msg.set_content(texto)
    with smtplib.SMTP(SMTP_HOST, SMTP_PUERTO, timeout=15) as s:
        s.starttls()
        s.login(SMTP_USUARIO, SMTP_CLAVE)
        s.send_message(msg)
    return True


def enviar(eventos):
    """Manda por los dos canales. Regresa True si al menos uno funcionó."""
    asunto, texto = formatear(eventos)
    resultados = []
    for nombre, funcion, args in (("Telegram", enviar_telegram, (texto,)), ("correo", enviar_correo, (asunto, texto))):
        try:
            resultados.append(funcion(*args))
        except Exception as e:
            log.error("Falló el envío por %s: %s", nombre, e)
            resultados.append(False)
    canales = []
    for nombre, ok, configurado in (("Telegram", resultados[0], TELEGRAM_TOKEN and TELEGRAM_CHAT_ID),
                                    ("Correo", resultados[1], SMTP_HOST and SMTP_USUARIO and CORREO_DESTINO)):
        marca = c("gris", "sin configurar") if not configurado else (c("verde", "✓") if ok else c("rojo", "✗"))
        canales.append(f"{nombre} {marca}")
    log.info("📨 %s · %s", c("negrita", asunto), " · ".join(canales))
    return any(resultados)


# ----------------------------------------------- sondeo y vigilancia del Monitor
class Vigilante:
    def __init__(self):
        self.detener = threading.Event()
        self.fallos = 0
        self.monitor_caido = False

    def _get(self, ruta, **params):
        r = requests.get(f"{MONITOR_URL}{ruta}", params=params, headers={"X-API-Key": API_KEY}, timeout=8)
        r.raise_for_status()
        return r.json()

    def _revisar_salud(self):
        try:
            salud = self._get("/api/v1/health")
            atrasado = (salud.get("segundos_desde_ultimo_ciclo") or 0) > 4 * salud.get("intervalo", 30)
            ok = not atrasado
        except requests.RequestException:
            ok = False
        if ok:
            if self.monitor_caido:
                enviar_simple("🟢 El servidor Monitor volvió a responder. El monitoreo sigue normal.")
            self.fallos, self.monitor_caido = 0, False
            return True
        self.fallos += 1
        if self.fallos >= FALLOS_MONITOR and not self.monitor_caido:
            self.monitor_caido = True
            enviar_simple(f"🔴 El servidor Monitor ({MONITOR_URL}) no responde o dejó de recolectar datos. "
                          "No se están vigilando los equipos.")
        return False

    def _consultar_eventos(self):
        if _bd.execute("SELECT valor FROM meta WHERE clave='base'").fetchone() is None:
            # Primera vez: no avisar del historial viejo, solo de lo que pase de aquí en adelante.
            ultimos = self._get("/api/v1/events", limite=1, orden="desc")
            _bd.execute("INSERT INTO meta VALUES ('base', ?)", (str(ultimos[0]["id"] if ultimos else 0),))
            _bd.commit()
            return
        eventos = self._get("/api/v1/events", desde_id=_ultimo_id(), orden="asc", limite=500)
        if eventos:
            n = procesar(eventos)
            if n:
                log.info("%d evento(s) recuperados por consulta (no llegaron por webhook)", n)

    def correr(self):
        while not self.detener.is_set():
            try:
                if self._revisar_salud():
                    self._consultar_eventos()
            except Exception as e:
                log.warning("Error al consultar el Monitor: %s", e)
            self.detener.wait(CADA_CUANTO_CONSULTA)


def enviar_simple(texto):
    try:
        enviar_telegram(texto)
    except Exception as e:
        log.error("Telegram: %s", e)
    try:
        enviar_correo(texto[:70], texto)
    except Exception as e:
        log.error("Correo: %s", e)


vigilante = Vigilante()


@asynccontextmanager
async def ciclo_de_vida(app):
    def estado_canal(listo):
        return "configurado" if listo else "sin configurar (solo vista previa)"
    banner("🤖 Bot de notificaciones · CDMX",
           f"Monitor: {MONITOR_URL} · revisa cada {CADA_CUANTO_CONSULTA} s",
           f"Telegram: {estado_canal(TELEGRAM_TOKEN and TELEGRAM_CHAT_ID)}",
           f"Correo: {estado_canal(SMTP_HOST and SMTP_USUARIO and CORREO_DESTINO)}",
           "Detener: Ctrl + C")
    threading.Thread(target=vigilante.correr, name="vigilante", daemon=True).start()
    yield
    vigilante.detener.set()


app = FastAPI(title="Bot de notificaciones - CDMX", lifespan=ciclo_de_vida)


@app.post("/webhook")
def webhook(cuerpo: dict, x_api_key: Optional[str] = Header(None)):
    if x_api_key != WEBHOOK_KEY:
        raise HTTPException(status_code=401, detail="Llave inválida")
    n = procesar(cuerpo.get("eventos", []))
    return {"notificados": n}


@app.post("/prueba")
def prueba(x_api_key: Optional[str] = Header(None)):
    """Manda un mensaje de prueba por Telegram y correo."""
    if x_api_key != WEBHOOK_KEY:
        raise HTTPException(status_code=401, detail="Llave inválida")
    enviar_simple("✅ Prueba del bot de monitoreo OSPF: Telegram y correo funcionando.")
    return {"ok": True}


@app.get("/health")
def health():
    return {"estado": "ok", "monitor_caido": vigilante.monitor_caido, "ultimo_id_notificado": _ultimo_id()}
