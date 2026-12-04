"""De dónde salen los datos de cada equipo.

- FuenteSimulada: lee archivos de texto de mocks/<escenario>/<equipo>/.
- FuenteSSH: se conecta a los equipos reales (Netmiko para Cisco, Paramiko para OPNsense).

Las dos regresan lo mismo: un diccionario {clave: texto_de_salida}, así el resto
del programa no sabe ni le importa de dónde vino la información.
"""
from . import config

COMANDOS_CISCO = {
    "cdp": "show cdp neighbors detail",
    "ospf": "show ip ospf neighbor",
    "rutas": "show ip route ospf",
    "interfaces": "show ip interface brief",
    "config": "show running-config",
}

# En OPNsense, FRR responde en JSON, así no hace falta TextFSM.
# Si el usuario no es root, anteponer "sudo " a los comandos de vtysh.
COMANDOS_OPNSENSE = {
    "ospf": 'vtysh -c "show ip ospf neighbor json"',
    "rutas": 'vtysh -c "show ip route ospf json"',
    "config": "cat /conf/config.xml",
}


class EquipoInalcanzable(Exception):
    pass


class FuenteSimulada:
    """Lee las salidas de archivos. El escenario activo está en mocks/escenario.txt."""

    def escenario(self):
        archivo = config.MOCKS_DIR / "escenario.txt"
        nombre = archivo.read_text().strip() if archivo.exists() else ""
        return nombre or "normal"

    def leer_todo(self, equipo):
        nombre = equipo["nombre"]
        escenario = self.escenario()
        if (config.MOCKS_DIR / escenario / nombre / "CAIDO").exists():
            raise EquipoInalcanzable(f"{nombre} no responde (simulado)")
        claves = COMANDOS_OPNSENSE if equipo["tipo"] == "opnsense" else COMANDOS_CISCO
        salidas = {}
        for clave in claves:
            for carpeta in (escenario, "normal"):
                archivo = config.MOCKS_DIR / carpeta / nombre / f"{clave}.txt"
                if archivo.exists():
                    salidas[clave] = archivo.read_text(encoding="utf-8")
                    break
        return salidas


class FuenteSSH:
    """Se conecta por SSH a los equipos reales. Una sesión por equipo en cada ciclo."""

    def leer_todo(self, equipo):
        if equipo["tipo"] == "opnsense":
            return self._opnsense(equipo)
        return self._cisco(equipo)

    def _cisco(self, equipo):
        from netmiko import ConnectHandler

        try:
            with ConnectHandler(
                device_type="cisco_ios",
                host=equipo["ip"],
                username=equipo.get("usuario", config.SSH_USUARIO),
                password=equipo.get("clave", config.SSH_CLAVE),
                secret=equipo.get("enable", config.SSH_CLAVE),
                timeout=15,
            ) as con:
                if not con.check_enable_mode():
                    con.enable()
                return {clave: con.send_command(cmd, read_timeout=30) for clave, cmd in COMANDOS_CISCO.items()}
        except Exception as e:
            raise EquipoInalcanzable(f"{equipo['nombre']}: {e}") from e

    def _opnsense(self, equipo):
        import paramiko

        comandos = {**COMANDOS_OPNSENSE, **(equipo.get("comandos") or {})}
        cliente = paramiko.SSHClient()
        cliente.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            cliente.connect(
                equipo["ip"],
                username=equipo.get("usuario", config.SSH_USUARIO),
                password=equipo.get("clave", config.SSH_CLAVE),
                timeout=15,
                look_for_keys=False,
                allow_agent=False,
            )
            salidas = {}
            for clave, cmd in comandos.items():
                _, stdout, _ = cliente.exec_command(cmd, timeout=30)
                salidas[clave] = stdout.read().decode("utf-8", "replace")
            return salidas
        except Exception as e:
            raise EquipoInalcanzable(f"{equipo['nombre']}: {e}") from e
        finally:
            cliente.close()


def crear_fuente():
    return FuenteSSH() if config.MODO == "ssh" else FuenteSimulada()
