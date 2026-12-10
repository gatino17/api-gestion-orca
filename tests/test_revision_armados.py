import unittest
from datetime import date
from unittest.mock import patch

import test_revision_disponibles as fixture
import test_revision_terrenos as terrenos_fixture


class RevisionArmadosTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.RevisionDisponiblesTest.setUpClass.__func__(cls)

    def setUp(self):
        terrenos_fixture.RevisionTerrenosTest.setUp(self)
        self.url = '/revision/armados-pendientes'
        models = fixture.models
        fixture.db.session.add_all([models.User(id=i, name=f'Tecnico {i}', email=f't{i}@example.test',
            password_hash='test', rol='tecnico') for i in [2, 3, 4]])
        for id_, estado in enumerate(['pendiente', 'en_proceso', 'prefinalizado', 'finalizado',
                                     'cancelado', 'anulado', ' EN_PROCESO '], 1):
            fixture.db.session.add(models.Armado(id_armado=id_, centro_id=1, tecnico_id=2,
                estado=estado, fecha_asignacion=date(2025, 1, id_)))
        fixture.db.session.commit()

    def datos(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.get_json())
        return {a['id_armado']: a for a in response.get_json()}

    def participacion(self, tecnico, fin=None):
        fixture.db.session.add(fixture.models.ArmadoParticipacion(armado_id=1, tecnico_id=tecnico,
            fecha_inicio=date(2025, 1, 1), fecha_fin=fin))

    def test_solo_armados_abiertos_sin_limitar_al_periodo(self):
        datos = self.datos()
        self.assertEqual(set(datos), {1, 2, 3, 7})
        self.assertEqual(datos[1]['fecha_asignacion'], '2025-01-01')
        self.assertEqual(datos[7]['estado'], 'en_proceso')

    def test_campos_minimos_sin_equipos_materiales_credenciales_ni_adjuntos(self):
        dato = self.datos()[1]
        self.assertEqual(set(dato), {'id_armado', 'centro', 'estado', 'fecha_asignacion', 'fecha_inicio', 'tecnicos'})
        self.assertEqual(dato['centro'], {'id': 1, 'nombre': 'Centro 1', 'cliente': 'Cliente de prueba'})
        self.assertEqual(dato['tecnicos'], [{'id': 2, 'nombre': 'Tecnico 2'}])
        self.assertIsNone(dato['fecha_inicio'])

    def test_todos_los_tecnicos_vigentes_sin_repetidos(self):
        self.participacion(2)
        self.participacion(3)
        self.participacion(3)
        self.participacion(4, date(2025, 1, 2))
        fixture.db.session.commit()
        self.assertEqual(self.datos()[1]['tecnicos'], [{'id': 2, 'nombre': 'Tecnico 2'}, {'id': 3, 'nombre': 'Tecnico 3'}])

    def test_participacion_vigente_reemplaza_al_tecnico_original_que_ya_no_trabaja(self):
        self.participacion(2, date(2025, 1, 2))
        self.participacion(3)
        fixture.db.session.commit()
        self.assertEqual(self.datos()[1]['tecnicos'], [{'id': 3, 'nombre': 'Tecnico 3'}])

    def test_departamento_energia_puede_consultar_necesidades_sin_exponer_otras_ordenes(self):
        fixture.db.session.get(fixture.models.User, 1).rol = 'departamento energia'
        fixture.db.session.commit()
        self.assertEqual(set(self.datos()), {1, 2, 3, 7})
        self.assertEqual(self.client.get('/revision/ordenes').get_json(), [])

    def test_solo_lectura_no_reserva_stock_ni_genera_eventos(self):
        with patch.object(fixture.routes, 'emit_inventario_event') as emitir:
            self.datos()
            emitir.assert_not_called()
        self.assertEqual(fixture.models.BodegaInventarioEquipo.query.count(), 3)
        self.assertEqual(fixture.models.RevisionEquipoEvento.query.count(), 0)
        self.assertFalse(any(d.disponible_bodega for d in self.detalles))
        self.assertEqual(self.client.post(self.url, json={}).status_code, 405)

    def test_requiere_sesion(self):
        self.client.environ_base.pop('HTTP_AUTHORIZATION')
        self.assertEqual(self.client.get(self.url).status_code, 401)


if __name__ == '__main__':
    unittest.main()
