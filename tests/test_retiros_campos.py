import importlib
import sys
import types
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

from flask import Flask
from sqlalchemy import create_engine, inspect, text

NS = '_retiros_campos_tests'
package = types.ModuleType(NS)
package.__path__ = [str(Path(__file__).resolve().parents[1] / 'app')]
sys.modules[NS] = package
campos = importlib.import_module(NS + '.retiros_campos')
schema = importlib.import_module(NS + '.permisos_schema')
database = types.ModuleType(NS + '.database')
database.db = Mock()
sys.modules[database.__name__] = database
models = types.ModuleType(NS + '.models')
for nombre in ['Centro', 'EquiposIP', 'RetiroTerreno', 'RetiroTerrenoEquipo', 'User']:
    setattr(models, nombre, Mock())
sys.modules[models.__name__] = models
socket = types.ModuleType(NS + '.socketio_ext')
socket.emit_inventario_event = Mock()
sys.modules[socket.__name__] = socket
routes = importlib.import_module(NS + '.routes.retiros_terreno_routes')


class RetiroCamposTest(unittest.TestCase):
    def test_fecha_opcional_y_clientes_anteriores(self):
        self.assertIsNone(campos.fecha_salida_retiro({}, date(2026, 12, 18)))
        self.assertIsNone(campos.fecha_salida_retiro({'fecha_salida': ''}, date(2026, 12, 18)))
        self.assertEqual(campos.fecha_salida_retiro({}, date(2026, 12, 18), date(2026, 12, 21)), date(2026, 12, 21))
        self.assertIsNone(campos.fecha_salida_retiro({'fecha_salida': None}, date(2026, 12, 18), date(2026, 12, 21)))

    def test_fecha_valida_y_limites(self):
        self.assertEqual(campos.fecha_salida_retiro({'fecha_salida': '2026-12-18'}, date(2026, 12, 18)), date(2026, 12, 18))
        for valor in ['no-fecha', '2026-02-30', '2026-12-17']:
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                campos.fecha_salida_retiro({'fecha_salida': valor}, date(2026, 12, 18))

    def test_serializa_fecha_opcional_para_las_listas_del_mobile(self):
        class Registro:
            def __getattr__(self, nombre):
                return None
        item = Registro()
        item.fecha_retiro = date(2026, 12, 18)
        item.fecha_salida = date(2026, 12, 21)
        self.assertEqual(routes._serialize_retiro(item)['fecha_salida'], '2026-12-21')
        item.fecha_salida = None
        self.assertIsNone(routes._serialize_retiro(item)['fecha_salida'])

    def test_migracion_idempotente_conserva_registros(self):
        engine = create_engine('sqlite:///:memory:')
        try:
            with engine.begin() as connection:
                connection.execute(text('CREATE TABLE retiros_terreno (id INTEGER PRIMARY KEY, observacion TEXT)'))
                connection.execute(text("INSERT INTO retiros_terreno VALUES (1, 'Retiro anterior')"))
            self.assertEqual(schema.ensure_retiros_campos_schema(engine), ['fecha_salida'])
            self.assertEqual(schema.ensure_retiros_campos_schema(engine), [])
            with engine.connect() as connection:
                self.assertEqual(tuple(connection.execute(text('SELECT observacion, fecha_salida FROM retiros_terreno')).one()), ('Retiro anterior', None))
                self.assertTrue(next(c for c in inspect(connection).get_columns('retiros_terreno') if c['name'] == 'fecha_salida')['nullable'])
        finally:
            engine.dispose()


class RetiroFechaRoutesTest(unittest.TestCase):
    def setUp(self):
        database.db.reset_mock()
        app = Flask(__name__)
        app.register_blueprint(routes.retiros_terreno_blueprint, url_prefix='/retiros')
        self.client = app.test_client()
        self.item = types.SimpleNamespace(centro_id=21, fecha_retiro=date(2026, 12, 18), fecha_salida=None, estado_edicion='edicion_autorizada', equipos=[])
        models.RetiroTerreno.return_value = self.item
        models.RetiroTerreno.query.get.return_value = self.item
        models.Centro.query.get.return_value = object()
        self.serializar = patch.object(routes, '_serialize_retiro', side_effect=lambda item: {'fecha_salida': item.fecha_salida.isoformat() if item.fecha_salida else None})
        self.serializar.start()
        self.addCleanup(self.serializar.stop)

    def test_crear_guarda_y_devuelve_fecha_salida(self):
        response = self.client.post('/retiros/', json={'centro_id': 21, 'fecha_retiro': '2026-12-18', 'fecha_salida': '2026-12-21'})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(models.RetiroTerreno.call_args.kwargs['fecha_salida'], date(2026, 12, 21))
        database.db.session.commit.assert_called_once()

    def test_crear_sin_salida_permite_apk_anterior(self):
        response = self.client.post('/retiros/', json={'centro_id': 21, 'fecha_retiro': '2026-12-18'})
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(models.RetiroTerreno.call_args.kwargs['fecha_salida'])

    def test_actualizar_conserva_omite_y_permite_limpiar_fecha(self):
        response = self.client.put('/retiros/1', json={'fecha_salida': '2026-12-21'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['retiro']['fecha_salida'], '2026-12-21')
        self.item.estado_edicion = 'edicion_autorizada'
        response = self.client.put('/retiros/1', json={'observacion': 'Actualizada'})
        self.assertEqual(response.get_json()['retiro']['fecha_salida'], '2026-12-21')
        self.item.estado_edicion = 'edicion_autorizada'
        response = self.client.put('/retiros/1', json={'fecha_salida': None})
        self.assertIsNone(response.get_json()['retiro']['fecha_salida'])

    def test_fecha_invalida_responde_400_sin_guardar(self):
        for metodo, url, data in [('POST', '/retiros/', {'centro_id': 21, 'fecha_retiro': '2026-12-18'}), ('PUT', '/retiros/1', {})]:
            for valor in ['incorrecta', '2026-12-17']:
                with self.subTest(metodo=metodo, valor=valor):
                    response = self.client.open(url, method=metodo, json={**data, 'fecha_salida': valor})
                    self.assertEqual(response.status_code, 400)
        database.db.session.commit.assert_not_called()

    def test_no_habilita_edicion_de_un_retiro_finalizado(self):
        self.item.estado_edicion = 'finalizado'
        response = self.client.put('/retiros/1', json={'fecha_salida': '2026-12-21'})
        self.assertEqual(response.status_code, 400)
        database.db.session.commit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
