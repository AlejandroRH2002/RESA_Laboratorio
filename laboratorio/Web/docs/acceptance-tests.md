# Pruebas de aceptación

1. Valida ambos modos con `docker compose -f compose.yaml -f compose.<modo>.yaml config --quiet`, configurando las variables correspondientes. Inicia desarrollo con `up -d --build --wait`.
2. Ejecuta `bash scripts/test-scenarios.sh`. Valida autenticación, topología inicial, caída, recuperación, adyacencias, filtros de rutas y eventos, descubrimiento, HTTP 503, restauración, datos antiguos y colecciones vacías.
3. Inicia sesión en Grafana y abre `/d/ospf-monitor`. En administración, verifica Infinity 3.8.0 y el panel OSPF. En conexiones, comprueba el datasource **Monitor OSPF**. En la inspección del panel revisa las tres consultas con frames A, B y C.
4. Mediante Swagger envía `normal`. Comprueba cuatro nodos, cinco enlaces, dos curvas separadas entre PERIFERICO y UADY-CENTRO con 10 Gbps y 1 Gbps, y dos rutas activas. Selecciona un nodo y un enlace con teclado o ratón. Filtra por UADY-CENTRO y luego por Todos.
5. Envía `failure` y espera el refresco de 10 s. El enlace principal sigue dibujado en rojo, hay un enlace caído y 80 % de disponibilidad. Las rutas activas usan 1 Gbps. Revisa las etiquetas de caída, pérdida de adyacencia y cambio de ruta con filtros de severidad, dispositivo, fecha y tipo.
6. Envía `recovery`. El enlace vuelve operativo y se muestra amarillo durante la ventana de cambio reciente. La ruta activa vuelve a 10 Gbps y aparece el evento de recuperación. Luego envía `discovery` y comprueba cinco nodos y seis enlaces sin editar el dashboard.
7. Envía `outage` y espera el refresco. Comprueba API no disponible y estado de red indeterminado. Envía `restore` para recuperar las consultas. Usa `stale` y `empty` para verificar los estados de integración correspondientes. Con `normal` debe verse un historial vacío con topología operativa.
8. Reinicia Grafana y comprueba el acceso y la configuración. Ejecuta `down` y vuelve a ejecutar `up -d --wait` para comprobar que se conserva el volumen. Revisa en producción que solo figure Grafana.
9. En la demostración integrada, mide desde el cambio real hasta su aparición en el panel. El objetivo es menos de 60 s para la conmutación principal. Repite la medición en la recuperación y verifica el retorno de la ruta preferida.

Las pruebas REST y de navegador reinician el estado del simulador antes y después de ejecutarse.

## Pruebas automatizadas

- `bash scripts/test-scenarios.sh` prueba la API simulada desde su contenedor.
- `bash scripts/test-grafana.sh` confirma las versiones de plugins, el aprovisionamiento y los frames que devuelve Infinity mediante consultas autenticadas. Usa Python 3 en el host.
- La prueba de navegador es opcional. En un entorno Python con Playwright 1.65.3 y Chromium disponibles, ejecuta:

```bash
docker compose -f compose.yaml -f compose.dev.yaml config --format json | python3 tests/browser.py
```

La prueba web usa las credenciales de desarrollo del Compose por entrada estándar y modifica temporalmente el estado del simulador.

## Resultado local del 2 de diciembre de 2026

- Compose validado en ambos modos. El modo de producción lista únicamente Grafana.
- Construcción, despliegue repetido y healthchecks correctos en Docker Desktop con Ubuntu 24.04 en WSL.
- Validación REST e Infinity correctas. Se verificaron los frames A, B y C mediante consultas a Grafana.
- Chromium verificó enlaces paralelos, selección por teclado, filtro de rutas y eventos, cambio de ruta, refresco automático, descubrimiento, API indisponible y restaurada, información antigua y colecciones vacías. Se inspeccionó la vista de escritorio.
- Se cambió temporalmente una preferencia de Grafana y se comprobó que persistió después de reiniciar y de ejecutar `down` seguido de `up`. La preferencia original quedó restaurada.
- Las pruebas con el Monitor real y la medición de conmutación entre sedes quedan pendientes del despliegue en la VM.
