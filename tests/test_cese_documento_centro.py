import importlib
import io
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import jwt
from PIL import Image
from pypdf import PdfWriter
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Query

import test_instalacion_manual as fixture

centros = importlib.import_module(fixture.NS + '.routes.centros_routes')
documentos = importlib.import_module(fixture.NS + '.cese_documentos')


class DocumentoCeseCentroTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.InstalacionManualTest.setUpClass.__func__(cls)
        cls.app.register_blueprint(centros.centros_blueprint, url_prefix='/api/centros')

    def setUp(self):
        fixture.InstalacionManualTest.setUp(self)
        fixture.db.session.add_all([fixture.models.User(id=i, name=rol, email=rol + '@example.test', password_hash='test', rol=rol)
                                   for i, rol in [(1, 'admin'), (2, 'tecnico')]])
        fixture.db.session.commit()
        self.headers = {'Authorization': 'Bearer ' + jwt.encode({'user_id': 1}, fixture.auth.SECRET_KEY, algorithm='HS256')}

    def tearDown(self):
        fixture.InstalacionManualTest.tearDown(self)

    def archivo(self, pdf=False):
        stream = io.BytesIO()
        if pdf:
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.write(stream)
        else:
            Image.new('RGB', (20, 15), 'blue').save(stream, format='PNG')
        stream.seek(0)
        return stream, 'respaldo.pdf' if pdf else 'respaldo.png'

    def actualizar(self, archivo=True, headers=None, centro=1, **extra):
        data = dict(nombre='Centro actualizado', estado='cese', fecha_cese='2026-12-15', fecha_termino='2026-12-15')
        data.update(extra)
        if archivo is False:
            return self.client.put(f'/api/centros/{centro}', json=data)
        return self.client.put(f'/api/centros/{centro}', data={
            'datos_centro': json.dumps(data), 'documento_cese': self.archivo() if archivo is True else archivo,
        }, headers=self.headers if headers is None else headers)

    def registro(self):
        return fixture.models.Cese.query.filter_by(centro_id=1).one()

    def ruta(self):
        return Path(self.folder.name, 'uploads', self.registro().documento_cese)

    def test_adjunta_en_el_cese_automatico_y_lo_comparte_con_historial_y_centros(self):
        self.assertEqual(self.actualizar(archivo=False).status_code, 200)
        id_cese = self.registro().id_cese
        self.assertEqual(self.actualizar(archivo=self.archivo(pdf=True)).status_code, 200)
        self.assertEqual(self.registro().id_cese, id_cese)
        self.assertTrue(self.ruta().exists())
        url = f'/api/filtro/documento/Ceses/{id_cese}'
        historial = self.client.get('/api/consultas_centro/centro_historial/1').json
        self.assertEqual(historial['historial']['ceses'][0]['documento'], url)
        lista = self.client.get('/api/centros/?per_page=0').json['centros']
        self.assertEqual(next(c for c in lista if c['id'] == 1)['cese_documento'], url)
        self.assertIsNone(next(c for c in lista if c['id'] == 2)['cese_documento'])
        connection = fixture.db.engine.raw_connection()
        connection.create_function('concat', -1, lambda *args: ''.join(str(arg) for arg in args if arg is not None))
        connection.close()
        with patch('builtins.print'):
            response = self.client.get('/api/actas/listar', base_url='https://orca.example:24306')
        self.assertEqual(response.status_code, 200)
        fila = next(c for c in response.json['actividades'] if c['id_centro'] == 1)
        self.assertEqual(fila['cese_documento'], url)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'application/pdf')
        response.close()

    def test_actas_reemplaza_el_mismo_documento_sin_duplicar_cese(self):
        self.actualizar()
        anterior, id_cese = self.ruta(), self.registro().id_cese
        response = self.client.post('/api/actas/ceses', data={'centro_id': '1', 'fecha_cese': '2026-12-15', 'documento_cese': self.archivo(pdf=True)}, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['id_cese'], id_cese)
        self.assertFalse(anterior.exists())
        self.assertTrue(self.ruta().exists())

    def test_acepta_pdf_desde_ambas_paginas_si_solo_esta_instalado_pypdf2(self):
        contenido = self.archivo(pdf=True)[0].getvalue()
        with patch.dict(sys.modules, {'pypdf': None}):
            response = self.actualizar(archivo=(io.BytesIO(contenido), 'respaldo.pdf'))
            self.assertEqual(response.status_code, 200)
            id_cese = self.registro().id_cese
            response = self.client.post('/api/actas/ceses', data={
                'centro_id': '1', 'fecha_cese': '2026-12-15',
                'documento_cese': (io.BytesIO(contenido), 'respaldo.pdf'),
            }, headers=self.headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.registro().id_cese, id_cese)
        self.assertEqual(self.ruta().read_bytes(), contenido)

    def test_si_faltan_lectores_informa_error_del_servidor_sin_cambiar_el_cese(self):
        self.actualizar()
        anterior = self.ruta()
        contenido = self.archivo(pdf=True)[0].getvalue()
        with patch.dict(sys.modules, {'pypdf': None, 'PyPDF2': None}), self.assertLogs(self.app.logger, level='ERROR'):
            response = self.actualizar(archivo=(io.BytesIO(contenido), 'respaldo.pdf'), nombre='No guardar')
            self.assertEqual(response.status_code, 503)
            self.assertIn('servidor', response.json['message'])
            response = self.client.post('/api/actas/ceses', data={
                'centro_id': '1', 'fecha_cese': '2026-12-15',
                'documento_cese': (io.BytesIO(contenido), 'respaldo.pdf'),
            }, headers=self.headers)
            self.assertEqual(response.status_code, 503)
            self.assertIn('servidor', response.json['error'])
        self.assertEqual(self.ruta(), anterior)
        self.assertTrue(anterior.exists())
        self.assertEqual(len(list(anterior.parent.iterdir())), 1)
        self.assertEqual(fixture.db.session.get(fixture.models.Centro, 1).nombre, 'Centro actualizado')

    def test_lector_alternativo_tambien_rechaza_pdf_invalido(self):
        with patch.dict(sys.modules, {'pypdf': None}), self.assertLogs(self.app.logger, level='WARNING'):
            response = self.actualizar(archivo=(io.BytesIO(b'%PDF-1.4\nno es un PDF'), 'falso.pdf'))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(fixture.models.Cese.query.count(), 0)

    def test_pdf_con_contrasena_sigue_rechazado(self):
        for alternativo in (False, True):
            stream = io.BytesIO()
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.encrypt('clave-de-prueba')
            writer.write(stream)
            stream.seek(0)
            with patch.dict(sys.modules, {'pypdf': None} if alternativo else {}):
                response = self.actualizar(archivo=(stream, 'protegido.pdf'))
            self.assertEqual(response.status_code, 400)
        self.assertEqual(fixture.models.Cese.query.count(), 0)

    def test_estado_y_fecha_y_documento_se_guardan_juntos_con_tipos_json(self):
        response = self.actualizar(base_tierra=False, respaldo_adicional=True, cantidad_radares=3, valor_contrato=125.5)
        self.assertEqual(response.status_code, 200)
        centro = fixture.db.session.get(fixture.models.Centro, 1)
        self.assertEqual(centro.estado, 'cese')
        self.assertEqual(centro.fecha_termino, date(2026, 12, 15))
        self.assertFalse(centro.base_tierra)
        self.assertTrue(centro.respaldo_adicional)
        self.assertEqual(centro.cantidad_radares, 3)

    def test_editar_sin_nuevo_archivo_conserva_documento_y_actualiza_fecha(self):
        self.actualizar()
        anterior = self.ruta()
        self.assertEqual(self.actualizar(archivo=False, fecha_cese='2026-12-16', fecha_termino='2026-12-16').status_code, 200)
        self.assertEqual(self.ruta(), anterior)
        self.assertTrue(anterior.exists())
        self.assertEqual(self.registro().fecha_cese, date(2026, 12, 16))

    def test_rechaza_archivos_invalidos_y_no_modifica_centro(self):
        for archivo in [(io.BytesIO(b'x'), 'script.html'), (io.BytesIO(b'no imagen'), 'falso.png'), (io.BytesIO(b'no pdf'), 'falso.pdf'), (io.BytesIO(b''), 'vacio.png')]:
            self.assertEqual(self.actualizar(archivo=archivo).status_code, 400)
            self.assertEqual(fixture.db.session.get(fixture.models.Centro, 1).nombre, 'Centro 1')
            self.assertEqual(fixture.models.Cese.query.count(), 0)
        with patch.object(documentos, 'MAX_DOCUMENTO_CESE', 1):
            self.assertEqual(self.actualizar().status_code, 400)

    def test_rechaza_adjunto_sin_cese_o_sin_fecha_valida(self):
        self.assertEqual(self.actualizar(estado='activo').status_code, 400)
        self.assertEqual(self.actualizar(fecha_cese=None, fecha_termino=None).status_code, 400)
        self.assertEqual(self.actualizar(centro=999).status_code, 404)
        self.assertEqual(fixture.models.Cese.query.count(), 0)

    def test_permisos_para_adjuntar_desde_ambas_paginas(self):
        self.assertEqual(self.actualizar(headers={}).status_code, 401)
        tecnico = {'Authorization': 'Bearer ' + jwt.encode({'user_id': 2}, fixture.auth.SECRET_KEY, algorithm='HS256')}
        self.assertEqual(self.actualizar(headers=tecnico).status_code, 403)
        fixture.db.session.get(fixture.models.User, 2).rol = 'documental'
        rol = fixture.models.Role(nombre='documental')
        fixture.db.session.add(rol)
        fixture.db.session.flush()
        pagina = fixture.models.RolePage(role_id=rol.id_role, page_key='registrosdocumentos')
        fixture.db.session.add(pagina)
        fixture.db.session.commit()
        self.assertEqual(self.actualizar(headers=tecnico).status_code, 403)
        response = self.client.post('/api/actas/ceses', data={'centro_id': '1', 'fecha_cese': '2026-12-15', 'documento_cese': self.archivo()}, headers=tecnico)
        self.assertEqual(response.status_code, 201)
        pagina.page_key = 'centros'
        fixture.db.session.commit()
        self.assertEqual(self.actualizar(headers=tecnico).status_code, 200)

    def test_centro_reactivado_no_muestra_respaldo_del_cese_anterior_como_actual(self):
        self.actualizar()
        self.actualizar(archivo=False, estado='activo')
        listado = self.client.get('/api/centros/?per_page=0').json['centros']
        self.assertIsNone(next(c for c in listado if c['id'] == 1)['cese_documento'])
        self.assertTrue(self.ruta().exists())

    def test_error_bd_conserva_anterior_y_limpia_archivo_nuevo(self):
        self.actualizar()
        original = self.ruta()
        with patch.object(fixture.db.session, 'commit', side_effect=RuntimeError('Fallo controlado')):
            self.assertEqual(self.actualizar(nombre='No guardar').status_code, 500)
        self.assertEqual(self.ruta(), original)
        self.assertTrue(original.exists())
        self.assertEqual(len(list(original.parent.iterdir())), 1)
        self.assertEqual(fixture.db.session.get(fixture.models.Centro, 1).nombre, 'Centro actualizado')

    def test_error_sincronizacion_no_deja_centro_o_adjunto_guardado_parcialmente(self):
        with patch.object(centros, '_sincronizar_instalacion', side_effect=RuntimeError('Fallo controlado')):
            self.assertEqual(self.actualizar(fecha_instalacion='2026-12-01').status_code, 500)
        self.assertEqual(fixture.db.session.get(fixture.models.Centro, 1).nombre, 'Centro 1')
        self.assertEqual(fixture.models.Cese.query.count(), 0)
        self.assertEqual(list(Path(self.folder.name, 'uploads', 'ceses_docs').iterdir()), [])

    def test_bloqueo_postgresql_no_incluye_outer_joins(self):
        original, consultas = Query.first, []
        def ejecutar(query):
            sql = str(query.statement.compile(dialect=postgresql.dialect()))
            if 'FOR UPDATE' in sql:
                consultas.append(sql)
            return original(query)
        with patch.object(Query, 'first', ejecutar):
            self.assertEqual(self.actualizar().status_code, 200)
        self.assertEqual(len(consultas), 1)
        self.assertIn('FOR UPDATE OF centros', consultas[0])
        self.assertNotIn('JOIN', consultas[0])


if __name__ == '__main__':
    unittest.main()
