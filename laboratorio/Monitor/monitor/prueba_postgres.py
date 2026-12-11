"""Comprobación de la migración 001 y prueba de integración aislada.

--check: solo SELECT en PostgreSQL, sin arrancar el motor ni tocar equipos.
--simulate: escribe únicamente en una base de prueba vacía terminada en _test.
Ejecutar desde laboratorio/Monitor: python -m monitor.prueba_postgres --check
"""
import argparse
import shutil
import tempfile
from pathlib import Path

from sqlalchemy import text

from . import config, db


def contar(con, tabla):
    # Solo nombres constantes controlados por este módulo.
    return con.execute(text("SELECT count(*) FROM ospf." + tabla)).scalar_one()


def comprobar():
    if not db.ES_POSTGRES:
        raise RuntimeError("DB_URL debe usar PostgreSQL")
    db.crear_tablas()  # valida objetos y privilegios; no crea tablas
    with db.engine.connect() as con:
        con.execute(text("SET TRANSACTION READ ONLY"))
        datos = con.execute(text("SELECT current_database(), current_user, current_schema()")).one()
        print("Conexión y permisos declarados:", *datos)
        for tabla in ("devices", "interfaces", "links", "collection_cycles",
                      "device_collections", "interface_observations", "link_history",
                      "ospf_neighbors", "routing_table", "events_log"):
            print(f"{tabla}: {contar(con, tabla)} filas")
    print("CHECK OK (solo lectura)")


def simular():
    if config.MODO != "simulado" or not db.ES_POSTGRES:
        raise RuntimeError("Se requiere PostgreSQL y MODO=simulado")
    comprobar()
    with db.engine.connect() as con:
        nombre = con.execute(text("SELECT current_database()")).scalar_one()
        if not nombre.endswith("_test"):
            raise RuntimeError("Se requiere una BD de prueba")
        for tabla in ("devices", "interfaces", "links", "collection_cycles",
                      "device_collections", "interface_observations", "link_history",
                      "ospf_neighbors", "routing_table", "events_log"):
            if contar(con, tabla):
                raise RuntimeError("La BD de prueba debe estar vacía; no se elimina ningún dato")
    from .motor import Motor
    from .estado import Estado

    with tempfile.TemporaryDirectory(prefix="resa-pg-test-") as tmp:
        temp = Path(tmp)
        shutil.copytree(config.MOCKS_DIR, temp / "mocks")
        config.MOCKS_DIR = temp / "mocks"
        config.CONFIGS_DIR = temp / "backups"
        m = Motor()

        def ciclo(escenario):
            (config.MOCKS_DIR / "escenario.txt").write_text(escenario)
            eventos = m.ciclo()
            print(escenario, len(eventos), "eventos")
            return {e["evento"] for e in eventos}

        assert ciclo("normal") == set()
        assert len(m.estado.topologia()["nodes"]) == 4
        assert len(m.estado.topologia()["edges"]) == 5
        assert "ENLACE_CAIDO" in ciclo("falla_10g")
        assert "ENLACE_RECUPERADO" in ciclo("normal")
        ciclo("equipo_caido")
        assert "EQUIPO_CAIDO" in ciclo("equipo_caido")
        with db.engine.connect() as con:
            stale = con.execute(text("""
                SELECT count(*) FROM ospf.v_collection_freshness f
                JOIN ospf.devices d USING (device_id)
                WHERE d.hostname='SWC' AND f.is_stale
            """)).scalar_one()
            assert stale == 3, stale
        assert "EQUIPO_RECUPERADO" in ciclo("normal")
        assert "CONFIG_CAMBIADA" in ciclo("cambio_config")
        assert "CONFIG_CAMBIADA" in ciclo("normal")
        eventos = db.consultar_eventos(limite=1000)
        assert len(eventos) == 38, len(eventos)
        assert set(eventos[0]) == {"id","fecha","equipo","evento","detalle","severidad"}
        assert all(e["severidad"] == "CRITICAL" for e in db.consultar_eventos(severidad="CRITICAL"))
        assert all(e["evento"].startswith("OSPF") for e in db.consultar_eventos(tipo="OSPF"))
        assert [e["id"] for e in db.consultar_eventos(desde_id=eventos[0]["id"])] == []
        anterior = Estado()
        assert anterior.cargar(db.cargar_estado())
        assert len(anterior.topologia()["edges"]) == 5
        assert len(anterior.rutas()) == len(m.estado.rutas())
        assert len(anterior.ospf()) == len(m.estado.ospf())
        m2 = Motor()
        m2.cargado_de_bd = m2.estado.cargar(db.cargar_estado())
        assert m2.cargado_de_bd
        assert m2.ciclo() == []
        assert len(db.consultar_eventos(limite=1000)) == 38
        with db.engine.connect() as con:
            assert contar(con, "collection_cycles") == 9
            assert contar(con, "device_collections") == 36
            assert contar(con, "link_history") == 45
            assert contar(con, "interface_observations") > 0
            assert contar(con, "ospf_neighbors") > 0
            assert contar(con, "routing_table") > 0
            assert con.execute(text("SELECT count(*) FROM ospf.collection_cycles WHERE status='PARTIAL'")).scalar_one() == 2
    print("INTEGRACIÓN POSTGRESQL OK (BD de prueba; 9 ciclos, 38 eventos)")
    print("La BD de prueba conserva los datos. No se borró nada.")



