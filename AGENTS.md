# Desarrollo del WEB-Server OSPF

Las rutas de este documento y los comandos del módulo Web se interpretan desde `laboratorio/Web`.

- Mantén el alcance en el WEB-Server. Grafana consulta la API del Monitor a través de Infinity. Excluye conexiones directas a la base de datos, SSH a equipos de red y modificaciones de infraestructura externa.
- Usa la sección 3.3, el criterio WEB de la rúbrica y las pruebas de conmutación y recuperación del PDF como referencia. Las asignaciones actuales de infraestructura y las referencias del PDF se documentan en docs/requirements.md.
- `compose.yaml` es la base, con `compose.dev.yaml`, `compose.integration.yaml` y `compose.prod.yaml` como modos excluyentes. Conserva los proyectos y volúmenes separados. Producción contiene únicamente Grafana.
- Cambios de formato requieren mantener alineados `mock-api/models.py`, las fixtures, las consultas Infinity, el consumidor y `docs/api-contract.md`. Trata interfaces, costos y rutas del mock como simulados.
- Conserva los IDs de nodos y enlaces y retén los enlaces caídos. Prioriza DOWN sobre cambio reciente. Distingue fallos de integración de fallos de red.
- Mantén secretos en `.env` ignorado y `secureJsonData`. Usa versiones fijadas y documenta requisitos y decisiones en español. Mantén los scripts Bash con finales LF.
- Comandos de Bash: `bash scripts/deploy.sh dev`, `bash scripts/healthcheck.sh dev`, `bash scripts/test-scenarios.sh`, `bash scripts/test-grafana.sh`, `bash scripts/stop.sh dev`. Valida el dashboard en Grafana según `docs/acceptance-tests.md`.
- Ejecuta pruebas locales antes de reportar verificación. Registra los bloqueos y resultados que quedan pendientes. El acceso a la VM requiere solicitud del usuario.
