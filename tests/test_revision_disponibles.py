import importlib
import sys
import types
import unittest
import jwt
from datetime import timedelta, timezone
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

from flask import Flask

NAMESPACE = '_revision_disponibles_tests_app'
APP_PATH = Path(__file__).resolve().parents[1] / 'app'
for name, folder in [(NAMESPACE, APP_PATH), (NAMESPACE + '.routes', APP_PATH / 'routes')]:
    package = types.ModuleType(name)
    package.__path__ = [str(folder)]
    sys.modules[name] = package
models = importlib.import_module(NAMESPACE + '.models')
db = importlib.import_module(NAMESPACE + '.database').db
routes = importlib.import_module(NAMESPACE + '.routes.revision_equipos_routes')


class RevisionDisponiblesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Flask('revision_disponibles_tests')
        cls.app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:', SQLALCHEMY_TRACK_MODIFICATIONS=False)
        cls.app.config['SECRET_KEY'] = 'revision-regression-test-key'
        db.init_app(cls.app)
        cls.app.register_blueprint(routes.revision_equipos_blueprint, url_prefix='/revision')

    def setUp(self):
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()
        usuario = models.User(name='Admin prueba', email='admin@example.test', password_hash='test', rol='admin')
        db.session.add(usuario)
        db.session.flush()
        token = jwt.encode({'user_id': usuario.id, 'exp': datetime.now(timezone.utc) + timedelta(hours=1)}, self.app.config['SECRET_KEY'], algorithm='HS256')
        self.client.environ_base['HTTP_AUTHORIZATION'] = f'Bearer {token}'
        self.orden = models.RevisionEquipoOrden(area='pc', estado='cerrado')
        db.session.add(self.orden)
        db.session.flush()
        self.detalles = []
        for id_, resultado in [(1, 'operativo'), (2, 'operativo'), (3, 'no_operativo')]:
            equipo = models.BodegaInventarioEquipo(numero_serie=f'S{id_}', codigo='001', equipo_nombre='PC', ubicacion='Departamento PC')
            db.session.add(equipo)
            db.session.flush()
            detalle = models.RevisionEquipoDetalle(revision_orden_id=self.orden.id_revision_orden, bodega_equipo_id=equipo.id_bodega_equipo,
                numero_serie=equipo.numero_serie, equipo_nombre='PC', resultado=resultado)
            db.session.add(detalle)
            self.detalles.append(detalle)
        db.session.commit()
        self.path = f'/revision/ordenes/{self.orden.id_revision_orden}/entregar_disponibles'

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def entregar(self, ids=None):
        return self.client.post(self.path, json={'detalle_ids': ids if ids is not None else [self.detalles[0].id_revision_detalle]})

    def test_entrega_individual_no_devuelve_otros_equipos_y_registra_evento(self):
        response = self.entregar()
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertTrue(self.detalles[0].disponible_bodega)
        self.assertEqual(self.detalles[0].bodega_equipo.ubicacion, 'Bodega central')
        self.assertFalse(self.detalles[1].disponible_bodega)
        self.assertFalse(self.detalles[2].disponible_bodega)
        self.assertEqual(self.orden.estado, 'cerrado')
        self.assertEqual(models.RevisionEquipoEvento.query.count(), 1)

    def test_repetir_entrega_no_duplica_eventos(self):
        self.assertEqual(self.entregar().status_code, 200)
        self.assertEqual(self.entregar().status_code, 409)
        self.assertEqual(models.RevisionEquipoEvento.query.count(), 1)

    def test_rechaza_seleccion_ausente_vacia_ajena_o_invalida(self):
        for payload in [{}, {'detalle_ids': []}, {'detalle_ids': [999]}, {'detalle_ids': [True]}, {'detalle_ids': ['1']}, {'detalle_ids': [0]}, {'detalle_ids': '1'}]:
            self.assertEqual(self.client.post(self.path, json=payload).status_code, 400, payload)
        self.assertEqual(models.RevisionEquipoEvento.query.count(), 0)

    def test_no_operativo_no_se_entrega_y_lote_invalido_es_atomico(self):
        response = self.entregar([d.id_revision_detalle for d in self.detalles])
        self.assertEqual(response.status_code, 409)
        self.assertTrue(all(not d.disponible_bodega for d in self.detalles))

    def test_revision_debe_estar_finalizada(self):
        for estado in ['pendiente', 'en_revision', 'diagnosticado', 'anulado']:
            self.orden.estado = estado
            db.session.commit()
            self.assertEqual(self.entregar().status_code, 409)

    def test_asignado_a_tecnico_o_armado_no_se_entrega(self):
        for estado in ['asignado_tecnico', 'asignado_armado']:
            self.detalles[0].bodega_equipo.estado_asignacion = estado
            db.session.commit()
            self.assertEqual(self.entregar().status_code, 409)

    def test_revision_posterior_impide_entregar_disponibilidad_antigua(self):
        nueva = models.RevisionEquipoOrden(area='energia', estado='en_revision')
        db.session.add(nueva)
        db.session.flush()
        db.session.add(models.RevisionEquipoDetalle(revision_orden_id=nueva.id_revision_orden,
            bodega_equipo_id=self.detalles[0].bodega_equipo_id, equipo_nombre='PC', resultado=''))
        db.session.commit()
        self.assertEqual(self.entregar().status_code, 409)

    def test_devolucion_anterior_conserva_operativos_y_bajas(self):
        response = self.client.post(f'/revision/ordenes/{self.orden.id_revision_orden}/devolver_operativos_bodega', json={})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertTrue(all(d.disponible_bodega for d in self.detalles))
        self.assertEqual(self.detalles[2].bodega_equipo.ubicacion, 'Bodega de baja')
        self.assertEqual(models.RevisionEquipoEvento.query.count(), 3)

    def test_listado_informa_asignacion_y_mantiene_mismo_registro(self):
        antes = self.detalles[0].bodega_equipo_id
        self.assertEqual(self.entregar().status_code, 200)
        registros = self.client.get('/revision/ordenes').get_json()
        self.assertEqual(registros[0]['detalles'][0]['estado_asignacion'], 'en_bodega')
        self.assertEqual(self.detalles[0].bodega_equipo_id, antes)
        self.assertEqual(models.BodegaInventarioEquipo.query.count(), 3)

    def test_ingreso_directo_muestra_fecha_de_inventario_en_listado_y_detalle(self):
        self.detalles[0].bodega_equipo.fecha_ingreso = date(2026, 12, 1)
        self.detalles[0].bodega_equipo.created_at = datetime(2026, 12, 9, 16, 7, 43)
        db.session.commit()
        for registro in [self.client.get('/revision/ordenes').get_json()[0],
                         self.client.get(f'/revision/ordenes/{self.orden.id_revision_orden}').get_json()]:
            equipo = next(d for d in registro['detalles'] if d['id_revision_detalle'] == self.detalles[0].id_revision_detalle)
            self.assertEqual(equipo['fecha_ingreso_bodega'], '2026-12-01')
            self.assertEqual(equipo['fecha_ingreso_bodega_origen'], 'ingreso_inventario')

    def test_ingreso_sin_fecha_informada_usa_registro_de_inventario_no_asignacion(self):
        self.detalles[0].bodega_equipo.fecha_ingreso = None
        self.detalles[0].bodega_equipo.created_at = datetime(2026, 12, 9, 16, 7, 43)
        db.session.commit()
        registro = self.client.get(f'/revision/ordenes/{self.orden.id_revision_orden}').get_json()
        equipo = registro['detalles'][0]
        self.assertEqual(equipo['fecha_ingreso_bodega'], '2026-12-09T16:07:43Z')
        self.assertEqual(equipo['fecha_ingreso_bodega_origen'], 'registro_inventario')

    def test_recepcion_del_retiro_tiene_prioridad_sobre_ingreso_original(self):
        bodega = SimpleNamespace(fecha_ingreso=date(2025, 1, 1), created_at=datetime(2025, 1, 1))
        retiro = SimpleNamespace(fecha_recepcion_bodega=datetime(2026, 12, 8, 15, 30))
        for detalle in [
            SimpleNamespace(retiro_equipo=SimpleNamespace(retiro=retiro), orden=None, bodega_equipo=bodega),
            SimpleNamespace(retiro_equipo=None, orden=SimpleNamespace(retiro=retiro), bodega_equipo=bodega),
        ]:
            self.assertEqual(routes._fecha_ingreso_bodega(detalle), ('2026-12-08T15:30:00Z', 'recepcion_retiro'))

    def test_sin_fecha_no_inventa_ingreso_desde_la_revision(self):
        detalle = SimpleNamespace(retiro_equipo=None, orden=SimpleNamespace(retiro=None), bodega_equipo=None)
        self.assertEqual(routes._fecha_ingreso_bodega(detalle), (None, None))
