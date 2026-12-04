"""Se conecta por SSH a los equipos reales y guarda sus salidas en mocks/real/.

Sirve para dos cosas:
  1. Comprobar en el laboratorio que el SSH y el parseo funcionan con los equipos de verdad.
  2. Llevarse las salidas reales y seguir probando en casa con:  python simular.py real

Uso (desde la VM del Monitor o cualquier compu que llegue a los equipos):
  python capturar.py
Usa las IPs de equipos.yaml y el usuario/clave SSH del .env.
OJO: las configuraciones reales pueden traer contraseñas cifradas; mocks/real/ no se sube a Git.
"""
from monitor import config
from monitor.fuentes import FuenteSSH
from monitor.parser import parsear

fuente = FuenteSSH()
for equipo in config.EQUIPOS:
    nombre = equipo["nombre"]
    print(f"\n== {nombre} ({equipo['ip']})")
    try:
        salidas = fuente.leer_todo(equipo)
    except Exception as e:
        print(f"   ERROR de conexión: {e}")
        continue

    carpeta = config.MOCKS_DIR / "real" / nombre
    carpeta.mkdir(parents=True, exist_ok=True)
    for clave, texto in salidas.items():
        (carpeta / f"{clave}.txt").write_text(texto, encoding="utf-8")

    datos = parsear(equipo, salidas)
    print(f"   Interfaces: {len(datos['interfaces'])} | Vecinos OSPF: {len(datos['ospf'])} | "
          f"Rutas OSPF: {len(datos['rutas'])} | Vecinos CDP: {len(datos['cdp'])} | Subredes: {len(datos['subredes'])}")
    for clave in salidas:
        if not salidas[clave].strip():
            print(f"   AVISO: la salida de '{clave}' vino vacía")
    print(f"   Guardado en {carpeta}")

print("\nSi algún número salió en 0 y no debería, mándame los archivos de mocks/real/ de ese equipo.")
