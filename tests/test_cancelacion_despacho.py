import importlib
import json
import sys
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import jwt
from flask import Flask
from sqlalchemy.exc import SQLAlchemyError


# Solo SQLite en memoria; no inicia create_app ni accede a SMTP o datos reales.
NS = '_cancelacion_despacho_tests'
ROOT = Path(__file__).resolve().parents[1] / 'app'
for name, folder in [(NS, ROOT), (NS + '.routes', ROOT / 'routes')]:
    package = types.ModuleType(name)
    package.__path__ = [str(folder)]
    sys.modules[name] = package
socket = types.ModuleType(NS + '.socketio_ext')
socket.emit_armado_event = Mock()
socket.emit_actividad_event = Mock()
sys.modules[socket.__name__] = socket
models = importlib.import_module(NS + '.models')
db = importlib.import_module(NS + '.database').db
routes = importlib.import_module(NS + '.routes.armados_routes')
service = importlib.import_module(NS + '.armado_seguimiento')


class CancelacionDespachoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Flask('cancelacion_despacho_tests')
        cls.app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:', SQLALCHEMY_TRACK_MODIFICATIONS=False)
        db.init_app(cls.app)
        cls.app.register_blueprint(routes.armados_blueprint, url_prefix='/armados')

    def setUp(self):
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.user = models.User(name='Encargado bodega', rol='bodega', email='bodega@example.test', password_hash='test')
        cliente = models.Cliente(nombre='Cliente')
        db.session.add_all([self.user, cliente])
        db.session.flush()
        razon = models.RazonSocial(cliente_id=cliente.id_cliente, razon_social='Razon')
        db.session.add(razon)
        db.session.flush()
        db.session.add(models.Centro(id_centro=179, nombre='Chidhuapi', cliente_id=cliente.id_cliente, razon_social_id=razon.id_razon_social))
        self.armado = models.Armado(id_armado=27, centro_id=179, tecnico_id=self.user.id, estado='finalizado',
                                   fecha_cierre=date(2026, 12, 1), cajas_estado_json=json.dumps({'Caja 1': 'cerrada', 'Caja 2': 'cerrada'}))
        self.equipo = models.EquiposIP(centro_id=179, nombre='PC', numero_serie='SERIE-PC', caja='Caja 1')
        self.material = models.ArmadoMaterial(armado_id=27, nombre='Cable', cantidad=30, caja='Caja 2')
        self.guia = models.ArmadoGuiaSalida(id_guia_salida=10, armado_id=27, numero_guia='GS-27-01',
            fecha_salida=date(2026, 12, 2), cajas_json=json.dumps(['Caja 1', 'Caja 2']),
            observacion='Conservar observacion', estado='en_transito_centro')
        db.session.add_all([self.armado, self.equipo, self.material, self.guia])
        db.session.commit()
        socket.emit_armado_event.reset_mock()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def headers(self, expired=False):
        token = jwt.encode({'user_id': self.user.id, 'exp': datetime.now(timezone.utc) + timedelta(hours=-1 if expired else 1)},
                           routes.SECRET_KEY, algorithm='HS256')
        return {'Authorization': 'Bearer ' + token}

    def cancelar(self, motivo='Cambio de centro', **kwargs):
        return self.client.post('/armados/guias-salida/10/cancelar', json={'motivo': motivo}, headers=self.headers(), **kwargs)

    def test_preserva_armado_contenido_guia_y_auditoria(self):
        respuesta = self.cancelar('  Cambio de centro  ')
        self.assertEqual(respuesta.status_code, 200)
        data = respuesta.get_json()
        self.assertEqual(data['estado'], 'cancelado')
        self.assertEqual(data['motivo_cancelacion'], 'Cambio de centro')
        self.assertEqual(data['cancelado_por_id'], self.user.id)
        self.assertEqual(data['cancelado_por_nombre'], 'Encargado bodega')
        self.assertTrue(data['fecha_cancelacion'].endswith('Z'))
        self.assertEqual(data['observacion'], 'Conservar observacion')
        self.assertEqual(data['cajas'], ['Caja 1', 'Caja 2'])
        self.assertEqual(data['fecha_salida'], '2026-12-02')
        self.assertIsNone(data['fecha_recepcion_centro'])
        db.session.expire_all()
        self.assertEqual((self.armado.centro_id, self.armado.estado), (179, 'finalizado'))
        self.assertEqual(json.loads(self.armado.cajas_estado_json), {'Caja 1': 'cerrada', 'Caja 2': 'cerrada'})
        self.assertEqual((self.equipo.centro_id, self.equipo.numero_serie, self.equipo.caja), (179, 'SERIE-PC', 'Caja 1'))
        self.assertEqual((self.material.armado_id, self.material.cantidad, self.material.caja), (27, 30, 'Caja 2'))
        self.assertEqual(models.ArmadoGuiaSalida.query.count(), 1)
        self.assertEqual(self.client.get('/armados/guias-salida').get_json()[0]['motivo_cancelacion'], 'Cambio de centro')
        resumen = service.resumen_despacho([self.guia], ['Caja 1', 'Caja 2'], hoy=date(2026, 12, 3))
        self.assertEqual(resumen['bultos_enviados'], 0)
        listado = self.client.get('/armados/', headers=self.headers()).get_json()
        despacho_home = listado[0]['seguimiento']['despacho']
        self.assertTrue(despacho_home['suspendido'])
        self.assertEqual(despacho_home['cancelacion']['motivo_cancelacion'], 'Cambio de centro')
        self.assertEqual(despacho_home['cancelacion']['fecha_cancelacion_chile'], service.hoy_chile().isoformat())
        socket.emit_armado_event.assert_called_once()

    def test_auth_roles_y_motivo_obligatorio(self):
        self.assertEqual(self.client.post('/armados/guias-salida/10/cancelar', json={'motivo': 'X'}).status_code, 401)
        self.assertEqual(self.client.post('/armados/guias-salida/10/cancelar', json={'motivo': 'X'}, headers=self.headers(True)).status_code, 401)
        for rol in ['tecnico', 'inventario', 'consulta']:
            self.user.rol = rol
            db.session.commit()
            self.assertEqual(self.cancelar().status_code, 403)
        self.user.rol = 'admin'
        db.session.commit()
        for motivo in ['', '   ', None, [], 42, 'a' * 2001]:
            self.assertEqual(self.cancelar(motivo).status_code, 400)
        self.assertEqual(self.client.post('/armados/guias-salida/10/cancelar', json=[], headers=self.headers()).status_code, 400)
        self.assertEqual(self.guia.estado, 'en_transito_centro')
        self.assertEqual(self.cancelar().status_code, 200)

    def test_reintento_no_cambia_motivo_fecha_ni_autor(self):
        original = self.cancelar().get_json()
        self.user.name = 'Otro nombre'
        db.session.commit()
        self.assertEqual(self.cancelar('Otro motivo').get_json(), original)
        socket.emit_armado_event.assert_called_once()

    def test_rechaza_recepcion_y_estado_incompatible(self):
        for estado in ['recepcionado_en_centro', 'desconocido']:
            self.guia.estado = estado
            db.session.commit()
            self.assertEqual(self.cancelar().status_code, 409)
        self.guia.estado = 'en_transito_centro'
        self.guia.fecha_recepcion_centro = datetime.utcnow()
        db.session.commit()
        self.assertEqual(self.cancelar().status_code, 409)

    def test_cancelado_no_puede_editarse_borrarse_ni_recepcionarse(self):
        self.assertEqual(self.cancelar().status_code, 200)
        for url in ['/armados/guias-salida/10', '/armados/27/guia-salida']:
            self.assertEqual(self.client.put(url, json={'estado': 'en_transito_centro'}).status_code, 409)
            self.assertEqual(self.client.delete(url).status_code, 409)
            self.assertEqual(self.client.post(url + '/recepcion-centro', json={}).status_code, 409)
        self.assertEqual(self.guia.estado, 'cancelado')
        self.assertEqual(models.ArmadoGuiaSalida.query.count(), 1)

    def test_no_permite_cancelar_por_rutas_de_guardado_sin_auditoria(self):
        for url, method in [('/armados/guias-salida/10', self.client.put), ('/armados/27/guia-salida', self.client.put),
                            ('/armados/guias-salida', self.client.post)]:
            self.assertEqual(method(url, json={'estado': 'cancelado', 'armado_id': 27, 'cajas': ['Caja 1']}).status_code, 400)
        self.assertEqual(self.guia.estado, 'en_transito_centro')

    def test_nuevo_despacho_reutiliza_bultos_cancelados_sin_borrar_historia(self):
        payload = {'armado_id': 27, 'cajas': ['Caja 1'], 'fecha_salida': '2026-12-03'}
        self.assertEqual(self.client.post('/armados/guias-salida', json=payload).status_code, 409)
        self.cancelar()
        respuesta = self.client.post('/armados/guias-salida', json=payload)
        self.assertEqual(respuesta.status_code, 201)
        nueva = respuesta.get_json()
        self.assertNotEqual(nueva['id_guia_salida'], 10)
        self.assertNotEqual(nueva['numero_guia'], 'GS-27-01')
        self.assertEqual(self.client.put('/armados/guias-salida/' + str(nueva['id_guia_salida']), json={'cajas': ['Caja 1', 'Caja 2']}).status_code, 200)
        self.assertEqual(models.ArmadoGuiaSalida.query.count(), 2)
        self.assertEqual(self.guia.estado, 'cancelado')

    def test_cancelacion_parcial_no_modifica_otras_guias(self):
        self.guia.cajas_json = json.dumps(['Caja 1'])
        otra = models.ArmadoGuiaSalida(armado_id=27, numero_guia='GS-27-02', fecha_salida=date(2026, 12, 2),
                                      cajas_json=json.dumps(['Caja 2']), estado='en_transito_centro')
        db.session.add(otra)
        db.session.commit()
        self.cancelar()
        self.assertEqual(otra.estado, 'en_transito_centro')
        self.assertEqual(self.client.post('/armados/guias-salida', json={'armado_id': 27, 'cajas': ['Caja 2']}).status_code, 409)

    def test_fallo_db_hace_rollback_y_permite_reintentar(self):
        with patch.object(db.session, 'commit', side_effect=SQLAlchemyError('fallo simulado')):
            self.assertEqual(self.cancelar().status_code, 500)
        db.session.expire_all()
        self.assertEqual(self.guia.estado, 'en_transito_centro')
        self.assertIsNone(self.guia.motivo_cancelacion)
        self.assertEqual(self.cancelar().status_code, 200)

    def test_guia_inexistente(self):
        self.assertEqual(self.client.post('/armados/guias-salida/999/cancelar', json={'motivo': 'X'}, headers=self.headers()).status_code, 404)


if __name__ == '__main__':
    unittest.main()
