"""All tests use the isolated SQLite fixture, never the production app factory."""
import json
import unittest
from unittest.mock import patch

from sqlalchemy.exc import SQLAlchemyError
import test_armado_destino as fixture

models, db, routes = fixture.models, fixture.db, fixture.routes


class DevolucionArmadoTest(unittest.TestCase):
    setUpClass = classmethod(fixture.DestinoArmadoTest.setUpClass.__func__)
    setUp = fixture.DestinoArmadoTest.setUp
    tearDown = fixture.DestinoArmadoTest.tearDown
    headers = fixture.DestinoArmadoTest.headers

    def vista(self):
        return self.client.get('/armados/8/devolucion-bodega', headers=self.headers()).get_json()

    def payload(self):
        vista = self.vista()
        return dict(centro_id=2, version=vista['version'], motivo='Cambio de destino cancelado', recepcion_fisica=True,
                    condiciones={'101': 'Operativo'}, condicion_materiales='Requiere revision')

    def recibir(self, **datos):
        payload = self.payload()
        payload.update(datos)
        return self.client.post('/armados/8/devolucion-bodega', headers=self.headers(), json=payload)

    def test_recepcion_guarda_historial_libera_series_y_registra_materiales_sin_sumarlos_como_equipos(self):
        respuesta = self.recibir()
        self.assertEqual(respuesta.status_code, 200, respuesta.get_json())
        detalle = respuesta.get_json()['devolucion']['detalle']
        self.assertEqual(detalle['total_bultos'], 2)
        self.assertEqual(detalle['original']['equipos'][0]['ip'], '192.168.1.2')
        self.assertEqual(models.EquiposIP.query.count(), 0)
        self.assertEqual(models.ArmadoMaterial.query.count(), 0)
        self.assertEqual(models.ConexionesEspeciales.query.count(), 0)
        stock = models.BodegaInventarioEquipo.query.one()
        self.assertEqual((stock.numero_serie, stock.estado_asignacion, stock.estado_equipo), ('SERIE-101', 'en_bodega', 'Operativo'))
        material = models.BodegaMaterialDevuelto.query.one()
        self.assertEqual((material.nombre, float(material.cantidad), material.estado), ('Cable', 30, 'Requiere revision'))
        self.assertEqual(self.armado.estado, 'devuelto_bodega')
        self.assertEqual(self.armado.total_cajas_manual, 2)
        self.assertEqual(self.guia.estado, 'cancelado')
        self.assertEqual(self.reserva.estado, 'cancelado')
        self.assertEqual(models.ArmadoObservacionImagen.query.count(), 1)
        self.assertEqual(models.ArmadoCajaMovimiento.query.count(), 1)
        self.assertIsNotNone(db.session.get(models.Centro, 2))
        self.assertEqual(self.vista()['devolucion']['detalle']['total_bultos'], 2)

    def test_reintento_no_duplica_stock_ni_reescribe_recepcion(self):
        payload = self.payload()
        for _ in range(2):
            respuesta = self.client.post('/armados/8/devolucion-bodega', headers=self.headers(), json=payload)
            self.assertEqual(respuesta.status_code, 200, respuesta.get_json())
        self.assertEqual(models.ArmadoDevolucion.query.count(), 1)
        self.assertEqual(models.BodegaInventarioEquipo.query.count(), 1)
        self.assertEqual(models.BodegaMaterialDevuelto.query.count(), 1)

    def test_actualiza_stock_existente_sin_duplicar(self):
        stock = models.BodegaInventarioEquipo(id_bodega_equipo=51, numero_serie='serie-101', codigo='C-101', equipo_nombre='Router',
            estado_asignacion='asignado_armado', observacion_asignacion='Armado 8 - Chidhuapi')
        db.session.add(stock)
        db.session.commit()
        self.assertEqual(self.recibir(condiciones={'101': 'Requiere revision'}).status_code, 200)
        self.assertEqual(models.BodegaInventarioEquipo.query.count(), 1)
        self.assertEqual((stock.estado_asignacion, stock.estado_equipo), ('en_bodega', 'Requiere revision'))

    def test_sin_confirmacion_motivo_o_condicion_no_modifica(self):
        for cambio in [dict(recepcion_fisica=False), dict(motivo=' '), dict(condiciones={}),
                       dict(condiciones={'101': 'Cualquier cosa'}), dict(condicion_materiales='')]:
            self.assertEqual(self.recibir(**cambio).status_code, 400)
        self.assertEqual(models.ArmadoDevolucion.query.count(), 0)
        self.assertEqual(models.EquiposIP.query.count(), 1)

    def test_datos_obsoletos_requieren_revisar_otra_vez(self):
        payload = self.payload()
        self.material.cantidad = 40
        db.session.commit()
        respuesta = self.client.post('/armados/8/devolucion-bodega', headers=self.headers(), json=payload)
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(models.BodegaInventarioEquipo.query.count(), 0)

    def test_bloquea_despacho_vigente_recepcion_instalacion_o_actividad_pendiente(self):
        for estado in ['en_transito_centro', 'recepcionado_en_centro']:
            self.guia.estado = estado
            db.session.commit()
            self.assertEqual(self.recibir().status_code, 409)
        self.guia.estado = 'cancelado'
        db.session.add(models.ArmadoInstalacionConfirmada(armado_id=8, fecha_instalacion=fixture.date(2026, 12, 1)))
        db.session.commit()
        self.assertEqual(self.recibir().status_code, 409)
        self.assertEqual(models.EquiposIP.query.count(), 1)

    def test_otro_centro_con_misma_serie_bloquea_sin_modificar(self):
        db.session.add(models.EquiposIP(id_equipo=102, nombre='Otro router', centro_id=3, numero_serie='serie-101'))
        db.session.commit()
        self.assertEqual(self.recibir().status_code, 409)
        self.assertEqual(models.BodegaInventarioEquipo.query.count(), 0)

    def test_no_sobrescribe_stock_de_otro_armado(self):
        db.session.add(models.BodegaInventarioEquipo(numero_serie='SERIE-101', codigo='C101', equipo_nombre='Router',
            estado_asignacion='asignado_armado', observacion_asignacion='Armado 99 - Otro centro'))
        db.session.commit()
        self.assertEqual(self.recibir().status_code, 409)
        self.assertEqual(models.ArmadoDevolucion.query.count(), 0)
        self.assertEqual(models.EquiposIP.query.count(), 1)

    def test_error_de_commit_revierte_toda_la_operacion(self):
        payload = self.payload()
        with patch.object(db.session, 'commit', side_effect=SQLAlchemyError('Fallo simulado')):
            respuesta = self.client.post('/armados/8/devolucion-bodega', headers=self.headers(), json=payload)
        self.assertEqual(respuesta.status_code, 500)
        self.assertEqual(models.ArmadoDevolucion.query.count(), 0)
        self.assertEqual(models.BodegaInventarioEquipo.query.count(), 0)
        self.assertEqual(models.EquiposIP.query.count(), 1)
        self.assertEqual(db.session.get(models.Armado, 8).estado, 'finalizado')

    def test_solo_bodega_y_roles_autorizados(self):
        self.assertEqual(self.client.get('/armados/8/devolucion-bodega').status_code, 401)
        self.admin.rol = 'tecnico'
        db.session.commit()
        self.assertEqual(self.client.get('/armados/8/devolucion-bodega', headers=self.headers()).status_code, 403)
        self.admin.rol = 'inventario'
        db.session.commit()
        self.assertEqual(self.recibir().status_code, 200)

    def test_no_aplica_y_pendientes_no_se_acreditan_como_stock(self):
        self.equipo.estado_registro = 'no_aplica'
        db.session.commit()
        self.assertEqual(self.recibir(condiciones={}).status_code, 200)
        self.assertEqual(models.BodegaInventarioEquipo.query.count(), 0)
        self.assertEqual(models.BodegaMaterialDevuelto.query.count(), 1)

    def test_equipo_sin_serie_en_bulto_se_recibe_por_cantidad_sin_inventar_serie(self):
        self.equipo.numero_serie = None
        db.session.commit()
        self.assertEqual(self.recibir(condiciones={}).status_code, 200)
        self.assertEqual(models.BodegaInventarioEquipo.query.count(), 0)
        self.assertEqual(models.BodegaMaterialDevuelto.query.count(), 2)

    def test_devuelto_se_oculta_del_mobile_y_aparece_en_historial_web(self):
        self.assertEqual(self.recibir().status_code, 200)
        self.assertEqual(self.client.get('/armados/').get_json(), [])
        registros = self.client.get('/armados/?incluir_devueltos=1').get_json()
        self.assertEqual(len(registros), 1)
        self.assertEqual(registros[0]['total_cajas'], 0)
        self.assertEqual(registros[0]['total_cajas_originales'], 2)
        self.assertEqual(registros[0]['estado'], 'devuelto_bodega')
        self.assertIsNotNone(registros[0]['devolucion'])

    def test_devuelto_no_se_reactiva_no_se_borra_ni_admite_guardados_mobile_tardios(self):
        self.assertEqual(self.recibir().status_code, 200)
        for method, url, data in [
            ('put', '/armados/8', {'estado': 'finalizado'}), ('delete', '/armados/8', {}),
            ('put', '/armados/8/materiales', [{'nombre': 'Cable', 'cantidad': 30}]),
            ('post', '/armados/guias-salida', {'armado_id': 8, 'cajas': ['Caja 1']}),
            ('post', '/equipos/', {'armado_id': 8, 'centro_id': 2, 'nombre': 'Router', 'numero_serie': 'SERIE-101'}),
            ('post', '/equipos/', {'centro_id': 2, 'nombre': 'Router', 'numero_serie': 'SERIE-101'}),
        ]:
            respuesta = getattr(self.client, method)(url, headers=self.headers(), json=data)
            self.assertEqual(respuesta.status_code, 409, (url, respuesta.get_json()))

    def test_materiales_quedan_consultables_separados_del_inventario_de_equipos(self):
        self.recibir()
        respuesta = self.client.get('/armados/materiales-devueltos', headers=self.headers())
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.get_json()[0]['cantidad'], 30)
        self.assertEqual(respuesta.get_json()[0]['armado_id'], 8)

    def test_sin_guia_o_armado_no_finalizado_no_admite_devolver(self):
        self.armado.estado = 'en_proceso'
        db.session.commit()
        self.assertEqual(self.recibir().status_code, 409)
        self.armado.estado = 'finalizado'
        db.session.delete(self.guia)
        db.session.commit()
        self.assertEqual(self.recibir().status_code, 409)

    def test_actividad_de_instalacion_no_cancelada_bloquea(self):
        db.session.add_all([models.Actividad(id_actividad=1, centro_id=2, estado='Pendiente', nombre_actividad='Instalacion'),
                           models.ArmadoActividadInstalacion(actividad_id=1, armado_id=8)])
        db.session.commit()
        self.assertEqual(self.recibir().status_code, 409)
        self.assertEqual(models.BodegaInventarioEquipo.query.count(), 0)

    def test_inventario_asignado_no_incluido_en_planilla_bloquea_en_lugar_de_perderlo(self):
        db.session.add(models.BodegaInventarioEquipo(numero_serie='SERIE-FALTANTE', codigo='C-FALTANTE', equipo_nombre='UPS',
            estado_asignacion='asignado_armado', observacion_asignacion='Armado 8 - Chidhuapi'))
        db.session.commit()
        self.assertEqual(self.recibir().status_code, 409)
        self.assertEqual(models.ArmadoDevolucion.query.count(), 0)

    def test_cambio_de_destino_se_bloquea_despues_de_recibir(self):
        self.recibir()
        respuesta = self.client.post('/armados/8/cambiar-destino', headers=self.headers(), json={
            'centro_origen_id': 2, 'centro_destino_id': 3, 'motivo': 'Intentar mover historial'})
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(self.armado.centro_id, 2)

    def test_estado_historico_no_se_puede_simular_con_edicion_generica(self):
        respuesta = self.client.put('/armados/8', headers=self.headers(), json={'estado': 'devuelto_bodega'})
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(self.armado.estado, 'finalizado')


if __name__ == '__main__':
    unittest.main()
