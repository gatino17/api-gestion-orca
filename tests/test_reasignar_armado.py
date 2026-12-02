import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, insert, select, update


spec = importlib.util.spec_from_file_location('_reasignar_armado_tests',
    Path(__file__).resolve().parents[1] / 'scripts' / 'reasignar_armado.py')
repair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repair)


class ReasignarArmadoTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        md = MetaData()
        self.centros = Table('centros', md, Column('id_centro', Integer, primary_key=True),
            Column('nombre', String), Column('cliente_id', Integer), Column('estado', String))
        self.armados = Table('armados', md, Column('id_armado', Integer, primary_key=True),
            Column('centro_id', Integer), Column('estado', String), Column('fecha_asignacion', String),
            Column('total_cajas_manual', Integer), Column('cajas_estado_json', String))
        self.equipos = Table('equipos_ip', md, Column('id_equipo', Integer, primary_key=True),
            Column('centro_id', Integer), Column('numero_serie', String), Column('caja', String))
        self.adjuntos = Table('armados_observacion_imagenes', md, Column('id_imagen', Integer, primary_key=True),
            Column('armado_id', Integer), Column('archivo', String), Column('nombre', String))
        self.materiales = Table('armados_materiales', md, Column('id_material', Integer, primary_key=True),
            Column('armado_id', Integer), Column('caja', String), Column('cantidad', Integer))
        self.movimientos = Table('armado_caja_movimientos', md, Column('id_movimiento', Integer, primary_key=True),
            Column('armado_id', Integer), Column('item_id', Integer))
        self.soportes = Table('soporte', md, Column('id_soporte', Integer, primary_key=True),
            Column('centro_id', Integer), Column('problema', String))
        self.actas = Table('actas_entrega', md, Column('id_acta_entrega', Integer, primary_key=True),
            Column('centro_id', Integer), Column('armado_id', Integer, nullable=True))
        md.create_all(self.engine)
        with self.engine.begin() as conn:
            conn.execute(insert(self.centros), [
                dict(id_centro=140, nombre='Chidhuapi', cliente_id=2, estado='cese'),
                dict(id_centro=179, nombre='chidhuapi', cliente_id=2, estado='activo')])
            conn.execute(insert(self.armados), dict(id_armado=27, centro_id=140, estado='prefinalizado',
                fecha_asignacion='2026-11-23', total_cajas_manual=21, cajas_estado_json='{"Caja 1":"cerrada"}'))
            conn.execute(insert(self.equipos), [dict(id_equipo=i, centro_id=140, numero_serie=f'SERIE-{i}', caja='Caja 1') for i in (1, 2, 3)])
            conn.execute(insert(self.adjuntos), [dict(id_imagen=i, armado_id=27, archivo=f'{i}.jpg', nombre=f'Plano {i}') for i in (2, 3)])
            conn.execute(insert(self.materiales), dict(id_material=1, armado_id=27, caja='Caja 1', cantidad=4))
            conn.execute(insert(self.movimientos), dict(id_movimiento=1, armado_id=27, item_id=2))
            conn.execute(insert(self.soportes), dict(id_soporte=1, centro_id=140, problema='Evento historico'))
            conn.execute(insert(self.actas), dict(id_acta_entrega=1, centro_id=140, armado_id=None))

    def tearDown(self):
        self.engine.dispose()

    def plan(self, conn, **kwargs):
        return repair.planificar(conn, 27, 140, 179, **kwargs)

    def test_traslado_atomico_conserva_series_cajas_materiales_adjuntos_e_historial(self):
        with self.engine.begin() as conn:
            plan = self.plan(conn, equipos_esperados=3, adjuntos_esperados=2)
            repair.aplicar(conn, plan)
        with self.engine.connect() as conn:
            armado = conn.execute(select(self.armados)).mappings().one()
            self.assertEqual(armado['centro_id'], 179)
            self.assertEqual(armado['estado'], 'prefinalizado')
            self.assertEqual(armado['total_cajas_manual'], 21)
            self.assertEqual(armado['fecha_asignacion'], '2026-11-23')
            equipos = conn.execute(select(self.equipos).order_by(self.equipos.c.id_equipo)).mappings().all()
            self.assertEqual([e['centro_id'] for e in equipos], [179, 179, 179])
            self.assertEqual([e['numero_serie'] for e in equipos], ['SERIE-1', 'SERIE-2', 'SERIE-3'])
            self.assertEqual(conn.execute(select(self.adjuntos.c.armado_id)).scalars().all(), [27, 27])
            self.assertEqual(conn.execute(select(self.materiales.c.armado_id)).scalar_one(), 27)
            self.assertEqual(conn.execute(select(self.movimientos.c.item_id)).scalar_one(), 2)
            self.assertEqual(conn.execute(select(self.soportes.c.centro_id)).scalar_one(), 140)
            self.assertEqual(conn.execute(select(self.actas.c.centro_id)).scalar_one(), 140)

    def test_simulacion_no_modifica_datos(self):
        with self.engine.begin() as conn:
            plan = self.plan(conn, bloquear=False)
            self.assertEqual((plan['equipos'], plan['adjuntos']), (3, 2))
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(select(self.armados.c.centro_id)).scalar_one(), 140)
            self.assertEqual(set(conn.execute(select(self.equipos.c.centro_id)).scalars()), {140})

    def test_un_error_revierte_tanto_armado_como_equipos(self):
        with self.assertRaises(RuntimeError):
            with self.engine.begin() as conn:
                repair.aplicar(conn, self.plan(conn))
                raise RuntimeError('Fallo antes del commit')
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(select(self.armados.c.centro_id)).scalar_one(), 140)
            self.assertEqual(set(conn.execute(select(self.equipos.c.centro_id)).scalars()), {140})

    def test_rechaza_cantidades_distintas_a_la_auditoria(self):
        for valores in ({'equipos_esperados': 4}, {'adjuntos_esperados': 1}):
            with self.engine.begin() as conn, self.assertRaises(ValueError):
                self.plan(conn, **valores)

    def test_no_combina_equipos_ni_armados_en_destino(self):
        with self.engine.begin() as conn:
            conn.execute(insert(self.equipos), dict(id_equipo=4, centro_id=179))
        with self.engine.begin() as conn, self.assertRaisesRegex(ValueError, 'destino ya tiene equipos'):
            self.plan(conn)
        with self.engine.begin() as conn:
            conn.execute(update(self.equipos).where(self.equipos.c.id_equipo == 4).values(centro_id=140))
            conn.execute(insert(self.armados), dict(id_armado=28, centro_id=179))
        with self.engine.begin() as conn, self.assertRaisesRegex(ValueError, 'ninguno en destino'):
            self.plan(conn)

    def test_no_mueve_otros_clientes_ni_documentos_con_centro_propio(self):
        with self.engine.begin() as conn:
            conn.execute(update(self.centros).where(self.centros.c.id_centro == 179).values(cliente_id=3))
        with self.engine.begin() as conn, self.assertRaisesRegex(ValueError, 'clientes distintos'):
            self.plan(conn)
        with self.engine.begin() as conn:
            conn.execute(update(self.centros).where(self.centros.c.id_centro == 179).values(cliente_id=2))
            conn.execute(update(self.actas).values(armado_id=27))
        with self.engine.begin() as conn, self.assertRaisesRegex(ValueError, 'centro propio'):
            self.plan(conn)

    def test_respaldo_es_previo_al_cambio_y_no_sobrescribe_archivos(self):
        with tempfile.TemporaryDirectory() as folder, self.engine.begin() as conn:
            plan = self.plan(conn)
            ruta = Path(folder, 'respaldo.json')
            repair.guardar_respaldo(plan, ruta)
            data = json.loads(ruta.read_text(encoding='utf-8'))
            self.assertEqual(data['antes']['armados'][0]['centro_id'], 140)
            self.assertEqual(len(data['antes']['equipos_ip']), 3)
            self.assertEqual(len(data['antes']['relacionados']['armados_observacion_imagenes']), 2)
            with self.assertRaises(FileExistsError):
                repair.guardar_respaldo(plan, ruta)


if __name__ == '__main__':
    unittest.main()
