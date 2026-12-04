# RESA Laboratorio

Proyecto de redes para monitorear OSPF entre Mérida y CDMX. El Monitor descubre la topología a partir de CDP y OSPF, detecta cambios de enlaces, vecinos y rutas, registra los eventos en la base de datos y publica una API REST autenticada. Grafana visualiza esos datos y el bot envía alertas por Telegram y correo. El servicio de respaldos conserva en Git los cambios de configuración de los equipos.

## Estructura del equipo

| Carpeta | Componente | Instalación |
| --- | --- | --- |
| [`laboratorio/Web`](laboratorio/Web/) | Grafana e Infinity | VM WEB en CDMX |
| `laboratorio/Monitor` | Recolección, detección de cambios y API REST | VM Monitor en Mérida |
| `laboratorio/BD` | Esquema y preparación de MariaDB | VM de base de datos en Mérida |
| `laboratorio/Bot` | Notificaciones por Telegram y correo | VM Bot/SMTP en CDMX |
| `laboratorio/Respaldos` | Preparación de Git/Gitea y respaldos | VM RESP en CDMX |

La carpeta Web ya está disponible. Los demás nombres son la estructura propuesta para que cada responsable agregue su módulo.

## Cómo contribuir

1. Clona este repositorio y crea una rama para tu módulo.
2. Crea tu carpeta bajo `laboratorio/`. Incluye el código, las dependencias fijadas, los scripts de instalación y un README con los pasos para la VM correspondiente.
3. Sube plantillas con valores de ejemplo y deja las credenciales, configuraciones reales, bases de datos, capturas de red y respaldos fuera de este repositorio. Mantén los respaldos de dispositivos en el repositorio dedicado.
4. Prueba el módulo en su VM y comparte los cambios mediante un pull request. Cada responsable puede clonar el repositorio en su VM y ejecutar los pasos desde su propia carpeta.

## Integración y demostración

Grafana y el bot consultan la API REST del Monitor. El Monitor administra la persistencia en MariaDB. Antes de desplegar, el equipo debe confirmar las direcciones y los puertos de las VMs, el contrato de la API y cómo compartir los secretos.

En la demostración, al caer el enlace principal de 10 Gbps, el sistema debe reflejar en menos de 60 segundos el estado del enlace y la conmutación al respaldo de 1 Gbps, registrar el cambio y emitir las alertas. La recuperación comprueba la vuelta a la ruta preferida. Una prueba adicional comprueba el respaldo automático tras un cambio de configuración.

Consulta [cómo iniciar y desplegar Web](laboratorio/Web/README.md).
