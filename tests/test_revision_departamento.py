import json
import unittest
from datetime import datetime, timedelta, timezone

import jwt
from flask import Flask
from test_revision_disponibles import db, models, routes


class RevisionDepartamentoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Flask('revision_departamento_tests')
        cls.app.config.update(TESTING=True, SECRET_KEY='departamento-isolated-test-key',
            SQLALCHEMY_DATABASE_URI='sqlite:///:memory:', SQLALCHEMY_TRACK_MODIFICATIONS=False)
        db.init_app(cls.app)
        cls.app.register_blueprint(routes.revision_equipos_blueprint, url_prefix='/revision')

    def setUp(self):
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()
        self.usuarios = {}
        for rol in ['departamento energia', 'admin', 'bodega']:
            usuario = models.User(name=rol, email=rol.replace(' ', '-') + '@example.test', password_hash='test', rol=rol)
            db.session.add(usuario)
            self.usuarios[rol] = usuario
        self.ordenes = {}
        for area in ['energia', 'pc', 'camaras']:
            orden = models.RevisionEquipoOrden(area=area, estado='pendiente')
            equipo = models.BodegaInventarioEquipo(numero_serie='SERIE-' + area, codigo='001', equipo_nombre=area)
            db.session.add_all([orden, equipo])
            db.session.flush()
            db.session.add(models.RevisionEquipoDetalle(revision_orden_id=orden.id_revision_orden,
                bodega_equipo_id=equipo.id_bodega_equipo, equipo_nombre=area, numero_serie=equipo.numero_serie, resultado='operativo'))
            self.ordenes[area] = orden
        db.session.commit()
        self.autenticar('departamento energia')

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def autenticar(self, rol_usuario, **claims):
        payload = {'user_id': self.usuarios[rol_usuario].id, 'rol': rol_usuario, 'exp': datetime.now(timezone.utc) + timedelta(hours=1)}
        payload.update(claims)
        token = jwt.encode(payload, self.app.config['SECRET_KEY'], algorithm='HS256')
        self.client.environ_base['HTTP_AUTHORIZATION'] = f'Bearer {token}'

    def path(self, area='energia'):
        return f'/revision/ordenes/{self.ordenes[area].id_revision_orden}'

    def test_lista_solo_energia_sin_datos_de_pc_ni_camaras(self):
        response = self.client.get('/revision/ordenes')
        self.assertEqual(response.status_code, 200)
        self.assertEqual([o['area'] for o in response.get_json()], ['energia'])
        texto = json.dumps(response.get_json())
        self.assertNotIn('SERIE-pc', texto)
        self.assertNotIn('SERIE-camaras', texto)

    def test_no_puede_escapar_con_parametros_de_otro_departamento(self):
        for area in ['pc', 'camaras']:
            self.assertEqual(self.client.get('/revision/ordenes', query_string={'area': area}).status_code, 403)
        for parametros in [{'area': 'energia'}, {'estado': 'pendiente'}, {'area': ''}]:
            response = self.client.get('/revision/ordenes', query_string=parametros)
            self.assertEqual([o['area'] for o in response.get_json()], ['energia'])

    def test_no_puede_ver_editar_eliminar_ni_entregar_ordenes_ajenas(self):
        for area in ['pc', 'camaras']:
            for method, suffix, payload in [('GET', '', None), ('PUT', '', {'observacion': 'No autorizado', 'area': 'energia'}),
                ('DELETE', '', None), ('POST', '/entregar_disponibles', {'detalle_ids': [self.ordenes[area].detalles[0].id_revision_detalle]}),
                ('POST', '/devolver_operativos_bodega', {})]:
                response = self.client.open(self.path(area) + suffix, method=method, json=payload)
                self.assertEqual(response.status_code, 404, (method, area, response.get_json()))
        self.assertEqual(models.RevisionEquipoOrden.query.count(), 3)
        self.assertEqual(models.RevisionEquipoEvento.query.count(), 0)
        self.assertIsNone(self.ordenes['pc'].observacion)
        self.assertFalse(self.ordenes['pc'].detalles[0].disponible_bodega)

    def test_no_puede_crear_ordenes_en_otro_departamento(self):
        for area in ['pc', 'camaras']:
            response = self.client.post('/revision/ordenes', json={'area': area})
            self.assertEqual(response.status_code, 403)
        self.assertEqual(models.RevisionEquipoOrden.query.count(), 3)

    def test_no_puede_cambiar_su_orden_a_otro_departamento(self):
        for area in ['pc', 'camaras']:
            response = self.client.put(self.path(), json={'area': area, 'observacion': 'No guardar'})
            self.assertEqual(response.status_code, 403)
        self.assertEqual(self.ordenes['energia'].area, 'energia')
        self.assertIsNone(self.ordenes['energia'].observacion)

    def test_puede_consultar_y_editar_la_revision_de_energia(self):
        self.assertEqual(self.client.get(self.path()).status_code, 200)
        response = self.client.put(self.path(), json={'estado': 'en_revision', 'observacion': 'Diagnostico en energia'})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.ordenes['energia'].observacion, 'Diagnostico en energia')

    def test_puede_entregar_equipo_propio_con_auditoria_del_usuario(self):
        orden = self.ordenes['energia']
        orden.estado = 'cerrado'
        db.session.commit()
        response = self.client.post(self.path() + '/entregar_disponibles', json={'detalle_ids': [orden.detalles[0].id_revision_detalle]})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertTrue(orden.detalles[0].disponible_bodega)
        self.assertEqual(models.RevisionEquipoEvento.query.one().user_id, self.usuarios['departamento energia'].id)

    def test_puede_crear_una_revision_de_energia(self):
        nuevo = models.BodegaInventarioEquipo(numero_serie='NUEVA-UPS', codigo='002', equipo_nombre='UPS')
        db.session.add(nuevo)
        db.session.commit()
        response = self.client.post('/revision/ordenes', json={'area': 'energia', 'detalles': [
            {'bodega_equipo_id': nuevo.id_bodega_equipo, 'equipo_nombre': 'UPS', 'numero_serie': nuevo.numero_serie}]})
        self.assertEqual(response.status_code, 201, response.get_json())

    def test_admin_y_bodega_mantienen_su_vista_global(self):
        for rol in ['admin', 'bodega']:
            self.autenticar(rol)
            response = self.client.get('/revision/ordenes')
            self.assertEqual({o['area'] for o in response.get_json()}, {'energia', 'pc', 'camaras'})
            self.assertEqual(self.client.get(self.path('pc')).status_code, 200)
            self.assertEqual(self.client.put(self.path('pc'), json={'observacion': 'Gestion autorizada'}).status_code, 200)

    def test_no_confia_en_el_rol_admin_del_token_si_usuario_es_energia(self):
        self.autenticar('departamento energia', rol='admin')
        self.assertEqual([o['area'] for o in self.client.get('/revision/ordenes').get_json()], ['energia'])
        self.assertEqual(self.client.get(self.path('pc')).status_code, 404)

    def test_consulta_el_rol_actual_aunque_el_token_se_emitiese_antes_del_cambio(self):
        self.autenticar('admin')
        self.usuarios['admin'].rol = 'departamento energia'
        db.session.commit()
        self.assertEqual([o['area'] for o in self.client.get('/revision/ordenes').get_json()], ['energia'])

    def test_normaliza_mayusculas_tildes_y_espacios_del_rol(self):
        self.usuarios['departamento energia'].rol = '  Departamento ENERG\u00cdA  '
        db.session.commit()
        self.assertEqual([o['area'] for o in self.client.get('/revision/ordenes').get_json()], ['energia'])

    def test_sin_sesion_no_puede_evitar_la_restriccion_omitiendo_el_token(self):
        self.client.environ_base.pop('HTTP_AUTHORIZATION')
        for method, path in [('GET', '/revision/ordenes'), ('GET', self.path('pc')), ('PUT', self.path()),
                             ('POST', '/revision/ordenes'), ('DELETE', self.path()),
                             ('POST', self.path() + '/entregar_disponibles'), ('POST', self.path() + '/devolver_operativos_bodega')]:
            self.assertEqual(self.client.open(path, method=method, json={}).status_code, 401)

    def test_token_expirado_invalido_o_usuario_inexistente_no_tienen_acceso(self):
        self.autenticar('departamento energia', exp=datetime.now(timezone.utc) - timedelta(seconds=1))
        self.assertEqual(self.client.get('/revision/ordenes').status_code, 401)
        self.client.environ_base['HTTP_AUTHORIZATION'] = 'Bearer no-es-un-token'
        self.assertEqual(self.client.get('/revision/ordenes').status_code, 401)
        self.autenticar('departamento energia', user_id=9999)
        self.assertEqual(self.client.get('/revision/ordenes').status_code, 401)

    def test_preflight_no_requiere_sesion(self):
        self.client.environ_base.pop('HTTP_AUTHORIZATION')
        self.assertEqual(self.client.options('/revision/ordenes').status_code, 200)

    def test_revision_posterior_ajena_invalida_disponibilidad_sin_exponer_la_otra_orden(self):
        detalle = self.ordenes['energia'].detalles[0]
        self.ordenes['pc'].detalles[0].numero_serie = detalle.numero_serie
        db.session.commit()
        for payload in [self.client.get('/revision/ordenes').get_json()[0], self.client.get(self.path()).get_json()]:
            self.assertTrue(payload['detalles'][0]['tiene_revision_posterior'])
            self.assertEqual(payload['area'], 'energia')
            self.assertNotIn('SERIE-camaras', json.dumps(payload))


if __name__ == '__main__':
    unittest.main()
