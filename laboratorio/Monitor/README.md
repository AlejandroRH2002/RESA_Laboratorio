# Monitor (Mérida · 10.20.23.6)

Motor de recolección + API REST. Cada 30 s se conecta por SSH a PERIFERICO, UADY-CENTRO, SWC y OPNSense-MERIDA, compara con la lectura anterior y **solo cuando algo cambia**:
- guarda el evento en la BD (`events_log`) y actualiza las tablas de estado,
- avisa al Bot por webhook,
- si cambió una configuración, hace commit + push al repo `network-configs` en Gitea (RESP).

Comandos que lee: `show cdp neighbors detail`, `show ip ospf neighbor`, `show ip route ospf`, `show ip interface brief`, `show running-config`. En OPNsense: `vtysh -c "... json"` y `/conf/config.xml`.

## Probar sin la red (modo simulado)

```bash
cd laboratorio/Monitor
python3 -m venv venv && source venv/bin/activate      # Windows: py -m venv venv ; .\venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env                                  # Windows: copy .env.example .env
uvicorn monitor.api:app --port 8000
```

En otra terminal:
```bash
python simular.py falla_10g      # shutdown del 10G
python simular.py normal         # recuperación
python simular.py cambio_config  # cambio de config -> commit en Git
python simular.py equipo_caido   # SWC no responde
```

Documentación interactiva: http://127.0.0.1:8000/docs (botón *Authorize* con la `API_KEY`).

## API (encabezado `X-API-Key`)

| Ruta | Qué regresa |
|---|---|
| `GET /api/v1/topology` | `nodes` y `edges`: estado UP/DOWN, ancho de banda, subred, `color` (green/red/yellow) |
| `GET /api/v1/routes?equipo=` | Rutas OSPF: red, siguiente salto, interfaz, costo |
| `GET /api/v1/ospf?equipo=` | Vecinos OSPF y estado |
| `GET /api/v1/events?desde=&hasta=&equipo=&tipo=&severidad=&desde_id=&limite=&orden=` | Bitácora de cambios |
| `GET /api/v1/health` | Sin llave. Si el Monitor está vivo |

Grafana debe leer **solo por la API** (plugin Infinity), nunca directo de la BD.

## Desplegar en la VM del Monitor

1. Clonar el repo, crear el venv e instalar como arriba.
2. En `.env`:
   ```
   MODO=ssh
   DB_URL=mysql+pymysql://monitor:CLAVE@10.20.23.10/monitoreo
   API_KEY=<una llave propia>
   SSH_USUARIO=...
   SSH_CLAVE=...
   CONFIGS_REMOTE=http://USUARIO:TOKEN@10.10.23.162:3000/USUARIO/network-configs.git
   BOT_WEBHOOK_URL=http://10.10.23.161:8001/webhook
   BOT_WEBHOOK_KEY=<la misma que en el Bot>
   ```
3. En `equipos.yaml`: IPs reales de gestión (de preferencia loopbacks) y velocidades que no se deduzcan del nombre de la interfaz.
4. **Probar la lectura real antes de arrancar:** `python capturar.py`. Dice cuántos vecinos, rutas e interfaces leyó de cada equipo y guarda las salidas en `mocks/real/` (no se suben a Git). Con `python simular.py real` se puede seguir probando con esos datos sin la red.
5. Arrancar: `uvicorn monitor.api:app --host 0.0.0.0 --port 8000`.

### Servicio systemd (`/etc/systemd/system/monitor-ospf.service`)
```ini
[Unit]
Description=Monitor OSPF
After=network-online.target

[Service]
WorkingDirectory=/home/USUARIO/RESA_Laboratorio/laboratorio/Monitor
ExecStart=/home/USUARIO/RESA_Laboratorio/laboratorio/Monitor/venv/bin/uvicorn monitor.api:app --host 0.0.0.0 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```
`sudo systemctl enable --now monitor-ospf`

### OPNsense
Requiere el plugin `os-frr`. Como `root` abre un menú al entrar por SSH, conviene un usuario con shell `/bin/sh` y `sudo`. En ese caso, en `equipos.yaml` dentro del equipo:
```yaml
    comandos:
      ospf: sudo vtysh -c "show ip ospf neighbor json"
      rutas: sudo vtysh -c "show ip route ospf json"
      config: sudo cat /conf/config.xml
```

## Cómo detecta cambios

- La primera lectura es la línea base (no avisa). Al reiniciar carga el último estado de la BD.
- Un equipo cuenta como caído tras **2 lecturas fallidas seguidas**; un cambio de DR/BDR no es falla; se ignoran las líneas de la config que cambian solas.
- Los enlaces se arman por subred `/30` y se confirman con CDP u OSPF.
- Eventos: `ENLACE_CAIDO/RECUPERADO`, `OSPF_VECINO_PERDIDO/RECUPERADO/NUEVO`, `RUTA_CAMBIADA/NUEVA/ELIMINADA`, `EQUIPO_CAIDO/RECUPERADO`, `CONFIG_CAMBIADA`, `INTERFAZ_*`.

## Archivos

| Archivo | Qué hace |
|---|---|
| `monitor/api.py` | API REST; al arrancar inicia el motor |
| `monitor/motor.py` | Ciclo de lectura, guardado, webhook |
| `monitor/estado.py` | Estado en memoria, diff y topología |
| `monitor/parser.py` | TextFSM (Cisco) y JSON (OPNsense) |
| `monitor/fuentes.py` | Lectura simulada o por SSH |
| `monitor/db.py` | Tablas y consultas (SQLAlchemy) |
| `monitor/respaldos.py` | Commit y push de configuraciones |
| `mocks/` | Salidas simuladas por escenario |
