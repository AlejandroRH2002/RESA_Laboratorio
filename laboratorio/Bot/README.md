# Bot de notificaciones (CDMX · 10.10.23.161)

Avisa por **Telegram y correo** cada cambio que detecta el Monitor, sin repetir avisos.

- **Webhook:** el Monitor le manda los eventos a `POST /webhook` en cuanto los detecta.
- **Respaldo:** cada 15 s consulta `/api/v1/events` por si algún webhook no llegó.
- **Sin duplicados:** guarda los id ya notificados en `notificados.db`.
- **Vigila al Monitor:** si deja de responder, avisa (🔴) y avisa cuando regresa (🟢).
- Junta los eventos de un mismo ciclo en un solo mensaje: primero equipos y enlaces, luego OSPF, al final rutas.

## Instalación

```bash
cd laboratorio/Bot
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
nano .env
```

En el `.env`:
- `MONITOR_URL=http://10.20.23.6:8000`
- `API_KEY` y `BOT_WEBHOOK_KEY`: **las mismas** que tiene el `.env` del Monitor.
- **Telegram:** con `@BotFather` → `/newbot` sale el token. Para el chat ID: mandarle un mensaje al bot (o agregarlo a un grupo y escribir ahí) y abrir `https://api.telegram.org/bot<TOKEN>/getUpdates`; el número de `"chat":{"id":...}` es el `TELEGRAM_CHAT_ID` (en grupos es negativo, con todo y el signo).
- **Correo (Gmail):** activar verificación en dos pasos y crear una *contraseña de aplicación* en `myaccount.google.com/apppasswords`. Va en `SMTP_CLAVE`. `CORREO_DESTINO` acepta varios correos separados por coma.

## Arrancar y probar

```bash
uvicorn bot:app --host 0.0.0.0 --port 8001
curl -X POST -H "X-API-Key: <BOT_WEBHOOK_KEY>" http://127.0.0.1:8001/prueba
```
Debe llegar "✅ Prueba del bot…" por Telegram y por correo. Si un canal no está configurado, el mensaje solo se muestra en la terminal.

### Servicio systemd (`/etc/systemd/system/bot-ospf.service`)
```ini
[Unit]
Description=Bot de notificaciones OSPF
After=network-online.target

[Service]
WorkingDirectory=/home/USUARIO/RESA_Laboratorio/laboratorio/Bot
ExecStart=/home/USUARIO/RESA_Laboratorio/laboratorio/Bot/venv/bin/uvicorn bot:app --host 0.0.0.0 --port 8001
Restart=always

[Install]
WantedBy=multi-user.target
```
`sudo systemctl enable --now bot-ospf`

El `.env` tiene el token y la contraseña: no se sube al repo (está en `.gitignore`).
