import importlib
import json
import unittest
from datetime import date
from unittest.mock import Mock, patch

from flask import Flask
from test_inventario_bodega import db, models, socket, NAMESPACE

socket.emit_armado_event = Mock()
routes = importlib.import_module(NAMESPACE + '.routes.equipos_routes')


class EquiposSeriesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Flask('equipos_series_tests')
        cls.app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:', SQLALCHEMY_TRACK_MODIFICATIONS=False)
        db.init_app(cls.app)
        cls.app.register_blueprint(routes.equipos_bp, url_prefix='/equipos')

    def setUp(self):
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()
        cliente = models.Cliente(id_cliente=1, nombre='Cliente prueba')
        razon = models.RazonSocial(cliente_id=1, razon_social='Razon prueba')
        razon.id_razon_social = 1
        db.session.add_all([cliente, razon])
        db.session.add_all([models.Centro(id_centro=1, nombre='Centro destino', cliente_id=1, razon_social_id=1),
                           models.Centro(id_centro=2, nombre='Isla Colorada', cliente_id=1, razon_social_id=1)])
        db.session.add(models.User(id=1, name='Tecnico prueba', email='tecnico@example.test', rol='tecnico', password_hash='test'))
        self.armado = models.Armado(id_armado=1, centro_id=1, tecnico_id=1)
        self.actual = models.EquiposIP(id_equipo=10, centro_id=1, nombre='UPS', numero_serie='INICIAL', caja='Caja 1')
        self.otro = models.EquiposIP(id_equipo=20, centro_id=2, nombre='PC', numero_serie='31142004875005')
        db.session.add_all([self.armado, self.actual, self.otro])
        db.session.commit()
        socket.emit_armado_event.reset_mock()
        socket.emit_inventario_event.reset_mock()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def validar(self, serie=None, **params):
        return self.client.get('/equipos/validar-serie', query_string={
            'numero_serie': serie if serie is not None else self.otro.numero_serie, 'centro_id': 1, **params})

    def test_consulta_identifica_centro_equipo_y_cliente(self):
        response = self.validar(exclude_equipo_id=10)
        self.assertEqual(response.status_code, 200)
        datos = response.get_json()
        self.assertTrue(datos['duplicado'])
        self.assertEqual(datos['equipo']['centro_nombre'], 'Isla Colorada')
        self.assertEqual(datos['equipo']['cliente_nombre'], 'Cliente prueba')
        self.assertEqual(datos['tipo'], 'serie_duplicada')

    def test_reservar_equipo_desde_armado_notifica_cambio_en_inventario(self):
        item = models.BodegaInventarioEquipo(numero_serie='NUEVA-UPS', codigo='UPC-NUEVO', equipo_nombre='UPS')
        db.session.add(item)
        db.session.commit()
        response = self.client.put('/equipos/10', json={'numero_serie': item.numero_serie, 'armado_id': 1})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(item.estado_asignacion, 'asignado_armado')
        socket.emit_inventario_event.assert_called_once_with('inventario_updated', {
            'tipo': 'equipo_reservado_armado', 'id_bodega_equipo': item.id_bodega_equipo,
        })

    def test_normaliza_espacios_y_mayusculas_en_la_consulta(self):
        self.otro.numero_serie = ' AbC123 '
        db.session.commit()
        self.assertTrue(self.validar('abc123', exclude_equipo_id=10).get_json()['duplicado'])

    def test_no_excluye_otros_equipos_del_mismo_centro(self):
        self.otro.centro_id = 1
        db.session.commit()
        self.assertTrue(self.validar(exclude_equipo_id=10).get_json()['duplicado'])

    def test_excluye_solamente_el_registro_actual(self):
        self.assertFalse(self.validar('INICIAL', exclude_equipo_id=10).get_json()['duplicado'])

    def test_post_rechaza_duplicado_sin_guardar_equipo_movimientos_o_reservas(self):
        response = self.client.post('/equipos/', json={'centro_id': 1, 'nombre': 'Router nuevo',
            'numero_serie': self.otro.numero_serie, 'armado_id': 1})
        self.assertEqual(response.status_code, 409, response.get_json())
        self.assertTrue(response.get_json()['duplicado'])
        self.assertEqual(models.EquiposIP.query.count(), 2)
        self.assertEqual(models.ArmadoCajaMovimiento.query.count(), 0)
        self.assertIsNone(self.armado.fecha_inicio)
        socket.emit_armado_event.assert_not_called()

    def test_put_rechaza_duplicado_sin_modificar_serie_caja_ni_ip(self):
        response = self.client.put('/equipos/10', json={'numero_serie': self.otro.numero_serie,
            'caja': 'Caja 2', 'ip': '10.0.0.9', 'armado_id': 1})
        self.assertEqual(response.status_code, 409, response.get_json())
        self.assertEqual(response.get_json()['equipo']['centro_nombre'], 'Isla Colorada')
        self.assertEqual(self.actual.numero_serie, 'INICIAL')
        self.assertEqual(self.actual.caja, 'Caja 1')
        self.assertIsNone(self.actual.ip)
        self.assertEqual(models.ArmadoCajaMovimiento.query.count(), 0)
        socket.emit_armado_event.assert_not_called()

    def test_put_tras_consulta_libre_revalida_y_detecta_otro_registro_reciente(self):
        self.assertFalse(self.validar('NUEVA').get_json()['duplicado'])
        self.otro.numero_serie = 'NUEVA'
        db.session.commit()
        self.assertEqual(self.client.put('/equipos/10', json={'numero_serie': 'NUEVA'}).status_code, 409)
        self.assertEqual(self.actual.numero_serie, 'INICIAL')

    def test_no_se_puede_omitir_validacion_con_exclude_o_centro_falsos_en_payload(self):
        response = self.client.put('/equipos/10', json={'numero_serie': self.otro.numero_serie, 'exclude_equipo_id': 20, 'centro_id': 2})
        self.assertEqual(response.status_code, 409)

    def test_permiso_de_guardado_para_serie_nueva_y_edicion_sin_cambiar_la_propia(self):
        response = self.client.put('/equipos/10', json={'numero_serie': 'NUEVA', 'armado_id': 1})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.actual.numero_serie, 'NUEVA')
        self.assertEqual(self.client.put('/equipos/10', json={'numero_serie': 'NUEVA', 'ip': '10.0.0.2'}).status_code, 200)

    def test_vacio_y_no_aplica_no_se_interpretan_como_series_repetidas(self):
        self.assertFalse(self.validar('').get_json()['duplicado'])
        response = self.client.post('/equipos/', json={'centro_id': 1, 'nombre': 'Sin serie', 'numero_serie': '', 'estado_registro': 'no_aplica'})
        self.assertEqual(response.status_code, 201, response.get_json())

    def test_permite_reutilizar_equipo_con_devolucion_a_bodega_documentada(self):
        db.session.add(models.ActaEntrega(centro_id=2, fecha_registro=date(2026, 12, 1), armado_equipos_json=json.dumps([
            {'equipo_id': 20, 'numero_serie': self.otro.numero_serie, 'estado_uso': 'devuelto_bodega', 'estado_logistico': 'recepcionado_bodega'}])))
        db.session.commit()
        self.assertFalse(self.validar(exclude_equipo_id=10).get_json()['duplicado'])
        response = self.client.put('/equipos/10', json={'numero_serie': self.otro.numero_serie})
        self.assertEqual(response.status_code, 200, response.get_json())

    def test_no_bloquea_la_serie_propia_ya_reservada_para_ese_armado(self):
        db.session.add(models.BodegaInventarioEquipo(equipo_nombre='UPS', numero_serie='INICIAL', codigo='001',
            estado_asignacion='asignado_armado', ubicacion='Asignado a armado'))
        db.session.commit()
        self.assertFalse(self.validar('INICIAL', exclude_equipo_id=10).get_json()['duplicado'])
        self.assertTrue(self.validar('INICIAL', exclude_equipo_id=999).get_json()['duplicado'])

    def test_bloqueo_postgres_usa_la_misma_clave_para_variantes_de_una_serie(self):
        with patch.object(db.session, 'get_bind', return_value=Mock(dialect=Mock(name='postgresql'))) as bind:
            bind.return_value.dialect.name = 'postgresql'
            with patch.object(db.session, 'execute') as execute, patch.object(routes, '_buscar_conflicto_serie', return_value=None):
                routes._validar_serie_al_guardar(' ABC123 ')
                routes._validar_serie_al_guardar('abc123')
                self.assertEqual(execute.call_args_list[1].args[1]['clave'], execute.call_args_list[3].args[1]['clave'])


if __name__ == '__main__':
    unittest.main()
