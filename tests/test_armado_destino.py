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
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import text


# Isolated app and in-memory SQLite only. Never run the production factory/configuration.
NS = '_armado_destino_tests'
ROOT = Path(__file__).resolve().parents[1] / 'app'
for nombre, carpeta in [(NS, ROOT), (NS + '.routes', ROOT / 'routes')]:
    package = types.ModuleType(nombre)
    package.__path__ = [str(carpeta)]
    sys.modules[nombre] = package
socket = types.ModuleType(NS + '.socketio_ext')
for nombre in ('emit_armado_event', 'emit_actividad_event', 'emit_inventario_event'):
    setattr(socket, nombre, Mock())
sys.modules[socket.__name__] = socket
models = importlib.import_module(NS + '.models')
db = importlib.import_module(NS + '.database').db
routes = importlib.import_module(NS + '.routes.armados_routes')
centros = importlib.import_module(NS + '.routes.centros_routes')
equipos_routes = importlib.import_module(NS + '.routes.equipos_routes')
service = importlib.import_module(NS + '.armado_destino')


class DestinoArmadoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Flask('destino-tests')
        cls.app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:', SQLALCHEMY_TRACK_MODIFICATIONS=False)
        db.init_app(cls.app)
        cls.app.register_blueprint(routes.armados_blueprint, url_prefix='/armados')
        cls.app.register_blueprint(centros.centros_blueprint, url_prefix='/centros')
        cls.app.register_blueprint(equipos_routes.equipos_bp, url_prefix='/equipos')

    def setUp(self):
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.admin = models.User(id=1, name='Admin', rol='admin', email='admin@example.test', password_hash='test')
        db.session.add_all([self.admin, models.Cliente(id_cliente=1, nombre='Cliente'), models.Cliente(id_cliente=2, nombre='Otro cliente')])
        db.session.flush()
        razon = models.RazonSocial(cliente_id=1, razon_social='Razon')
        db.session.add(razon)
        db.session.flush()
        db.session.add_all([models.Centro(id_centro=i, nombre=nombre, estado='activo', cliente_id=1, razon_social_id=razon.id_razon_social)
                            for i, nombre in [(2, 'Chidhuapi'), (3, 'Nuevo centro'), (4, 'Centro vacio')]])
        self.armado = models.Armado(id_armado=8, centro_id=2, tecnico_id=1, estado='finalizado',
                                   total_cajas_manual=2, cajas_estado_json='{"Caja 1":"cerrada","Caja 2":"cerrada"}', observacion='Plano y observaciones')
        self.equipo = models.EquiposIP(id_equipo=101, centro_id=2, nombre='Router', numero_serie='SERIE-101', ip='192.168.1.2', caja='Caja 1')
        self.material = models.ArmadoMaterial(id_material=11, armado_id=8, nombre='Cable', cantidad=30, caja='Caja 2')
        self.guia = models.ArmadoGuiaSalida(id_guia_salida=1, armado_id=8, numero_guia='GS-8-01', fecha_salida=date(2026, 12, 2), estado='cancelado', cajas_json='["Caja 1","Caja 2"]')
        self.adjunto = models.ArmadoObservacionImagen(id_imagen=21, armado_id=8, posicion=1, archivo='plano.pdf', nombre='Plano del sistema')
        self.reserva = models.ReservaEquipoTrabajo(id_reserva=1, tipo='armado', armado_id=8, destino_numero=8, centro_nombre='Chidhuapi', cliente_nombre='Cliente',
                                                  equipo_nombre='UPS', creado_por_nombre='Energia', creado_por_id=1)
        db.session.add_all([self.armado, self.equipo, self.material, self.guia, self.adjunto, self.reserva,
                            models.ConexionesEspeciales(id=1, centro_id=2, nombre='Switch', numero_conexion='5'),
                            models.ArmadoCajaMovimiento(id_movimiento=1, armado_id=8, tipo='equipo', item_id=101, nombre_item='Router', caja='Caja 1')])
        db.session.commit()
        self.client = self.app.test_client()
        socket.emit_armado_event.reset_mock()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def headers(self):
        return {'Authorization': 'Bearer ' + jwt.encode({'user_id': 1, 'exp': datetime.now(timezone.utc) + timedelta(hours=1)}, routes.SECRET_KEY, algorithm='HS256')}

    def cambiar(self, **datos):
        payload = dict(centro_origen_id=2, centro_destino_id=3, motivo='Cambio de centro del cliente')
        payload.update(datos)
        return self.client.post('/armados/8/cambiar-destino', headers=self.headers(), json=payload)

    def intacto(self):
        db.session.expire_all()
        self.assertEqual(db.session.get(models.Armado, 8).centro_id, 2)
        self.assertEqual(db.session.get(models.EquiposIP, 101).centro_id, 2)
        self.assertEqual(models.ArmadoCambioDestino.query.count(), 0)

    def test_mueve_ficha_equipos_conexiones_y_reservas_sin_duplicar_ni_cambiar_bultos(self):
        r = self.cambiar()
        self.assertEqual(r.status_code, 200, r.get_json())
        db.session.expire_all()
        self.assertEqual((self.armado.centro_id, self.armado.estado, self.armado.tecnico_id), (3, 'finalizado', 1))
        self.assertEqual((self.equipo.centro_id, self.equipo.numero_serie, self.equipo.ip, self.equipo.caja), (3, 'SERIE-101', '192.168.1.2', 'Caja 1'))
        self.assertEqual((self.material.armado_id, self.material.cantidad, self.material.caja), (8, 30, 'Caja 2'))
        self.assertEqual(self.armado.cajas_estado_json, '{"Caja 1":"cerrada","Caja 2":"cerrada"}')
        self.assertEqual((self.adjunto.armado_id, self.adjunto.archivo), (8, 'plano.pdf'))
        self.assertEqual((self.guia.estado, self.guia.numero_guia), ('cancelado', 'GS-8-01'))
        self.assertEqual(db.session.get(models.ConexionesEspeciales, 1).centro_id, 3)
        self.assertEqual(self.reserva.centro_nombre, 'Nuevo centro')
        self.assertEqual(models.Armado.query.filter_by(centro_id=2).count(), 0)
        self.assertEqual(models.Armado.query.count(), 1)
        self.assertIsNotNone(db.session.get(models.Centro, 2))
        self.assertEqual(r.get_json()['cambio']['detalle']['equipos'], [101])
        self.assertTrue(socket.emit_armado_event.called)

    def test_consulta_lista_activos_mismo_cliente_y_auditoria(self):
        db.session.get(models.Centro, 4).estado = 'cese'
        db.session.commit()
        r = self.client.get('/armados/8/destino', headers=self.headers())
        self.assertEqual([c['id_centro'] for c in r.get_json()['destinos']], [3])
        self.assertEqual(r.get_json()['resumen'], dict(equipos=1, materiales=1, adjuntos=1))
        self.assertEqual(r.get_json()['historial'], [])
        self.cambiar()
        data = self.client.get('/armados/8/destino', headers=self.headers()).get_json()
        self.assertEqual(data['historial'][0]['origen'], 'Chidhuapi')
        self.assertEqual(data['historial'][0]['responsable'], 'Admin')

    def test_centro_vacio_se_elimina_sin_tocar_el_armado_trasladado_ni_su_auditoria(self):
        self.assertEqual(self.cambiar().status_code, 200)
        r = self.client.delete('/centros/2', headers=self.headers())
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIsNone(db.session.get(models.Centro, 2))
        self.assertEqual(db.session.get(models.EquiposIP, 101).centro_id, 3)
        self.assertEqual(db.session.get(models.Armado, 8).centro_id, 3)
        self.assertEqual(models.ArmadoCambioDestino.query.one().origen_nombre, 'Chidhuapi')

    def test_no_borra_origen_con_soporte_historico_y_no_lo_mueve(self):
        soporte = models.Soporte(id_soporte=1, centro_id=2, problema='Evento anterior', tipo='remoto', fecha_soporte=date(2026, 11, 1))
        db.session.add(soporte)
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 200)
        r = self.client.delete('/centros/2', headers=self.headers())
        self.assertEqual(r.status_code, 409)
        self.assertIn('soporte', [v['tabla'] for v in r.get_json()['referencias']])
        self.assertEqual(db.session.get(models.Soporte, 1).centro_id, 2)
        self.assertEqual(db.session.get(models.EquiposIP, 101).centro_id, 3)

    def test_no_se_puede_eliminar_destino_ni_centro_con_equipos(self):
        self.assertEqual(self.client.delete('/centros/2').status_code, 409)
        self.intacto()
        self.cambiar()
        self.assertEqual(self.client.delete('/centros/3').status_code, 409)
        self.assertIsNotNone(db.session.get(models.ArmadoMaterial, 11))

    def test_bloquea_guias_vigentes_y_recepcionadas(self):
        for estado in ('en_transito_centro', 'recepcionado_en_centro'):
            self.guia.estado = estado
            db.session.commit()
            self.assertEqual(self.cambiar().status_code, 409)
            self.intacto()
        self.guia.estado = 'cancelado'
        self.guia.fecha_recepcion_centro = datetime(2026, 12, 3)
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 409)

    def test_bloquea_destino_con_equipos_u_otro_armado(self):
        equipo = models.EquiposIP(id_equipo=102, centro_id=3, nombre='PC')
        db.session.add(equipo)
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 409)
        self.intacto()
        db.session.delete(equipo)
        db.session.add(models.Armado(id_armado=9, centro_id=3, tecnico_id=1))
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 409)
        self.intacto()

    def test_no_acepta_otro_cliente_cese_o_destino_inexistente(self):
        destino = db.session.get(models.Centro, 3)
        destino.cliente_id = 2
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 409)
        destino.cliente_id, destino.estado = 1, 'cese'
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 409)
        self.assertEqual(self.cambiar(centro_destino_id=999).status_code, 404)
        self.intacto()

    def test_una_instalacion_confirmada_o_actividad_activa_bloquean_el_cambio(self):
        confirmacion = models.ArmadoInstalacionConfirmada(armado_id=8, fecha_instalacion=date(2026, 12, 20))
        db.session.add(confirmacion)
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 409)
        db.session.delete(confirmacion)
        actividad = models.Actividad(id_actividad=1, centro_id=2, estado='Pendiente', nombre_actividad='Instalacion')
        db.session.add_all([actividad, models.ArmadoActividadInstalacion(actividad_id=1, armado_id=8)])
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 409)
        actividad.estado = 'Cancelado'
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 200)
        self.assertEqual(db.session.get(models.Actividad, 1).centro_id, 2)
        self.assertEqual(self.client.delete('/centros/2').status_code, 409)

    def test_validacion_reintentos_y_proteccion_del_put_anterior(self):
        for datos in ({'motivo': ''}, {'motivo': 'x' * 2001}, {'centro_destino_id': 2}, {'centro_origen_id': True}):
            self.assertEqual(self.cambiar(**datos).status_code, 400)
            self.intacto()
        self.assertEqual(self.client.put('/armados/8', json={'centro_id': 3}).status_code, 409)
        self.assertEqual(self.cambiar().status_code, 200)
        self.assertEqual(self.cambiar().status_code, 409)
        self.assertEqual(models.ArmadoCambioDestino.query.count(), 1)

    def test_fallo_de_commit_revierte_toda_la_operacion(self):
        with patch.object(db.session, 'commit', side_effect=SQLAlchemyError('fallo simulado')):
            self.assertEqual(self.cambiar().status_code, 500)
        self.intacto()
        self.assertEqual(db.session.get(models.ConexionesEspeciales, 1).centro_id, 2)
        self.assertEqual(self.reserva.centro_nombre, 'Chidhuapi')
        socket.emit_armado_event.assert_not_called()

    def test_autenticacion_y_roles_en_consulta_y_cambio(self):
        self.assertEqual(self.client.get('/armados/8/destino').status_code, 401)
        self.assertEqual(self.client.post('/armados/8/cambiar-destino', json={}).status_code, 401)
        for rol in ('tecnico', 'soporte', 'inventario'):
            self.admin.rol = rol
            db.session.commit()
            self.assertEqual(self.cambiar().status_code, 403)
            self.assertEqual(self.client.get('/armados/8/destino', headers=self.headers()).status_code, 403)
        self.intacto()

    def test_bloqueo_postgresql_no_incluye_tablas_nullable_del_join(self):
        sql = str(db.session.query(models.Centro).with_for_update(of=models.Centro).statement.compile(dialect=postgresql.dialect()))
        self.assertTrue(sql.endswith('FOR UPDATE OF centros'))

    def test_eliminar_centro_detecta_fk_cascade_en_tabla_fuera_del_orm(self):
        db.session.execute(text('CREATE TABLE historial_externo (id INTEGER PRIMARY KEY, centro INTEGER REFERENCES centros(id_centro) ON DELETE CASCADE)'))
        try:
            db.session.execute(text('INSERT INTO historial_externo VALUES (1, 4)'))
            db.session.commit()
            r = self.client.delete('/centros/4')
            self.assertEqual(r.status_code, 409)
            self.assertIn('historial_externo', [v['tabla'] for v in r.get_json()['referencias']])
            self.assertEqual(db.session.execute(text('SELECT centro FROM historial_externo')).scalar_one(), 4)
        finally:
            db.session.execute(text('DROP TABLE historial_externo'))
            db.session.commit()

    def test_un_guardado_mobile_antiguo_no_recrea_equipos_en_el_centro_original(self):
        self.cambiar()
        r = self.client.post('/equipos/', json=dict(centro_id=2, armado_id=8, nombre='PC', numero_serie='NUEVA-SERIE'))
        self.assertEqual(r.status_code, 409, r.get_json())
        self.assertIn('Actualiza la planilla', r.get_json()['error'])
        self.assertEqual(models.EquiposIP.query.filter_by(centro_id=2).count(), 0)
        r = self.client.put('/equipos/101', json=dict(centro_id=2, armado_id=8, numero_serie='OTRA-SERIE'))
        self.assertEqual(r.status_code, 409)
        self.assertEqual(db.session.get(models.EquiposIP, 101).numero_serie, 'SERIE-101')

    def test_otro_armado_en_origen_exige_revision_antes_de_mover_equipos(self):
        db.session.add(models.Armado(id_armado=9, centro_id=2, tecnico_id=1))
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 409)
        self.intacto()

    def test_no_mezcla_un_destino_con_instalacion_manual_ni_mueve_un_origen_instalado(self):
        registro = models.InstalacionNueva(centro_id=3, fecha_instalacion=date(2026, 6, 16), inicio_monitoreo=date(2026, 6, 16), documento_acta='instalacion.pdf')
        db.session.add(registro)
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 409)
        self.intacto()
        registro.centro_id = 2
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 409)
        self.intacto()

    def test_operaciones_puede_trasladar_sin_necesidad_de_ser_admin(self):
        self.admin.rol = 'operaciones'
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 200)

    def test_actualiza_la_referencia_de_bodega_sin_devolver_el_equipo_al_stock(self):
        equipo = models.BodegaInventarioEquipo(id_bodega_equipo=1, numero_serie='SERIE-101', codigo='C-1', equipo_nombre='Router',
                                               estado_asignacion='asignado_armado', ubicacion='Asignado a armado',
                                               observacion_asignacion='Armado 8 - Chidhuapi')
        db.session.add(equipo)
        db.session.commit()
        self.assertEqual(self.cambiar().status_code, 200)
        self.assertEqual((equipo.estado_asignacion, equipo.ubicacion), ('asignado_armado', 'Asignado a armado'))
        self.assertEqual(equipo.observacion_asignacion, 'Armado 8 - Nuevo centro')


if __name__ == '__main__':
    unittest.main()
