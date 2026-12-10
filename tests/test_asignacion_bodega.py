import unittest
from unittest.mock import patch

from flask import Flask
from test_inventario_bodega import db, models, routes, socket


class AsignacionBodegaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Flask('asignacion_bodega_tests')
        cls.app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:', SQLALCHEMY_TRACK_MODIFICATIONS=False)
        db.init_app(cls.app)
        cls.app.register_blueprint(routes.inventarios_blueprint, url_prefix='/inventarios')

    def setUp(self):
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()
        self.equipo = models.BodegaInventarioEquipo(numero_serie='421010013', codigo='42101', equipo_nombre='UPS online')
        self.tecnico = models.User(name='Tecnico prueba', email='tecnico@example.test', password_hash='test', rol='tecnico')
        db.session.add_all([self.equipo, self.tecnico])
        db.session.commit()
        socket.emit_inventario_event.reset_mock()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def revision(self, estado='en_revision', resultado=None, entregado=False, vincular=True):
        orden = models.RevisionEquipoOrden(area='energia', estado=estado)
        db.session.add(orden)
        db.session.flush()
        detalle = models.RevisionEquipoDetalle(revision_orden_id=orden.id_revision_orden,
            bodega_equipo_id=self.equipo.id_bodega_equipo if vincular else None,
            equipo_nombre='UPS online', numero_serie=' 421010013 ', resultado=resultado, disponible_bodega=entregado)
        db.session.add(detalle)
        db.session.commit()
        return orden, detalle

    def listado(self):
        response = self.client.get('/inventarios/bodega_equipos?para_asignacion=1')
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def asignar(self):
        with patch.object(routes, '_usuario_actual_desde_token', return_value=None):
            return self.client.post(f'/inventarios/bodega_equipos/{self.equipo.id_bodega_equipo}/asignar_tecnico',
                json={'tecnico_id': self.tecnico.id, 'observacion': 'Visita de mantencion'})

    def assert_bloqueado(self, estado):
        response = self.asignar()
        self.assertEqual(response.status_code, 409, response.get_json())
        self.assertEqual(response.get_json()['disponibilidad_asignacion']['estado'], estado)
        self.assertEqual(self.equipo.estado_asignacion, 'en_bodega')
        self.assertIsNone(self.equipo.tecnico_asignado_id)
        socket.emit_inventario_event.assert_not_called()

    def test_equipo_operativo_en_bodega_es_listo_y_se_asigna(self):
        self.assertTrue(self.listado()[0]['disponibilidad_asignacion']['asignable'])
        self.assertEqual(self.asignar().status_code, 200)
        self.assertEqual(self.equipo.estado_asignacion, 'asignado_tecnico')
        self.assertEqual(self.equipo.tecnico_asignado_id, self.tecnico.id)
        self.assertEqual(self.listado(), [])

    def test_revision_activa_bloquea_incluso_si_inventario_dice_operativo(self):
        self.revision()
        estado = self.listado()[0]['disponibilidad_asignacion']
        self.assertEqual(estado['estado'], 'en_revision')
        self.assertEqual(estado['area'], 'energia')
        self.assertFalse(estado['asignable'])
        self.assert_bloqueado('en_revision')

    def test_operativo_finalizado_requiere_entrega_a_bodega(self):
        self.revision('cerrado', 'operativo')
        self.equipo.ubicacion = 'Departamento Energia'
        db.session.commit()
        self.assertEqual(self.listado()[0]['disponibilidad_asignacion']['estado'], 'por_entregar')
        self.assert_bloqueado('por_entregar')

    def test_entregado_y_operativo_permite_asignar(self):
        self.revision('cerrado', 'operativo', entregado=True)
        self.assertEqual(self.listado()[0]['disponibilidad_asignacion']['estado'], 'listo')
        self.assertEqual(self.asignar().status_code, 200)

    def test_reparables_y_fallas_no_se_asignan(self):
        for resultado in ['no_operativo', 'reparable', 'no_reparable', 'requiere_repuesto', None]:
            with self.subTest(resultado=resultado):
                self.revision('cerrado', resultado, entregado=True)
                self.assert_bloqueado('no_disponible')

    def test_ultima_revision_prevalece_sobre_entrega_anterior(self):
        self.revision('cerrado', 'operativo', entregado=True)
        self.revision('pendiente')
        self.assertEqual(self.listado()[0]['disponibilidad_asignacion']['estado'], 'en_revision')
        self.assert_bloqueado('en_revision')

    def test_orden_anulada_no_oculta_ultima_revision_valida(self):
        self.revision('cerrado', 'operativo', entregado=True)
        self.revision('anulado')
        self.assertEqual(self.listado()[0]['disponibilidad_asignacion']['estado'], 'listo')
        self.assertEqual(self.asignar().status_code, 200)

    def test_revision_historica_por_serie_tambien_bloquea(self):
        self.revision(vincular=False)
        self.assert_bloqueado('en_revision')

    def test_no_reasigna_tecnico_ni_armado(self):
        for estado in ['asignado_tecnico', 'asignado_armado']:
            self.equipo.estado_asignacion = estado
            db.session.commit()
            self.assertEqual(self.listado(), [])
            self.assertEqual(self.asignar().status_code, 409)
            self.assertEqual(self.equipo.estado_asignacion, estado)
        socket.emit_inventario_event.assert_not_called()

    def test_baja_otras_bodegas_y_no_operativos_no_se_asignan(self):
        for ubicacion, condicion in [('Bodega de baja', 'Operativo'), ('Bodega 2', 'Operativo'),
                                     ('Bodega central', 'Requiere revision'), ('Bodega central', 'No operativo / baja')]:
            self.equipo.ubicacion, self.equipo.estado_equipo = ubicacion, condicion
            db.session.commit()
            self.assert_bloqueado('no_disponible')

    def test_cambio_posterior_al_listado_se_revalida_en_confirmacion(self):
        self.assertTrue(self.listado()[0]['disponibilidad_asignacion']['asignable'])
        self.revision()
        self.assert_bloqueado('en_revision')

    def test_listado_normal_conserva_contrato_y_busqueda(self):
        normal = self.client.get('/inventarios/bodega_equipos').get_json()
        self.assertNotIn('disponibilidad_asignacion', normal[0])
        self.assertEqual(self.client.get('/inventarios/bodega_equipos?q=inexistente&para_asignacion=1').get_json(), [])


if __name__ == '__main__':
    unittest.main()
