# Base de datos (Mérida · 10.20.23.10)

MariaDB con las tablas que pide el documento: `devices`, `links`, `ospf_neighbors`, `routing_table` y `events_log`. Solo el Monitor (`10.20.23.6`) puede leer y escribir.

## Instalación

```bash
sudo apt update && sudo apt install -y mariadb-server
```

1. Editar `schema.sql` y cambiar `CAMBIA_ESTA_CLAVE` por una contraseña propia.
2. Cargar el esquema:
   ```bash
   sudo mysql < schema.sql
   ```
3. Permitir conexiones desde la red: en `/etc/mysql/mariadb.conf.d/50-server.cnf` poner `bind-address = 0.0.0.0` y reiniciar:
   ```bash
   sudo systemctl restart mariadb
   ```
4. Abrir el puerto **solo** para el Monitor:
   ```bash
   sudo ufw allow from 10.20.23.6 to any port 3306
   sudo ufw allow OpenSSH
   sudo ufw enable
   ```

## Prueba (desde la VM del Monitor)

```bash
mysql -h 10.20.23.10 -u monitor -p monitoreo -e "SHOW TABLES;"
```

Si aparecen las 5 tablas, en el `.env` del Monitor va:
```
DB_URL=mysql+pymysql://monitor:CLAVE@10.20.23.10/monitoreo
```

## Qué se guarda

Solo se escribe cuando hay un cambio: cada cambio agrega una fila en `events_log` (fecha, equipo, evento, detalle, severidad) y actualiza el estado actual en `links`, `ospf_neighbors`, `routing_table` y `devices`.

Consultas útiles:
```sql
SELECT fecha, equipo, evento, severidad FROM events_log ORDER BY id DESC LIMIT 20;
SELECT origen, destino, subred, ancho_banda, estado FROM links;
```
