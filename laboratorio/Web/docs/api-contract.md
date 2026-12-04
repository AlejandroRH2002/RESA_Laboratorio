# Contrato provisional con el Monitor

## Transporte

Las tres lecturas son `GET` y devuelven JSON. Usar `200` con colecciones vacías cuando se completó la lectura y no hay registros. Usar `401` o `403` para problemas de autenticación y `503` para indisponibilidad temporal. El proxy de Grafana envía un encabezado configurable. Desarrollo usa `X-API-Key`. Producción admite, por ejemplo, `X-API-Key` con su valor o `Authorization` con `Bearer <JWT>`.

Cada recurso devuelve `collected_at` con la fecha de la última recolección exitosa del recurso, ISO 8601 con zona horaria, preferentemente UTC. `simulated` es opcional para el Monitor real. La actualización del timestamp debe reflejar una nueva recolección. El dashboard compara esas marcas para distinguir datos antiguos de respuestas recientes.

## Recursos

| Recurso | Colecciones | Campos |
|---|---|---|
| `/api/v1/topology` | `nodes`, `links` | Nodos: `id`, `name`, `type`. Enlaces: `id`, `source`, `target`, `source_interface`, `target_interface`, `bandwidth_mbps`, `subnet`, `status`, `last_change`, `recent_change`. |
| `/api/v1/routes` | `routes` | `device`, `destination`, `next_hop`, `interface`, `cost`, `protocol`, `status`, `link_id` opcional. |
| `/api/v1/events` | `events` | `id`, `timestamp`, `device`, `type`, `description`, `severity`, `current_status` opcional. |

- Los identificadores son cadenas estables. Dos enlaces paralelos tienen IDs distintos. Mantener enlaces caídos en la respuesta. Usar `UP`, `DOWN` o `UNKNOWN`. Los campos de interfaz, ancho de banda, subred y último cambio aceptan `null` cuando se desconocen. Ancho de banda en Mbps y subred CIDR.
- Una ruta usa `OSPF` y estado `ACTIVE`, `STANDBY` o `INACTIVE`. El filtro opcional `device` recibe el ID del nodo. Para el dashboard, la consulta sin filtro trae las rutas de todos los nodos y el filtro se aplica en pantalla.
- Los eventos se devuelven con los más recientes primero. Tipos acordados provisionalmente: `LINK_DOWN`, `LINK_UP`, `ROUTE_CHANGE`, `ADJACENCY_DOWN`, `ADJACENCY_UP`. Se permiten otros tipos. Severidades: `CRITICAL`, `WARNING`, `INFO`. Filtros opcionales exactos `device` y `type`, límites inclusivos `since` y `until` con zona horaria, y `limit` de 1 a 500 en el simulador. El dashboard filtra localmente la porción que trae la consulta sin parámetros.

## Ejemplos y OpenAPI

Las respuestas de topología y rutas están en `mock-api/data/topology.json` y `mock-api/data/routes.json`. Los nombres, subredes de enlaces y velocidades provienen de la figura del PDF. Las interfaces `sim-main` y `sim-backup`, las entradas de ruta, los costos y los eventos se usan como simulación. Las interfaces reales de los enlaces quedan en `null`.

Ejemplo de respuesta de eventos:

```json
{
  "collected_at": "2026-12-02T12:00:00Z",
  "simulated": true,
  "events": [
    {
      "id": "sim-event-1",
      "timestamp": "2026-12-02T11:59:47Z",
      "device": "periferico",
      "type": "LINK_DOWN",
      "description": "Enlace principal de 10 Gbps",
      "severity": "CRITICAL",
      "current_status": "DOWN"
    }
  ]
}
```

El [esquema OpenAPI incluido](openapi.json) se generó desde FastAPI. Con el simulador levantado, también puedes exportarlo de `http://127.0.0.1:8000/openapi.json` o consulta `/docs`. Los modelos están en `mock-api/models.py`. Pendiente con el responsable de Monitor: validar nombres y tipos, ventana y paginación de eventos, timestamp de captura, URL/TLS, credencial y renovación de JWT si se elige ese mecanismo. Acordar también qué significa `recent_change`. La simulación lo mantiene durante dos minutos.

## Acuerdo para la integración

- Configura URL base, nombre del encabezado y valor en `MONITOR_URL`, `MONITOR_AUTH_HEADER` y `MONITOR_AUTH_VALUE`. Infinity ejecuta los GET desde Grafana, sin exponer el encabezado al navegador. El origen permitido debe corresponder a la URL configurada.
- Cada respuesta es un objeto con `collected_at` (string ISO 8601 con zona) y sus colecciones (arrays). `simulated` es un booleano opcional para producción. Identificadores y estados son strings, `cost` y `bandwidth_mbps` son números enteros, `recent_change` es booleano. Consulta [OpenAPI](openapi.json) para obligatoriedad, nulabilidad y esquema exacto del simulador.
- Ejemplos de cuerpos vacíos válidos: `{"collected_at":"2026-12-02T12:00:00Z","nodes":[],"links":[]}` para topología y `{"collected_at":"2026-12-02T12:00:00Z","routes":[]}` para rutas. Las [fixtures de topología](../mock-api/data/topology.json) y [rutas](../mock-api/data/routes.json) contienen entradas completas.
- El panel considera antigua una colección tras 90 s. HTTP 503 o una respuesta inválida pueden generar estado indeterminado. Una lectura correcta con cero enlaces muestra disponibilidad sin valor. El porcentaje es enlaces UP entre enlaces de la lectura y se refiere a ese instante; el uptime histórico requiere otra métrica.
- Antes de integrar, intercambiar muestras reales para validar IDs persistentes, extremos y campos opcionales, acordar filtros y límite de eventos, probar autenticación y TLS desde el contenedor y validar la cadencia de recolección con relojes sincronizados.

## Conexión al Monitor del equipo

El equipo confirmó GET `/api/v1/topology` y encabezado `X-API-Key` para `http://192.168.249.146:8000`. El JSON real y los endpoints de rutas y eventos siguen pendientes. El OpenAPI versionado describe el simulador y el contrato provisional. Infinity conserva rutas relativas y utiliza `MONITOR_URL`, `MONITOR_AUTH_HEADER` y el valor seguro `MONITOR_AUTH_VALUE`. La URL prevista en XCP-ng es `http://10.10.23.162:8000`. Confirma esa asignación con el equipo antes del despliegue.
