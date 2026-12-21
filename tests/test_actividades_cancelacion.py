import importlib
import sys
import types
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from flask import Flask
from sqlalchemy import create_engine, text

NS = '_actividad_cancelacion_tests'
ROOT = Path(__file__).resolve().parents[1] / 'app'
for nombre, carpeta in [(NS, ROOT), (NS + '.routes', ROOT / 'routes')]:
    package = types.ModuleType(nombre)
    package.__path__ = [str(carpeta)]
    sys.modules[nombre] = package
models = importlib.import_module(NS + '.models')
db = importlib.import_module(NS + '.database').db
campos = importlib.import_module(NS + '.actividades_cancelacion')
routes = importlib.import_module(NS + '.routes.actividades_routes')


class CancelacionActividadTest(unittest.TestCase):
    def test_registra_el_instante_utc_al_cancelar_no_la_fecha_de_inicio(self):
        item = types.SimpleNamespace(estado='Cancelado', fecha_cancelacion=None)
        campos.registrar_cancelacion(item, 'En progreso', datetime(2026, 12, 22, 2, 50, tzinfo=timezone.utc))
        self.assertEqual(item.fecha_cancelacion, datetime(2026, 12, 22, 2, 50))
        self.assertEqual(campos.fechas_cancelacion(item), {
            'fecha_cancelacion': '2026-12-22T02:50:00+00:00', 'fecha_cancelacion_chile': '2026-12-21'})

    def test_editar_cancelada_no_reinicia_el_dia_y_reactivar_limpia_fecha(self):
        item = types.SimpleNamespace(estado='Cancelado', fecha_cancelacion=datetime(2026, 12, 20, 10))
        campos.registrar_cancelacion(item, 'Cancelado', datetime(2026, 12, 21, 10))
        self.assertEqual(item.fecha_cancelacion, datetime(2026, 12, 20, 10))
        item.estado = 'En progreso'
        campos.registrar_cancelacion(item, 'Cancelado')
        self.assertIsNone(item.fecha_cancelacion)
        item.estado = 'Cancelado'
        campos.registrar_cancelacion(item, 'En progreso', datetime(2026, 12, 21, 10))
        self.assertEqual(item.fecha_cancelacion, datetime(2026, 12, 21, 10))

    def test_no_inventa_fechas_para_cancelaciones_anteriores(self):
        item = types.SimpleNamespace(estado='Cancelado', fecha_cancelacion=None)
        campos.registrar_cancelacion(item, 'Cancelado')
        self.assertEqual(campos.fechas_cancelacion(item), {'fecha_cancelacion': None, 'fecha_cancelacion_chile': None})

    def test_migracion_idempotente_sin_reescribir_registros(self):
        engine = create_engine('sqlite:///:memory:')
        try:
            with engine.begin() as connection:
                connection.execute(text('CREATE TABLE actividades (id INTEGER PRIMARY KEY, estado TEXT)'))
                connection.execute(text("INSERT INTO actividades VALUES (1, 'Cancelado')"))
            self.assertEqual(campos.ensure_actividades_cancelacion_schema(engine), ['fecha_cancelacion'])
            self.assertEqual(campos.ensure_actividades_cancelacion_schema(engine), [])
            with engine.connect() as connection:
                self.assertEqual(tuple(connection.execute(text('SELECT estado, fecha_cancelacion FROM actividades')).one()), ('Cancelado', None))
        finally:
            engine.dispose()


class CancelacionCalendarioRoutesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Flask('calendario-cancelacion-tests')
        cls.app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:', SQLALCHEMY_TRACK_MODIFICATIONS=False)
        db.init_app(cls.app)
        cls.app.register_blueprint(routes.actividades_blueprint, url_prefix='/api/actividades')

    def setUp(self):
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.item = models.Actividad(nombre_actividad='Retiro centro', area='Retiro', estado='En progreso', fecha_inicio=date(2026, 12, 10))
        db.session.add(self.item)
        db.session.commit()
        self.id = self.item.id_actividad
        self.client = self.app.test_client()
        self.email = patch.object(routes, 'usuario_para_aviso', return_value=(None, None))
        self.email.start()
        self.addCleanup(self.email.stop)
        self.socket = patch.object(routes, 'emit_actividad_event')
        self.emitir = self.socket.start()
        self.addCleanup(self.socket.stop)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def test_cancelar_guarda_fecha_y_la_expone_en_home_sin_borrar_el_historial(self):
        response = self.client.put(f'/api/actividades/{self.id}', json={'estado': 'Cancelado'})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertIsNotNone(self.item.fecha_cancelacion)
        self.assertTrue(response.get_json()['fecha_cancelacion_chile'])
        listado = self.client.get('/api/actividades/').get_json()
        self.assertEqual(len(listado), 1)
        self.assertEqual(listado[0]['estado'], 'Cancelado')
        self.assertEqual(listado[0]['fecha_inicio'], '2026-12-10')
        self.assertEqual(listado[0]['fecha_cancelacion'], response.get_json()['fecha_cancelacion'])
        self.emitir.assert_called_once()

    def test_repetir_cancelacion_no_mueve_la_fecha_y_reactivar_la_limpia(self):
        self.item.estado = 'Cancelado'
        self.item.fecha_cancelacion = datetime(2026, 12, 18, 10)
        db.session.commit()
        self.client.put(f'/api/actividades/{self.id}', json={'estado': 'Cancelado', 'prioridad': 'Alta'})
        self.assertEqual(self.item.fecha_cancelacion, datetime(2026, 12, 18, 10))
        response = self.client.put(f'/api/actividades/{self.id}', json={'estado': 'En progreso'})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.item.fecha_cancelacion)

    def test_creacion_cancelada_tiene_fecha_y_no_acepta_un_instante_falso_del_cliente(self):
        response = self.client.post('/api/actividades/', json={'nombre_actividad': 'Retiro', 'estado': 'Cancelado', 'fecha_cancelacion': '2000-01-01'})
        self.assertEqual(response.status_code, 201, response.get_json())
        nueva = db.session.get(models.Actividad, response.get_json()['id_actividad'])
        self.assertIsNotNone(nueva.fecha_cancelacion)
        self.assertNotEqual(nueva.fecha_cancelacion.year, 2000)


if __name__ == '__main__':
    unittest.main()
