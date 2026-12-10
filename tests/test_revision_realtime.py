import unittest
from unittest.mock import patch

import test_revision_disponibles as fixture


class RevisionRealtimeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.RevisionDisponiblesTest.setUpClass.__func__(cls)

    def setUp(self):
        fixture.RevisionDisponiblesTest.setUp(self)
        patcher = patch.object(fixture.routes, 'emit_inventario_event')
        self.emitir = patcher.start()
        self.addCleanup(patcher.stop)

    tearDown = fixture.RevisionDisponiblesTest.tearDown
    entregar = fixture.RevisionDisponiblesTest.entregar

    def evento(self, tipo):
        self.emitir.assert_called_once()
        nombre, payload = self.emitir.call_args.args
        self.assertEqual(nombre, 'revision_updated')
        self.assertEqual(payload['tipo'], tipo)
        self.assertEqual(payload['id_revision_orden'], self.orden.id_revision_orden)
        self.assertEqual(payload['areas'], ['pc'])
        self.assertEqual(set(payload), {'tipo', 'id_revision_orden', 'areas', 'ids_bodega_equipo', 'ids_retiro_equipo'})
        return payload

    def test_edicion_notifica_solo_despues_de_confirmar_transaccion(self):
        def comprobar(*args):
            fixture.db.session.expire_all()
            self.assertEqual(fixture.db.session.get(fixture.models.RevisionEquipoOrden, self.orden.id_revision_orden).observacion, 'Cambio confirmado')
        self.emitir.side_effect = comprobar
        response = self.client.put(f'/revision/ordenes/{self.orden.id_revision_orden}', json={'observacion': 'Cambio confirmado'})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.evento('orden_actualizada')

    def test_cambio_departamento_incluye_area_anterior_para_ambas_vistas(self):
        response = self.client.put(f'/revision/ordenes/{self.orden.id_revision_orden}', json={'area': 'energia'})
        self.assertEqual(response.status_code, 200)
        payload = self.emitir.call_args.args[1]
        self.assertEqual(payload['areas'], ['energia', 'pc'])

    def test_entrega_notifica_ids_sin_series_diagnosticos_ni_nombres(self):
        self.assertEqual(self.entregar().status_code, 200)
        payload = self.evento('equipos_entregados')
        self.assertEqual(set(payload['ids_bodega_equipo']), {d.bodega_equipo_id for d in self.detalles})

    def test_entrega_rechazada_no_notifica_cambios(self):
        self.assertEqual(self.entregar([999]).status_code, 400)
        self.emitir.assert_not_called()

    def test_error_de_transaccion_no_emite(self):
        with patch.object(fixture.db.session, 'commit', side_effect=RuntimeError('Prueba rollback')):
            response = self.client.put(f'/revision/ordenes/{self.orden.id_revision_orden}', json={'observacion': 'No persistir'})
        self.assertEqual(response.status_code, 500)
        self.emitir.assert_not_called()

    def test_avisa_a_otro_departamento_si_comparte_la_serie_aunque_no_haya_id_de_bodega(self):
        relacionada = fixture.models.RevisionEquipoOrden(area='energia', estado='en_revision')
        fixture.db.session.add(relacionada)
        fixture.db.session.flush()
        fixture.db.session.add(fixture.models.RevisionEquipoDetalle(revision_orden_id=relacionada.id_revision_orden,
            equipo_nombre='UPS', numero_serie=self.detalles[0].numero_serie))
        fixture.db.session.commit()
        response = self.client.put(f'/revision/ordenes/{self.orden.id_revision_orden}', json={
            'detalles': [{'id_revision_detalle': self.detalles[0].id_revision_detalle, 'numero_serie': 'SERIE-CORREGIDA'}]})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.emitir.call_args.args[1]['areas'], ['energia', 'pc'])

    def test_eliminacion_informa_datos_antes_de_borrar_los_detalles(self):
        self.orden.estado = 'pendiente'
        fixture.db.session.commit()
        response = self.client.delete(f'/revision/ordenes/{self.orden.id_revision_orden}')
        self.assertEqual(response.status_code, 200, response.get_json())
        self.evento('orden_eliminada')

    def test_creacion_informa_identificadores_del_equipo(self):
        nuevo = fixture.models.BodegaInventarioEquipo(numero_serie='NUEVO-REALTIME', codigo='002', equipo_nombre='UPS')
        fixture.db.session.add(nuevo)
        fixture.db.session.commit()
        response = self.client.post('/revision/ordenes', json={'area': 'energia', 'detalles': [
            {'bodega_equipo_id': nuevo.id_bodega_equipo, 'equipo_nombre': 'UPS'}]})
        self.assertEqual(response.status_code, 201, response.get_json())
        self.emitir.assert_called_once()
        payload = self.emitir.call_args.args[1]
        self.assertEqual(payload['areas'], ['energia'])
        self.assertEqual(payload['ids_bodega_equipo'], [nuevo.id_bodega_equipo])
        self.assertEqual(payload['tipo'], 'orden_creada')


if __name__ == '__main__':
    unittest.main()
