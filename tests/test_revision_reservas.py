import importlib
import unittest
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError

import test_revision_disponibles as fixture
import test_revision_terrenos as terrenos_fixture


class RevisionReservasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.RevisionDisponiblesTest.setUpClass.__func__(cls)
        cls.inventarios = importlib.import_module(fixture.NAMESPACE + '.routes.inventarios_routes')
        cls.equipos = importlib.import_module(fixture.NAMESPACE + '.routes.equipos_routes')
        cls.app.register_blueprint(cls.inventarios.inventarios_blueprint, url_prefix='/inventarios')
        cls.app.register_blueprint(cls.equipos.equipos_bp, url_prefix='/equipos')

    def setUp(self):
        terrenos_fixture.RevisionTerrenosTest.setUp(self)
        self.orden.estado = 'cerrado'
        fixture.db.session.add(fixture.models.Armado(id_armado=27, centro_id=2, tecnico_id=1, estado='pendiente'))
        self.detalle = self.detalles[0]
        self.item = self.detalle.bodega_equipo
        self.item.ubicacion = 'Departamento PC'
        fixture.db.session.commit()
        self.url = f'/revision/ordenes/{self.orden.id_revision_orden}/detalles/{self.detalle.id_revision_detalle}/reserva'

    def reservar(self, **payload):
        return self.client.post(self.url, json={'tipo': 'armado', 'destino_id': 27, **payload})

    def reserva(self):
        return fixture.models.ReservaEquipoTrabajo.query.one()

    def cancelar(self, motivo='Cambio de planificacion'):
        return self.client.post(f'/revision/reservas/{self.reserva().id_reserva}/cancelar', json={'motivo': motivo})

    def test_reservar_armado_no_mueve_stock_ni_crea_equipos_instalados(self):
        respuesta = self.reservar()
        self.assertEqual(respuesta.status_code, 201, respuesta.get_json())
        reserva = respuesta.get_json()['reserva']
        self.assertEqual((reserva['tipo'], reserva['destino_id'], reserva['centro']), ('armado', 27, 'Centro 2'))
        self.assertEqual(self.item.ubicacion, 'Departamento PC')
        self.assertEqual(self.item.estado_asignacion, 'en_bodega')
        self.assertFalse(self.detalle.disponible_bodega)
        self.assertEqual(fixture.models.BodegaInventarioEquipo.query.count(), 3)
        self.assertEqual(fixture.models.EquiposIP.query.count(), 0)
        self.assertEqual(fixture.models.RevisionEquipoEvento.query.one().evento, 'equipo_reservado')

    def test_reserva_mantencion_usa_id_de_soporte_no_solo_el_centro(self):
        respuesta = self.reservar(tipo='mantencion', destino_id=2)
        self.assertEqual(respuesta.status_code, 201, respuesta.get_json())
        self.assertEqual(self.reserva().soporte_id, 2)
        self.assertIsNone(self.reserva().armado_id)

    def test_no_permite_reservar_dos_veces_ni_cambiar_destino_sin_cancelar(self):
        self.assertEqual(self.reservar().status_code, 201)
        self.assertEqual(self.reservar(tipo='mantencion', destino_id=1).status_code, 409)
        self.assertEqual(fixture.models.ReservaEquipoTrabajo.query.count(), 1)
        self.assertEqual(fixture.models.RevisionEquipoEvento.query.count(), 1)

    def test_indice_unico_impide_doble_reserva_concurrente_por_serie(self):
        self.reservar()
        fixture.db.session.add(fixture.models.ReservaEquipoTrabajo(serie_normalizada='s1', equipo_nombre='Duplicado',
            tipo='mantencion', destino_numero=1, centro_nombre='Centro 1', creado_por_nombre='Admin'))
        with self.assertRaises(IntegrityError):
            fixture.db.session.commit()
        fixture.db.session.rollback()
        self.assertEqual(fixture.models.ReservaEquipoTrabajo.query.count(), 1)

    def test_cancelacion_requiere_motivo_y_guarda_historial_sin_mover_equipo(self):
        self.reservar()
        self.assertEqual(self.cancelar(' ').status_code, 400)
        self.assertEqual(self.cancelar().status_code, 200)
        self.assertEqual(self.reserva().estado, 'cancelado')
        self.assertEqual(self.reserva().motivo_cancelacion, 'Cambio de planificacion')
        self.assertIsNotNone(self.reserva().fecha_cancelacion)
        self.assertEqual(self.item.ubicacion, 'Departamento PC')
        self.assertEqual(self.cancelar().status_code, 409)
        self.assertEqual(self.reservar(tipo='mantencion', destino_id=1).status_code, 201)
        self.assertEqual(fixture.models.ReservaEquipoTrabajo.query.count(), 2)

    def test_rechaza_trabajos_cerrados_remotos_inexistentes_y_payloads_invalidos(self):
        for tipo, id_, status in [('armado', 999, 404), ('mantencion', 3, 409), ('mantencion', 4, 409)]:
            self.assertEqual(self.reservar(tipo=tipo, destino_id=id_).status_code, status)
        for payload in [[], None, {}, {'tipo': 'otro', 'destino_id': 27}, {'tipo': 'armado', 'destino_id': True}, {'tipo': 'armado', 'destino_id': '27'}]:
            self.assertEqual(self.client.post(self.url, json=payload).status_code, 400)
        self.assertEqual(fixture.models.ReservaEquipoTrabajo.query.count(), 0)

    def test_equipo_debe_estar_operativo_cerrado_no_entregado_y_sin_revision_posterior(self):
        for entidad, campo, valor in [(self.orden, 'estado', 'en_revision'), (self.detalle, 'resultado', 'no_operativo'),
                                      (self.detalle, 'disponible_bodega', True), (self.item, 'estado_asignacion', 'asignado_tecnico')]:
            original = getattr(entidad, campo)
            setattr(entidad, campo, valor)
            fixture.db.session.commit()
            self.assertEqual(self.reservar().status_code, 409)
            setattr(entidad, campo, original)
            fixture.db.session.commit()
        posterior = fixture.models.RevisionEquipoOrden(area='energia', estado='pendiente')
        fixture.db.session.add(posterior)
        fixture.db.session.flush()
        fixture.db.session.add(fixture.models.RevisionEquipoDetalle(revision_orden_id=posterior.id_revision_orden,
            equipo_nombre='PC', numero_serie=' S1 '))
        fixture.db.session.commit()
        self.assertEqual(self.reservar().status_code, 409)

    def test_energia_no_reserva_ni_cancela_equipo_de_otro_departamento(self):
        self.reservar()
        fixture.models.User.query.first().rol = 'departamento energia'
        fixture.db.session.commit()
        self.assertEqual(self.reservar().status_code, 404)
        self.assertEqual(self.cancelar().status_code, 404)
        self.assertEqual(self.reserva().estado, 'reservado')

    def test_reserva_se_ve_en_revision_bodega_y_bloquea_asignacion_directa(self):
        self.reservar()
        revision = self.client.get('/revision/ordenes').get_json()[0]['detalles'][0]
        self.assertEqual(revision['reserva']['destino_id'], 27)
        inventario = self.client.get('/inventarios/bodega_equipos?para_asignacion=1').get_json()
        item = next(i for i in inventario if i['id_bodega_equipo'] == self.item.id_bodega_equipo)
        self.assertEqual(item['reserva']['centro'], 'Centro 2')
        self.assertEqual(item['disponibilidad_asignacion']['estado'], 'reservado')
        self.assertFalse(item['disponibilidad_asignacion']['asignable'])
        respuesta = self.client.post(f'/inventarios/bodega_equipos/{self.item.id_bodega_equipo}/asignar_tecnico', json={'tecnico_id': 1})
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(self.item.estado_asignacion, 'en_bodega')

    def test_entregar_a_bodega_conserva_reserva_y_cancelar_despues_no_lo_devuelve_al_departamento(self):
        self.reservar()
        self.assertEqual(self.entregar().status_code, 200)
        self.assertTrue(self.detalle.disponible_bodega)
        self.assertEqual(self.item.ubicacion, 'Bodega central')
        self.assertEqual(self.reserva().estado, 'reservado')
        self.assertEqual(self.cancelar().status_code, 200)
        self.assertEqual(self.item.ubicacion, 'Bodega central')
        self.assertTrue(self.detalle.disponible_bodega)

    def entregar(self):
        return self.client.post(f'/revision/ordenes/{self.orden.id_revision_orden}/entregar_disponibles', json={'detalle_ids': [self.detalle.id_revision_detalle]})

    def test_destino_cerrado_despues_de_reservar_impide_entrega_hasta_liberar(self):
        self.reservar()
        fixture.db.session.get(fixture.models.Armado, 27).estado = 'finalizado'
        fixture.db.session.commit()
        self.assertEqual(self.entregar().status_code, 409)
        self.assertFalse(self.detalle.disponible_bodega)
        self.assertEqual(self.cancelar().status_code, 200)
        self.assertEqual(self.entregar().status_code, 200)

    def test_reserva_bloquea_edicion_baja_eliminacion_y_reingreso_a_revision(self):
        self.reservar()
        self.assertEqual(self.client.put(f'/revision/ordenes/{self.orden.id_revision_orden}', json={'estado': 'anulado'}).status_code, 409)
        path = f'/inventarios/bodega_equipos/{self.item.id_bodega_equipo}'
        self.assertEqual(self.client.put(path, json={'estado_equipo': 'No operativo / baja'}).status_code, 409)
        self.assertEqual(self.client.delete(path).status_code, 409)
        respuesta = self.client.post('/revision/ordenes', json={'area': 'energia', 'detalles': [
            {'bodega_equipo_id': self.item.id_bodega_equipo, 'equipo_nombre': 'PC'}]})
        self.assertEqual(respuesta.status_code, 409, respuesta.get_json())

    def test_escaneo_o_guardado_en_armado_no_puede_usar_serie_reservada(self):
        self.reservar()
        validar = self.client.get('/equipos/validar-serie?numero_serie=%20S1%20').get_json()
        self.assertEqual(validar['tipo'], 'equipo_reservado')
        self.assertIs(validar['entregado_bodega'], False)
        self.assertEqual(validar['departamento_revision'], self.orden.area)
        self.assertIn('falta registrar su entrega a bodega', validar['error'])
        respuesta = self.client.post('/equipos/', json={'centro_id': 2, 'nombre': 'PC', 'numero_serie': ' S1 ', 'armado_id': 27})
        self.assertEqual(respuesta.status_code, 409, respuesta.get_json())
        self.assertEqual(respuesta.get_json(), validar)
        self.assertEqual(fixture.models.EquiposIP.query.count(), 0)

    def test_aviso_de_reserva_distingue_entrega_ya_realizada(self):
        self.reservar()
        self.assertEqual(self.entregar().status_code, 200)
        validar = self.client.get('/equipos/validar-serie?numero_serie=S1').get_json()
        self.assertIs(validar['entregado_bodega'], True)
        self.assertIn('Ya fue entregado a bodega', validar['error'])
        self.assertNotIn('Aun permanece', validar['error'])
        respuesta = self.client.post('/equipos/', json={'centro_id': 2, 'nombre': 'PC', 'numero_serie': 'S1', 'armado_id': 27})
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(respuesta.get_json(), validar)

    def test_aviso_sin_revision_no_inventa_ubicacion(self):
        self.reservar()
        self.reserva().revision_detalle_id = None
        fixture.db.session.commit()
        validar = self.client.get('/equipos/validar-serie?numero_serie=S1').get_json()
        self.assertIsNone(validar['entregado_bodega'])
        self.assertIsNone(validar['departamento_revision'])
        self.assertNotIn('Aun permanece', validar['error'])
        self.assertNotIn('Ya fue entregado', validar['error'])
        self.assertEqual(validar['tipo'], 'equipo_reservado')

    def test_requiere_sesion_y_fallo_de_guardado_no_emite_avisos(self):
        with (patch.object(fixture.db.session, 'commit', side_effect=RuntimeError('Fallo simulado')),
              patch.object(fixture.routes, 'emit_inventario_event') as emitir):
            self.assertEqual(self.reservar().status_code, 500)
            emitir.assert_not_called()
        self.assertEqual(fixture.models.ReservaEquipoTrabajo.query.count(), 0)
        self.client.environ_base.pop('HTTP_AUTHORIZATION')
        with self.app.app_context():
            self.assertEqual(self.reservar().status_code, 401)


if __name__ == '__main__':
    unittest.main()
