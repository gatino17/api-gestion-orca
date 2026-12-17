import importlib
import unittest
from datetime import date

import test_instalacion_manual as fixture

centros = importlib.import_module(fixture.NS + '.routes.centros_routes')


class CentrosHistorialOperativoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.InstalacionManualTest.setUpClass.__func__(cls)
        cls.app.register_blueprint(centros.centros_blueprint, url_prefix='/api/centros')

    def setUp(self):
        fixture.InstalacionManualTest.setUp(self)

    def tearDown(self):
        fixture.InstalacionManualTest.tearDown(self)

    def listar(self, extra=''):
        response = self.client.get('/api/centros/?per_page=0&incluir_historial_operativo=1' + extra)
        self.assertEqual(response.status_code, 200)
        return {c['id']: c for c in response.json['centros']}

    def test_solo_agrega_historial_cuando_se_solicita(self):
        response = self.client.get('/api/centros/?per_page=0')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('fecha_primer_soporte', response.json['centros'][0])
        self.assertNotIn('fecha_cese', response.json['centros'][0])
        self.assertIsNone(self.listar()[1]['fecha_primer_soporte'])

    def test_primer_soporte_no_se_pierde_al_cambiar_la_instalacion(self):
        centro = fixture.db.session.get(fixture.models.Centro, 1)
        centro.fecha_instalacion = date(2026, 9, 5)
        centro.fecha_activacion = date(2026, 9, 7)
        fixture.db.session.add_all([
            fixture.models.Soporte(centro_id=c, problema='Prueba', tipo='remoto', fecha_soporte=d)
            for c, d in [(1, date(2026, 5, 1)), (1, date(2025, 2, 19)), (2, date(2026, 11, 1))]
        ])
        fixture.db.session.commit()
        data = self.listar()
        self.assertEqual(data[1]['fecha_primer_soporte'], 'Wed, 19 Feb 2025 00:00:00 GMT')
        self.assertEqual(data[2]['fecha_primer_soporte'], 'Sun, 01 Nov 2026 00:00:00 GMT')
        self.assertEqual(centro.fecha_instalacion, date(2026, 9, 5))
        self.assertEqual(fixture.models.Soporte.query.count(), 3)

    def test_historial_no_cambia_estado_ni_documentos_de_los_ceses(self):
        centro = fixture.db.session.get(fixture.models.Centro, 1)
        centro.estado, centro.fecha_termino = 'cese', date(2026, 10, 20)
        fixture.db.session.add(fixture.models.Cese(centro_id=1, fecha_cese=date(2026, 9, 15)))
        fixture.db.session.commit()
        data = self.listar()
        self.assertEqual(data[1]['estado'], 'cese')
        self.assertEqual(data[1]['fecha_cese'], '2026-10-20')
        self.assertEqual(centro.fecha_termino, date(2026, 10, 20))
        self.assertIsNone(data[1]['cese_documento'])

    def test_no_cambia_cese_sin_fecha_ni_cierra_reactivados(self):
        fixture.db.session.get(fixture.models.Centro, 1).estado = 'cese'
        fixture.db.session.get(fixture.models.Centro, 2).fecha_termino = date(2025, 9, 15)
        fixture.db.session.add(fixture.models.Cese(centro_id=2, fecha_cese=date(2025, 9, 15)))
        fixture.db.session.commit()
        data = self.listar()
        self.assertEqual(data[1]['estado'], 'cese')
        self.assertIsNone(data[1]['fecha_termino'])
        self.assertEqual(data[2]['estado'], 'activo')
        self.assertIsNone(data[2]['fecha_cese'])

    def test_costa_pucheguin_recupera_fecha_del_cese_sin_fecha_termino(self):
        centro = fixture.db.session.get(fixture.models.Centro, 1)
        centro.nombre = 'Costa Pucheguin'
        centro.estado = 'cese'
        centro.fecha_instalacion = date(2025, 6, 16)
        centro.fecha_termino = None
        fixture.db.session.add_all([
            fixture.models.Cese(centro_id=1, fecha_cese=date(2026, 8, 21)),
            fixture.models.Cese(centro_id=1, fecha_cese=date(2025, 1, 1)),
        ])
        fixture.db.session.commit()
        data = self.listar()
        self.assertEqual(data[1]['fecha_cese'], '2026-08-21')
        self.assertIsNone(centro.fecha_termino)


if __name__ == '__main__':
    unittest.main()
