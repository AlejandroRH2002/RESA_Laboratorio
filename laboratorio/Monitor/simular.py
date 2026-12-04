"""Cambia el escenario simulado sin reiniciar nada (solo sirve con MODO=simulado).

Uso:
  python simular.py normal          # todo funcionando
  python simular.py falla_10g       # shutdown del enlace 10G PERIFERICO <-> UADY-CENTRO
  python simular.py cambio_config   # se agrega una descripción en PERIFERICO (prueba de respaldo en Git)
  python simular.py equipo_caido    # SWC deja de responder por SSH
"""
import sys
from pathlib import Path

MOCKS = Path(__file__).resolve().parent / "mocks"
disponibles = sorted(p.name for p in MOCKS.iterdir() if p.is_dir())

if len(sys.argv) != 2 or sys.argv[1] not in disponibles:
    actual = (MOCKS / "escenario.txt").read_text().strip()
    print(f"Escenario actual: {actual}\nUso: python simular.py <{'|'.join(disponibles)}>")
    sys.exit(1)

(MOCKS / "escenario.txt").write_text(sys.argv[1] + "\n")
print(f"Escenario cambiado a '{sys.argv[1]}'. El Monitor lo verá en el siguiente ciclo.")
