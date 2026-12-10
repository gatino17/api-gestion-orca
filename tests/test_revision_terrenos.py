import unittest
from datetime import date
from unittest.mock import patch

import test_revision_disponibles as fixture


class RevisionTerrenosTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.RevisionDisponiblesTest.setUpClass.__func__(cls)

    def setUp(self):
        fixture.RevisionDisponiblesTest.setUp(self)
        self.addCleanup(fixture.RevisionDisponiblesTest.tearDown, self)
        models, db = fixture.models, fixture.db
        db.session.add(models.Cliente(id_cliente=1, nombre='Cliente de prueba'))
        razon = models.RazonSocial(cliente_id=1, razon_social='Razon de prueba')
        razon.id_razon_social = 1
        db.session.add(razon)
        db.session.add_all([models.Centro(id_centro=i, nombre=f'Centro {i}', cliente_id=1, razon_social_id=1) for i in [1, 2]])
        for id_, tipo, estado in [(1, 'terreno', 'pendiente'), (2, 'terreno', 'en_proceso'),
                                  (3, 'terreno', 'resuelto'), (4, 'remoto', 'pendiente'),
                                  (5, 'terreno', 'finalizado'), (6, ' TERRENO ', ' En seguimiento ')]:
            db.session.add(models.Soporte(id_soporte=id_, centro_id=1, tipo=tipo, estado=estado,
                problema=f'Problema {id_}', sugerencia='Revisar alimentacion', fecha_soporte=date(2025, 1, id_),
                prioridad='alta', case_code=f'ORC-{id_}', creado_por_nombre='No exponer creador'))
        self.tecnicos = [models.Encargado(id_encargado=i, nombre_encargado=f'Tecnico {i}') for i in [1, 2, 3]]
        db.session.add_all(self.tecnicos)
        db.session.commit()
        self.url = '/revision/terrenos-pendientes'

    def actividad(self, id_, soporte=1, centro=1, estado='Pendiente', fecha=date(2026, 12, 15), **kwargs):
        actividad = fixture.models.Actividad(id_actividad=id_, nombre_actividad='Visita de mantencion',
            soporte_id=soporte, centro_id=centro, estado=estado, fecha_inicio=fecha, area='Mantencion', **kwargs)
        fixture.db.session.add(actividad)
        return actividad

    def datos(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.get_json())
        return {caso['id_soporte']: caso for caso in response.get_json()}

    def test_solo_terrenos_pendientes_o_en_seguimiento_sin_limitar_al_mes(self):
        casos = self.datos()
        self.assertEqual(set(casos), {1, 2, 6})
        self.assertEqual(casos[1]['fecha_soporte'], '2025-01-01')
        self.assertEqual(casos[2]['estado'], 'en_proceso')
        self.assertEqual(casos[6]['estado'], 'en_proceso')

    def test_devuelve_solo_el_contexto_necesario_sin_creador_solucion_ni_equipos(self):
        caso = self.datos()[1]
        self.assertEqual(set(caso), {'id_soporte', 'case_code', 'centro', 'problema', 'sugerencia', 'prioridad', 'estado', 'fecha_soporte', 'actividades', 'responsabilidad_falla'})
        self.assertEqual(caso['centro'], {'id': 1, 'nombre': 'Centro 1', 'cliente': 'Cliente de prueba'})
        self.assertEqual(caso['sugerencia'], 'Revisar alimentacion')

    def test_responsabilidad_proviene_del_soporte_y_no_del_cliente_del_centro(self):
        soporte = fixture.db.session.get(fixture.models.Soporte, 1)
        for responsabilidad in ['cliente', 'orca', 'terceros', 'por_determinar']:
            soporte.responsabilidad_falla = responsabilidad
            fixture.db.session.commit()
            self.assertEqual(self.datos()[1]['responsabilidad_falla'], responsabilidad)

    def test_responsabilidad_sin_dato_se_muestra_por_determinar(self):
        soporte = fixture.db.session.get(fixture.models.Soporte, 1)
        soporte.responsabilidad_falla = ''
        fixture.db.session.commit()
        self.assertEqual(self.datos()[1]['responsabilidad_falla'], 'por_determinar')

    def test_vinculo_explicito_no_confunde_dos_soportes_del_mismo_centro(self):
        self.actividad(10, soporte=1)
        self.actividad(11, soporte=None)
        self.actividad(12, soporte=2)
        fixture.db.session.commit()
        casos = self.datos()
        self.assertEqual([a['id_actividad'] for a in casos[1]['actividades']], [10])
        self.assertEqual([a['id_actividad'] for a in casos[2]['actividades']], [12])
        self.assertEqual(casos[6]['actividades'], [])

    def test_ignora_actividades_canceladas_finalizadas_o_de_otro_centro(self):
        self.actividad(10, centro=2)
        self.actividad(11, estado='Cancelado')
        self.actividad(12, estado='Finalizado')
        self.actividad(13)
        fixture.db.session.commit()
        self.assertEqual([a['id_actividad'] for a in self.datos()[1]['actividades']], [13])

    def test_muestra_todos_los_tecnicos_sin_repetir_principal_o_ayudante(self):
        actividad = self.actividad(10, tecnico_encargado=1, tecnico_ayudante=2)
        actividad.encargados = self.tecnicos
        fixture.db.session.commit()
        actividad = self.datos()[1]['actividades'][0]
        self.assertEqual(actividad['fecha_inicio'], '2026-12-15')
        self.assertEqual(actividad['tecnicos'], [{'id': i, 'nombre': f'Tecnico {i}'} for i in [1, 2, 3]])

    def test_no_inventa_tecnico_ni_fecha_ante_datos_incompletos(self):
        self.actividad(10, fecha=None)
        fixture.db.session.commit()
        actividad = self.datos()[1]['actividades'][0]
        self.assertIsNone(actividad['fecha_inicio'])
        self.assertEqual(actividad['tecnicos'], [])

    def test_consulta_no_modifica_stock_soportes_ni_eventos(self):
        before = [(d.id_revision_detalle, d.disponible_bodega) for d in self.detalles]
        with patch.object(fixture.routes, 'emit_inventario_event') as emitir:
            self.datos()
            emitir.assert_not_called()
        self.assertEqual(before, [(d.id_revision_detalle, d.disponible_bodega) for d in self.detalles])
        self.assertEqual(fixture.models.Soporte.query.count(), 6)
        self.assertEqual(fixture.models.RevisionEquipoEvento.query.count(), 0)
        self.assertEqual(fixture.models.BodegaInventarioEquipo.query.count(), 3)

    def test_bandeja_compartida_no_expone_inventario_de_otro_departamento(self):
        fixture.models.User.query.first().rol = 'departamento energia'
        fixture.db.session.commit()
        self.assertEqual(set(self.datos()), {1, 2, 6})
        self.assertEqual(self.client.get('/revision/ordenes').get_json(), [])

    def test_requiere_sesion_y_no_admite_guardar_desde_esta_consulta(self):
        self.assertEqual(self.client.post(self.url, json={}).status_code, 405)
        self.client.environ_base.pop('HTTP_AUTHORIZATION')
        self.assertEqual(self.client.get(self.url).status_code, 401)


if __name__ == '__main__':
    unittest.main()