def rollback_smoke():
    """Prueba DML del adaptador en una sola transacción, sin commit ni SSH.

    Las secuencias PostgreSQL no son transaccionales: pueden quedar huecos de ID.
    Los datos de prueba nunca son visibles a otros clientes.
    """
    from contextlib import contextmanager
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from uuid import uuid4
    from .db_postgres import Postgres

    comprobar()
    if config.MODO != "ssh":
        raise RuntimeError("Usa MODO=ssh para la comprobación sin conexión a equipos")

    sufijo = uuid4().hex[:12]
    a, b = "QA-A-" + sufijo, "QA-B-" + sufijo
    ips = ("192.0.2.241", "192.0.2.242")
    red = "198.51.100.0/30"
    nombres = (a, b)

    with db.engine.connect() as con:
        tx = con.begin()
        try:
            con.execute(text("SET LOCAL lock_timeout = '3s'"))
            con.execute(text("SET LOCAL statement_timeout = '10s'"))
            existe = con.execute(text("""
                SELECT count(*) FROM ospf.devices
                WHERE management_ip IN (CAST(:a AS inet), CAST(:b AS inet))
                   OR hostname IN (:na,:nb)
            """), {"a":ips[0],"b":ips[1],"na":a,"nb":b}).scalar_one()
            if existe:
                raise RuntimeError("IP de prueba ya registrada; no se modificará ningún equipo")

            class Transaccion:
                @contextmanager
                def begin(self):
                    yield con

                @contextmanager
                def connect(self):
                    yield con

            pg = Postgres(Transaccion())
            equipos, lecturas = {}, {}
            for i,nombre in enumerate(nombres):
                ahora = datetime.now(timezone.utc)
                datos = {
                    "interfaces":{"GigabitEthernet0/0":{"ip":f"198.51.100.{i+1}","estado":"UP"}},
                    "subredes":{"GigabitEthernet0/0":red},
                    "ospf":{"vecino":{"vecino_id":ips[1-i],"ip":f"198.51.100.{2-i}",
                                       "interfaz":"GigabitEthernet0/0","estado":"FULL"}},
                    "rutas":{"203.0.113.0/24":[{"siguiente_salto":f"198.51.100.{2-i}",
                                             "interfaz":"GigabitEthernet0/0","costo":10}]},
                }
                equipos[nombre]={"info":{"nombre":nombre,"ip":ips[i],"router_id":ips[i],
                                          "tipo":"cisco_ios","device_type":"ROUTER"},
                                 "estado":"UP","ultimo_contacto":ahora,"datos":datos}
                lecturas[nombre]=datos
            enlace={"origen":a,"destino":b,"intf_origen":"GigabitEthernet0/0",
                    "intf_destino":"GigabitEthernet0/0","subred":red,"ancho_banda":"1 Gbps",
                    "estado":"UP","desde":None,"descubierto_por":"CDP"}
            estado=SimpleNamespace(equipos=equipos,enlaces={red:enlace})
            ahora=datetime.now(timezone.utc)
            pg.guardar_ciclo(estado,lecturas,[],ahora,datetime.now(timezone.utc))
            equipos[b]["estado"]="DOWN"
            enlace["estado"]="DOWN"
            enlace["desde"]=datetime.now(timezone.utc)
            lecturas[b]=RuntimeError("Fallo de prueba")
            eventos=[{"equipo":b,"fecha":datetime.now(timezone.utc),"evento":"QA_ROLLBACK",
                      "detalle":"Prueba transaccional sin commit","severidad":"CRITICAL"}]
            ahora=datetime.now(timezone.utc)
            pg.guardar_ciclo(estado,lecturas,eventos,ahora,datetime.now(timezone.utc))
            filas=pg.consultar_eventos(equipo=b,tipo="QA_ROLLBACK",severidad="CRITICAL")
            assert len(filas)==1 and filas[0]["id"]==eventos[0]["id"]
            assert set(filas[0])=={"id","fecha","equipo","evento","detalle","severidad"}
            stale=con.execute(text("""
                SELECT count(*) FROM ospf.v_collection_freshness f
                JOIN ospf.devices d USING(device_id)
                WHERE d.hostname=:nombre AND f.is_stale
            """), {"nombre":b}).scalar_one()
            assert stale==3, stale
            assert con.execute(text("""
                SELECT count(*) FROM ospf.v_current_topology
                WHERE device_a_hostname IN (:a,:b) AND device_b_hostname IN (:a,:b)
                  AND status='DOWN'
            """),{"a":a,"b":b}).scalar_one()==1
            print("Escritura y lectura del adaptador OK: dos ciclos, evento y snapshot anterior")
        finally:
            tx.rollback()
            print("ROLLBACK ejecutado; no se conservaron filas de prueba.")
    with db.engine.connect() as con:
        restantes=con.execute(text("""
            SELECT count(*) FROM ospf.devices WHERE hostname IN (:a,:b)
        """),{"a":a,"b":b}).scalar_one()
        assert restantes==0
    print("ROLLBACK SMOKE OK; los IDs de secuencias pueden tener huecos.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    grupo = p.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--check", action="store_true")
    grupo.add_argument("--simulate", action="store_true")
    grupo.add_argument("--rollback-smoke", action="store_true")
    args = p.parse_args()
    if args.check:
        comprobar()
    elif args.simulate:
        simular()
    else:
        rollback_smoke()
