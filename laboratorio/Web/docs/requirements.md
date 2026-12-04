# Requerimientos trazables del WEB-Server

Fuente: Especificación de Requerimientos - Sistema de Monitoreo OSPF, seis páginas. El PDF se conserva fuera del repositorio. La dirección oficial figura como **10.10.23.151** (§2, p. 2 y §3.3, p. 3). El PDF indica Monitor **10.20.23.6** y BD externa **10.20.23.10**. El equipo asignó WEB **10.10.20.161** y Monitor **10.10.23.162:8000** para XCP-ng, pendientes de comprobación. **10.10.20.160** fue la referencia WEB anterior. El Monitor de integración vive en **192.168.249.146:8000**. El WEB-Server sirve Grafana por el puerto **3000**.

El contexto del equipo del 3 de diciembre propone WEB **10.10.23.160**, Monitor **10.20.23.6**, Bot **10.10.23.161** y RESP **10.10.23.162**. Estas asignaciones difieren de la configuración de trabajo. Confirma el destino de WEB y la URL de Monitor antes de usar el modo de producción.

| ID | Fuente | Criterio de aceptación | Responsable y dependencia | Estado local y prueba |
|---|---|---|---|---|
| INT-WEB-01 | §2 p. 2, §3.1 p. 3 | Topología, rutas y eventos en JSON por REST autenticada; comunicación entre sedes por el Monitor | Infinity; requiere API Key o JWT y contrato acordado | Implementado con mock; suite REST e Infinity A/B/C |
| RF-WEB-01 | §1 p. 1, §3.3 p. 3, §6 p. 5 | Grafo dinámico con estado, velocidad, subred y enlaces paralelos de 10 y 1 Gbps distinguibles | SVG; datos de topología del Monitor | Implementado con mock; QA-01/02/05 |
| RF-WEB-02 | §3.3 p. 3, §6 p. 5 | Rutas activas filtrables por dispositivo, interfaz, siguiente salto y costo | Panel; rutas del Monitor | Implementado con mock; QA-02/03/04 |
| RF-WEB-03 | §3.3 p. 3, §6 p. 5 | Eventos recientes sin recarga, cada 10–15 s o WebSocket | Grafana e Infinity; eventos del Monitor | Polling de 10 s; QA-02/03 |
| INT-WEB-02 | §7 p. 6 | Caída principal en rojo y conmutación al respaldo en menos de 60 s; al recuperar, vuelve la ruta preferida | Monitor y WEB; Bot y BD verifican sus efectos propios | Simulación local; QA-02/03; medición real pendiente |
| OPS-WEB-01 | §3.5 p. 4, §6 p. 6 | Código en ramas y README de instalación; contribución WEB al repositorio de equipo | Equipo WEB y servidor Git | Historial Git local; alojamiento y módulos externos pendientes |

La §4 (p. 4) recomienda tecnologías de visualización; Grafana, Infinity y SVG implementan la función con el stack existente. El WEB-Server consume resultados. El Monitor recolecta datos, detecta cambios y hace respaldos, la BD conserva el historial y el Bot opera las alertas. La tercera prueba de §7 corresponde al Monitor y Git.

## Mejoras adicionales del proyecto

| ID | Criterio | Componente | Evidencia |
|---|---|---|---|
| RNF-WEB-01 | Acceso con datos vacíos, antiguos o API indisponible, sin declarar healthy | Panel SVG | QA-06/07/08 |
| RNF-WEB-02 | Instalación reproducible, persistencia y dashboard como código | Compose, volumen y aprovisionamiento | QA-09 |
| RNF-WEB-03 | Grafo ajustable y usable por teclado | Panel SVG | QA-04/10 |

Consulta las [pruebas de aceptación](acceptance-tests.md) para validar cada comportamiento.
