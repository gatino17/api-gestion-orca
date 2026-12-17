import importlib
import unittest

import test_instalacion_manual as fixture

centros = importlib.import_module(fixture.NS + '.routes.centros_routes')


class ConsultaCentroFichaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.InstalacionManualTest.setUpClass.__func__(cls)
        cls.app.register_blueprint(centros.centros_blueprint, url_prefix='/api/centros')

    def setUp(self):
        fixture.InstalacionManualTest.setUp(self)

    def tearDown(self):
        fixture.InstalacionManualTest.tearDown(self)

    def comprobar(self, base, area):
        lista = self.client.get('/api/centros/?per_page=0').json['centros']
        listado = next(c for c in lista if c['id'] == 1)
        detalle = self.client.get('/api/consultas_centro/centro_historial/1')
        self.assertEqual(detalle.status_code, 200)
        ficha = detalle.json['centro']
        self.assertEqual(ficha['area'], area)
        self.assertEqual(ficha['area'], listado['area'])
        self.assertIs(ficha['base_tierra'], base)
        self.assertEqual(listado['base_tierra'] == 'S\u00ed', base)
        por_cliente = self.client.get('/api/consultas_centro/centros/1').json
        self.assertIs(next(c for c in por_cliente if c['id_centro'] == 1)['base_tierra'], base)

    def test_area_y_base_tierra_coinciden_con_centros(self):
        centro = fixture.db.session.get(fixture.models.Centro, 1)
        centro.nombre = 'Rupanco'
        centro.area = 'Puerto Montt'
        for base in (False, True):
            centro.base_tierra = base
            fixture.db.session.commit()
            self.comprobar(base, 'Puerto Montt')

    def test_cambios_guardados_en_centros_aparecen_en_la_consulta(self):
        for base, area in [(True, 'Melinka'), (False, 'Puerto Montt')]:
            response = self.client.put('/api/centros/1', json={'base_tierra': base, 'area': area})
            self.assertEqual(response.status_code, 200)
            self.comprobar(base, area)

    def test_area_no_registrada_no_se_sustituye_por_otro_dato(self):
        centro = fixture.db.session.get(fixture.models.Centro, 1)
        centro.base_tierra, centro.area = False, None
        fixture.db.session.commit()
        self.comprobar(False, None)


if __name__ == '__main__':
    unittest.main()
