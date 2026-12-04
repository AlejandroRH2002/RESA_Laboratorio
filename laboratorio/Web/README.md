# Web · OSPF Network Monitor

Grafana consulta al Monitor mediante Infinity y refresca el dashboard cada 10 segundos. El modo de desarrollo incluye una API simulada para probar la vista de topología, rutas y eventos.

## Desarrollo

Ejecuta estos comandos desde `laboratorio/Web`. Se requiere Docker Engine con Compose y Bash. En Windows puedes usar WSL con la integración de Docker Desktop.

```bash
cp -n .env.example .env
# Edita .env para establecer las credenciales de desarrollo.
bash scripts/deploy.sh dev
bash scripts/test-scenarios.sh
bash scripts/test-grafana.sh
```

Abre el [dashboard local](http://127.0.0.1:3000/d/ospf-monitor) y usa las credenciales de `.env`. Los escenarios están disponibles en [Swagger](http://127.0.0.1:8000/docs).

## Integración y producción

Usa `.env.integration.example` como plantilla para `.env.integration` y ejecuta `bash scripts/deploy.sh integration` para probar un Monitor desde tu equipo. Usa `.env.prod.example` como plantilla para `.env.prod` en la VM WEB de Ubuntu y ejecuta `bash scripts/deploy.sh prod`. Ambos modos levantan solamente Grafana y requieren Python 3 en el host para la prueba previa de la API.

Define `MONITOR_URL`, `MONITOR_AUTH_HEADER`, `MONITOR_AUTH_VALUE` y las credenciales de Grafana en el archivo de cada entorno. En producción define también `GRAFANA_ROOT_URL` con la dirección confirmada de la VM. El contexto del equipo y la configuración de trabajo manejan distintas IP para el despliegue. Confírmalas antes de arrancar producción. Consulta [asignaciones y requisitos](docs/requirements.md).

Usa `bash scripts/healthcheck.sh <modo>` para revisar el servicio y `bash scripts/stop.sh <modo>` para detenerlo conservando su volumen.

- [Contrato del Monitor](docs/api-contract.md)
- [OpenAPI del simulador](docs/openapi.json)
- [Pruebas de aceptación](docs/acceptance-tests.md)
