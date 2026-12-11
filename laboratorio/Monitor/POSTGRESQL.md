# Integración PostgreSQL (migración 001)

El backend anterior de SQLite/MariaDB se conserva. Si DB_URL usa PostgreSQL, el Monitor
utiliza el esquema ospf preexistente. No ejecuta DDL, no elimina filas y no necesita
permisos de administrador. Los cinco endpoints mantienen los nombres de campos anteriores.

## Comprobaciones antes de activar

1. Crear una copia de desarrollo separada del Monitor en servicio.
2. Configurar DB_URL mediante una variable de entorno privada o .env protegido, nunca en Git.
   Con SQLAlchemy usar postgresql+psycopg2; en Ubuntu también sirve python3-psycopg2
   con un venv que tenga acceso a los paquetes del sistema.
3. Con MODO=ssh ejecutar `python -m monitor.prueba_postgres --check`.
   Este comando no realiza SSH ni arranca la API: verifica objetos, permisos declarados
   y lectura de tablas.
4. Solicitar al administrador una BD aislada vacía terminada en _test, con la misma
   migración (adaptar el nombre de base en el guard y ALTER ROLE). No ejecutar
   la migración como monitor_engine.
5. En esa BD, con MODO=simulado, PG_ALLOW_SIMULATED=1, BOT_WEBHOOK_URL y CONFIGS_REMOTE
   vacíos, ejecutar `python -m monitor.prueba_postgres --simulate`.
   La prueba conserva las filas generadas y rechaza una BD no vacía. Los mocks y
   respaldos locales se copian a un directorio temporal.
6. Antes de producción, confirmar inventario, Router ID efectivos y acceso autorizado.
   EQUIPOS_FILE debe apuntar a un inventario real privado y MODO=ssh. No publicar
   contraseñas, configuraciones de equipos ni .env. No usar dos motores escribiendo
   simultáneamente en la misma BD.

## Decisiones y límites

- Transacción por ciclo, con estados de equipo y observaciones históricas aun sin eventos.
  Los eventos reciben ID después del commit; el webhook se llama posteriormente.
- Un fallo de lectura conserva el último snapshot válido. La fuente actual es todo-o-nada:
  las categorías intentadas se marcan FAILED ante un error global. No se atribuye un
  fallo de parser a una categoría concreta. Los timestamps de recolección por equipo
  representan la ventana del ciclo, no una medición individual de cada comando.
- OPNsense no entrega un inventario completo de interfaces ni consulta LLDP en la
  fuente actual; las categorías no implementadas quedan NOT_ATTEMPTED. No se inventan
  áreas, costos de interfaz, velocidades medidas, prioridades ni identificadores.
- Los enlaces externos sin IP/interfaz conocida no se inventan en PostgreSQL.
  La desaparición de un enlace conocido se conserva como UNKNOWN con evidence.present=false.
- Eventos: severidad textual INFO/WARNING/CRITICAL se almacena como 6/4/2;
  la API devuelve texto. No se insertan automáticamente los eventos simulados previos
  de SQLite en la BD real. Los IDs de eventos pertenecen a cada base de datos;
  coordinar reinicio del cursor de consumo del Bot al cambiar de backend.
- Los respaldos Git no forman parte de la transacción SQL. No se exponen líneas de
  configuraciones reales en los eventos CONFIG_CAMBIADA. El envío a Gitea y sus
  permisos se validan aparte.
- Pendiente de pruebas de integración con PostgreSQL y dispositivos reales.
