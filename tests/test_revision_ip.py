import importlib
import unittest
from datetime import date, datetime, timedelta, timezone

import jwt
from sqlalchemy import create_engine, inspect, text

import test_revision_disponibles as fixture
import test_revision_reservas as reservas_fixture


class RevisionIPTest(unittest.TestCase):
    reservar = reservas_fixture.RevisionReservasTest.reservar
    reserva = reservas_fixture.RevisionReservasTest.reserva
    entregar = reservas_fixture.RevisionReservasTest.entregar
    @classmethod
    def setUpClass(cls):
        reservas_fixture.RevisionReservasTest.setUpClass.__func__(cls)
        cls.mantenciones = importlib.import_module(fixture.NAMESPACE + '.routes.mantenciones_terreno_routes')
        cls.app.register_blueprint(cls.mantenciones.mantenciones_terreno_blueprint, url_prefix='/mantenciones')

    def setUp(self):
        reservas_fixture.RevisionReservasTest.setUp(self)
        self.detalle.ip_configurada = '10.10.1.20'
        fixture.db.session.commit()

    def entregar_tecnico(self, reservar=True):
        if reservar:
            self.assertEqual(self.reservar().status_code, 201)
        self.assertEqual(self.entregar().status_code, 200)
        respuesta = self.client.post(f'/inventarios/bodega_equipos/{self.item.id_bodega_equipo}/asignar_tecnico',
            json={'tecnico_id': 1, 'reserva_id': self.reserva().id_reserva})
        self.assertEqual(respuesta.status_code, 200, respuesta.get_json())

    def guardar(self, **campos):
        return self.client.post('/equipos/', json={'centro_id': 2, 'nombre': 'UPS', 'numero_serie': 'S1', 'armado_id': 27, **campos})

    def editar_ip(self, ip):
        return self.client.put(f'/revision/ordenes/{self.orden.id_revision_orden}', json={
            'detalles': [{'id_revision_detalle': self.detalle.id_revision_detalle, 'ip_configurada': ip}]})

    def test_ip_editable_opcional_validada_y_con_historial_aun_con_reserva(self):
        self.reservar()
        self.assertEqual(self.editar_ip(' 10.10.1.21 ').status_code, 200)
        self.assertEqual(self.detalle.ip_configurada, '10.10.1.21')
        self.assertEqual(self.reserva().estado, 'reservado')
        for ip in ['999.1.1.1', 'texto', '10.1.1.1/24', '::1']:
            self.assertEqual(self.editar_ip(ip).status_code, 400)
        self.assertEqual(self.detalle.ip_configurada, '10.10.1.21')
        self.assertEqual(self.editar_ip('').status_code, 200)
        self.assertIsNone(self.detalle.ip_configurada)
        self.assertEqual(fixture.models.RevisionEquipoEvento.query.filter_by(evento='ip_configurada').count(), 2)

    def test_no_edita_ip_de_historial_ni_desde_otro_departamento(self):
        self.reservar()
        self.entregar()
        self.assertEqual(self.editar_ip('10.10.1.21').status_code, 409)
        fixture.models.User.query.first().rol = 'departamento energia'
        fixture.db.session.commit()
        self.assertEqual(self.editar_ip('10.10.1.21').status_code, 404)

    def test_editar_ip_no_cambia_la_fecha_de_cierre_de_revision(self):
        self.orden.fecha_cierre = datetime(2026, 12, 1, 10, 0)
        fixture.db.session.commit()
        respuesta = self.client.put(f'/revision/ordenes/{self.orden.id_revision_orden}', json={
            'estado': 'cerrado', 'detalles': [{'id_revision_detalle': self.detalle.id_revision_detalle, 'ip_configurada': '10.10.1.21'}]})
        self.assertEqual(respuesta.status_code, 200, respuesta.get_json())
        self.assertEqual(self.orden.fecha_cierre, datetime(2026, 12, 1, 10, 0))

    def test_entrega_solo_a_tecnicos_del_trabajo_y_con_reserva_explicitamente_confirmada(self):
        self.reservar()
        self.entregar()
        path = f'/inventarios/bodega_equipos/{self.item.id_bodega_equipo}/asignar_tecnico'
        for payload in [{'tecnico_id': 1}, {'tecnico_id': 1, 'reserva_id': 999}]:
            self.assertEqual(self.client.post(path, json=payload).status_code, 409)
        fixture.db.session.add(fixture.models.User(id=9, name='Otro tecnico', email='otro@example.test', rol='tecnico', password_hash='test'))
        fixture.db.session.commit()
        self.assertEqual(self.client.post(path, json={'tecnico_id': 9, 'reserva_id': self.reserva().id_reserva}).status_code, 409)
        self.assertEqual(self.item.estado_asignacion, 'en_bodega')

    def test_flujo_completo_recupera_ip_no_instala_hasta_guardar_y_aplica_reserva(self):
        self.reservar()
        self.assertEqual(self.editar_ip('10.10.1.21').status_code, 200)
        self.entregar_tecnico(reservar=False)
        self.assertEqual(fixture.models.EquiposIP.query.count(), 0)
        validar = self.client.get('/equipos/validar-serie?numero_serie=S1&centro_id=2&armado_id=27').get_json()
        self.assertFalse(validar['duplicado'])
        self.assertEqual(validar['ip_configurada'], '10.10.1.21')
        respuesta = self.guardar()
        self.assertEqual(respuesta.status_code, 201, respuesta.get_json())
        equipo = fixture.models.EquiposIP.query.one()
        self.assertEqual((equipo.ip, equipo.centro_id, equipo.numero_serie), ('10.10.1.21', 2, 'S1'))
        self.assertEqual(self.reserva().estado, 'aplicado')
        self.assertEqual(self.reserva().equipo_aplicado_id, equipo.id_equipo)
        self.assertEqual(self.item.estado_asignacion, 'asignado_armado')
        datos = self.client.get('/equipos/?centro_id=2').get_json()
        self.assertEqual(datos[0]['ip'], '10.10.1.21')
        self.assertEqual(self.guardar().status_code, 409)

    def test_equipo_sin_ip_puede_completar_el_mismo_flujo(self):
        self.detalle.ip_configurada = None
        fixture.db.session.commit()
        self.entregar_tecnico()
        respuesta = self.guardar()
        self.assertEqual(respuesta.status_code, 201, respuesta.get_json())
        self.assertIsNone(fixture.models.EquiposIP.query.one().ip)
        self.assertEqual(self.reserva().estado, 'aplicado')

    def test_no_permite_otro_armado_otro_centro_o_identidad_suplantada(self):
        self.entregar_tecnico()
        for params in [{'armado_id': 28}, {'centro_id': 1}]:
            self.assertEqual(self.guardar(**params).status_code, 409)
        fixture.db.session.add(fixture.models.User(id=9, name='Otro', email='otro@example.test', rol='tecnico', password_hash='test'))
        fixture.db.session.commit()
        token = jwt.encode({'user_id': 9, 'exp': datetime.now(timezone.utc) + timedelta(hours=1)}, self.app.config['SECRET_KEY'], algorithm='HS256')
        self.client.environ_base['HTTP_AUTHORIZATION'] = f'Bearer {token}'
        self.assertEqual(self.guardar(caja_tecnico_id=1).status_code, 409)
        self.assertEqual(fixture.models.EquiposIP.query.count(), 0)

    def test_ip_existente_requiere_confirmacion_y_confirmacion_obsoleta_se_rechaza(self):
        equipo = fixture.models.EquiposIP(centro_id=2, nombre='UPS', numero_serie='OLD', ip='10.10.1.8')
        fixture.db.session.add(equipo)
        fixture.db.session.commit()
        self.entregar_tecnico()
        path = f'/equipos/{equipo.id_equipo}'
        data = {'numero_serie': 'S1', 'armado_id': 27}
        conflicto = self.client.put(path, json=data)
        self.assertEqual(conflicto.status_code, 409)
        self.assertEqual(conflicto.get_json()['tipo'], 'ip_revision_conflicto')
        self.assertEqual(equipo.ip, '10.10.1.8')
        self.assertEqual(self.client.put(path, json={**data, 'confirmar_cambio_ip': True, 'confirmar_ip_revision': '10.10.1.99'}).status_code, 409)
        resultado = self.client.put(path, json={**data, 'confirmar_cambio_ip': True, 'confirmar_ip_revision': '10.10.1.20'})
        self.assertEqual(resultado.status_code, 200, resultado.get_json())
        self.assertEqual((equipo.ip, equipo.numero_serie), ('10.10.1.20', 'S1'))

    def test_ip_duplicada_en_centro_no_modifica_equipo_ni_consume_reserva(self):
        fixture.db.session.add(fixture.models.EquiposIP(centro_id=2, nombre='PC', numero_serie='OTHER', ip='10.10.1.20'))
        fixture.db.session.commit()
        self.entregar_tecnico()
        respuesta = self.guardar()
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(respuesta.get_json()['tipo'], 'ip_duplicada_centro')
        self.assertEqual(self.reserva().estado, 'reservado')
        self.assertEqual(fixture.models.EquiposIP.query.count(), 1)

    def test_mantencion_sin_armado_toma_ip_y_consume_reserva_solo_en_su_actividad(self):
        models, db = fixture.models, fixture.db
        models.Encargado.query.get(1).user_id = 1
        db.session.add(models.Actividad(id_actividad=20, centro_id=1, soporte_id=2, nombre_actividad='Visita', tecnico_encargado=1, estado='Pendiente'))
        db.session.add(models.MantencionTerreno(id_mantencion_terreno=30, actividad_id=20, centro_id=1, fecha_ingreso=date(2026, 12, 11)))
        equipo = models.EquiposIP(centro_id=1, nombre='UPS', numero_serie='OLD')
        db.session.add(equipo)
        db.session.commit()
        self.assertEqual(self.reservar(tipo='mantencion', destino_id=2).status_code, 201)
        self.entregar_tecnico(reservar=False)
        respuesta = self.client.post('/mantenciones/30/cambios_equipo', json={'equipo_id': equipo.id_equipo, 'serie_nueva': 'S1'})
        self.assertEqual(respuesta.status_code, 201, respuesta.get_json())
        self.assertEqual(equipo.ip, '10.10.1.20')
        self.assertEqual(self.reserva().estado, 'aplicado')
        self.assertEqual(self.item.estado_asignacion, 'instalado')
        self.assertIsNone(models.CambioEquipoMantencion.query.one().armado_id)

    def test_esquema_ip_aditivo_e_idempotente(self):
        modulo = importlib.import_module(fixture.NAMESPACE + '.revision_ip_schema')
        engine = create_engine('sqlite:///:memory:')
        try:
            with engine.begin() as connection:
                connection.execute(text('CREATE TABLE revision_equipos_detalles (id_revision_detalle INTEGER PRIMARY KEY)'))
                connection.execute(text('CREATE TABLE reservas_equipos_trabajo (id_reserva INTEGER PRIMARY KEY)'))
            modulo.ensure_revision_ip_schema(engine)
            modulo.ensure_revision_ip_schema(engine)
            self.assertIn('ip_configurada', {c['name'] for c in inspect(engine).get_columns('revision_equipos_detalles')})
            self.assertIn('fecha_aplicacion', {c['name'] for c in inspect(engine).get_columns('reservas_equipos_trabajo')})
        finally:
            engine.dispose()


if __name__ == '__main__':
    unittest.main()
