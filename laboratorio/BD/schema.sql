-- Esquema de la BD del Monitor OSPF (MariaDB, servidor 10.20.23.10)
-- Uso:  sudo mysql < db/schema.sql
-- Nota: el Monitor también crea estas tablas solo al arrancar si no existen.

CREATE DATABASE IF NOT EXISTS monitoreo CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE monitoreo;

CREATE TABLE IF NOT EXISTS devices (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	hostname VARCHAR(50) NOT NULL, 
	ip VARCHAR(45), 
	tipo VARCHAR(20), 
	router_id VARCHAR(45), 
	estado VARCHAR(12), 
	ultimo_contacto DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (hostname)
);

CREATE TABLE IF NOT EXISTS events_log (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	fecha DATETIME NOT NULL, 
	equipo VARCHAR(50), 
	evento VARCHAR(40), 
	detalle TEXT, 
	severidad VARCHAR(10), 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_events_equipo ON events_log (equipo);

CREATE INDEX IF NOT EXISTS ix_events_fecha ON events_log (fecha);

CREATE TABLE IF NOT EXISTS links (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	subred VARCHAR(20) NOT NULL, 
	origen VARCHAR(50), 
	intf_origen VARCHAR(50), 
	destino VARCHAR(50), 
	intf_destino VARCHAR(50), 
	ancho_banda VARCHAR(20), 
	estado VARCHAR(12), 
	descubierto_por VARCHAR(10), 
	actualizado DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (subred)
);

CREATE TABLE IF NOT EXISTS ospf_neighbors (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	equipo VARCHAR(50) NOT NULL, 
	vecino_id VARCHAR(45) NOT NULL, 
	vecino_nombre VARCHAR(50), 
	ip VARCHAR(45), 
	interfaz VARCHAR(50) NOT NULL, 
	estado VARCHAR(20), 
	actualizado DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (equipo, vecino_id, interfaz)
);

CREATE TABLE IF NOT EXISTS routing_table (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	equipo VARCHAR(50) NOT NULL, 
	red VARCHAR(20) NOT NULL, 
	siguiente_salto VARCHAR(45) NOT NULL, 
	interfaz VARCHAR(50) NOT NULL, 
	costo INTEGER, 
	activa BOOL, 
	actualizado DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (equipo, red, siguiente_salto, interfaz)
);

-- Solo el servidor Monitor puede leer y escribir (requisito 3.2).
-- Cambien 'CAMBIA_ESTA_CLAVE' y pongan la misma en DB_URL del .env del Monitor.
CREATE USER IF NOT EXISTS 'monitor'@'10.20.23.6' IDENTIFIED BY 'CAMBIA_ESTA_CLAVE';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX ON monitoreo.* TO 'monitor'@'10.20.23.6';
FLUSH PRIVILEGES;
