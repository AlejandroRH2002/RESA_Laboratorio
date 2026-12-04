# Respaldos (CDMX · RESP 10.10.23.162)

Servidor **Gitea** con dos repositorios:
- `monitor-ospf` (o espejo de este repo de GitHub): el código del proyecto. La rúbrica pide que esté en el servidor Git **local**.
- `network-configs`: historial de configuraciones de PERIFERICO, UADY-CENTRO, SWC y OPNSense-MERIDA.

El Monitor revisa la configuración de cada equipo en cada ciclo. **Cuando cambia**, escribe el archivo del equipo (`PERIFERICO.cfg`, `OPNSense-MERIDA.xml`, …), hace commit y push a `network-configs`, y genera el evento `CONFIG_CAMBIADA` (llega al Bot y a Grafana). El código está en `laboratorio/Monitor/monitor/respaldos.py`.

## Instalación de Gitea (ya hecha en la VM RESP)

1. IP fija `10.10.23.162/24` en `/etc/netplan/50-cloud-init.yaml` (con `dhcp4: false`) y `sudo netplan apply`.
2. Docker y Gitea:
   ```bash
   sudo apt update && sudo apt install -y docker.io
   sudo systemctl enable --now docker
   sudo docker run -d --name gitea --restart always \
     -p 3000:3000 -p 2222:22 -v gitea:/data \
     -e GITEA__server__ROOT_URL=http://10.10.23.162:3000/ \
     gitea/gitea:latest
   ```
3. Configuración inicial en `http://10.10.23.162:3000`: SQLite3, puerto SSH `2222`, URL `http://10.10.23.162:3000/`. La primera cuenta registrada queda como administradora.
4. Cerrar el registro y pedir inicio de sesión:
   ```bash
   sudo docker exec gitea sed -i \
     -e 's/^DISABLE_REGISTRATION *=.*/DISABLE_REGISTRATION = true/' \
     -e 's/^REQUIRE_SIGNIN_VIEW *=.*/REQUIRE_SIGNIN_VIEW = true/' \
     /data/gitea/conf/app.ini
   sudo docker restart gitea
   ```

## Pendiente

1. Crear el repo privado `network-configs` (vacío, sin README).
2. Crear un token: *Configuración → Aplicaciones → Generar token*, con permiso de escritura en repositorios. Va en el `.env` del Monitor:
   ```
   CONFIGS_REMOTE=http://USUARIO:TOKEN@10.10.23.162:3000/USUARIO/network-configs.git
   ```
3. Espejo del código: **+ → Nueva migración → GitHub**, pegar `https://github.com/AlejandroRH2002/RESA_Laboratorio` y marcar **"Este repositorio será un espejo"**. Si el repo de GitHub es privado, pide un token de GitHub.
4. Cuentas para el equipo: *Administración del sitio → Cuentas de usuario → Crear cuenta*.

## Probar sin el Monitor real

En el `.env` de una copia del Monitor en modo simulado, poner `CONFIGS_REMOTE` apuntando a Gitea, borrar la carpeta local `network-configs` y correr `python simular.py cambio_config`. En Gitea deben verse los 4 respaldos iniciales y luego el commit del cambio.

## Restaurar una configuración

1. En Gitea, abrir `network-configs` → archivo del equipo → **Historial**.
2. Abrir el commit del cambio: muestra en rojo lo que se quitó y en verde lo que se agregó.
3. En el equipo, entrar a `configure terminal` y aplicar lo contrario (volver a poner las líneas rojas y quitar las verdes con `no ...`).
4. `write memory`. En el siguiente ciclo el Monitor detecta el cambio y queda un nuevo commit con la configuración restaurada.
