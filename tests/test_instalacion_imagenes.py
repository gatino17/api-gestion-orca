import importlib
import io
import unittest
from pathlib import Path
from unittest.mock import patch

import jwt
from PIL import Image
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Query

import test_instalacion_manual as fixture


class ImagenesInstalacionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.InstalacionManualTest.setUpClass.__func__(cls)
        cls.app.config['SECRET_KEY'] = 'imagenes-isolated-test-secret-key-32'
        cls.modulo = importlib.import_module(fixture.NS + '.instalacion_imagenes')

    def setUp(self):
        fixture.InstalacionManualTest.setUp(self)
        self.root = Path(self.folder.name, 'imagenes')
        self.app.config['INSTALACION_IMAGENES_UPLOAD_FOLDER'] = str(self.root)
        fixture.db.session.add_all([
            fixture.models.User(id=i, name=rol, email=rol + '@example.test', password_hash='test', rol=rol)
            for i, rol in [(1, 'admin'), (2, 'tecnico'), (3, 'sin_acceso')]
        ])
        fixture.db.session.commit()

    def tearDown(self):
        fixture.InstalacionManualTest.tearDown(self)

    def headers(self, user=1):
        return {'Authorization': 'Bearer ' + jwt.encode({'user_id': user}, fixture.auth.SECRET_KEY, algorithm='HS256')}

    def url(self, centro=1):
        return f'/api/instalaciones/centros/{centro}/imagenes-georreferenciales'

    def imagen(self, nombre='referencia.png'):
        archivo = io.BytesIO()
        Image.new('RGB', (32, 24), 'blue').save(archivo, format='PNG')
        archivo.seek(0)
        return archivo, nombre

    def guardar(self, data, centro=1, user=1):
        return self.client.put(self.url(centro), data=data, headers=self.headers(user))

    def test_guarda_dos_imagenes_y_las_expone_en_historial_del_centro(self):
        response = self.guardar({'imagen_1': self.imagen(), 'imagen_2': self.imagen('ponton.png')})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([i['posicion'] for i in response.json], [1, 2])
        historial = self.client.get('/api/consultas_centro/centro_historial/1').json
        self.assertEqual(historial['imagenes_georreferenciales'], response.json)
        self.assertEqual(self.client.get(self.url(2), headers=self.headers()).json, [])
        self.assertEqual(fixture.models.InstalacionNueva.query.count(), 0)
        archivo = self.client.get(response.json[0]['url'], headers=self.headers(2))
        self.assertEqual(archivo.status_code, 200)
        self.assertEqual(archivo.mimetype, 'image/jpeg')
        self.assertEqual(archivo.headers['Cache-Control'], 'private, no-store')
        with Image.open(io.BytesIO(archivo.data)) as imagen:
            self.assertEqual(imagen.size, (32, 24))
        archivo.close()

    def test_guardado_bloquea_solo_el_centro_sin_outer_joins_en_postgresql(self):
        consultas_bloqueadas = []
        first_original = Query.first

        def ejecutar(query):
            sql = str(query.statement.compile(dialect=postgresql.dialect()))
            if 'FOR UPDATE' in sql:
                consultas_bloqueadas.append(sql)
            return first_original(query)

        with patch.object(Query, 'first', ejecutar):
            response = self.guardar({'imagen_1': self.imagen()})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(consultas_bloqueadas), 1)
        sql = consultas_bloqueadas[0]
        self.assertIn('FOR UPDATE OF centros', sql)
        self.assertNotIn('JOIN', sql)
        self.assertIn('SELECT centros.id_centro', sql)

    def test_permisos_y_aislamiento_entre_centros(self):
        self.assertEqual(self.client.get(self.url()).status_code, 401)
        invalido = jwt.encode({'user_id': 1}, self.app.config['SECRET_KEY'], algorithm='HS256')
        self.assertEqual(self.client.get(self.url(), headers={'Authorization': 'Bearer ' + invalido}).status_code, 401)
        expirado = jwt.encode({'user_id': 1, 'exp': 1}, fixture.auth.SECRET_KEY, algorithm='HS256')
        self.assertEqual(self.client.get(self.url(), headers={'Authorization': 'Bearer ' + expirado}).status_code, 401)
        self.assertEqual(self.client.get(self.url(), headers=self.headers(999)).status_code, 401)
        self.assertEqual(self.client.get(self.url(), headers=self.headers(3)).status_code, 403)
        self.assertEqual(self.guardar({'imagen_1': self.imagen()}, user=2).status_code, 403)
        registro = self.guardar({'imagen_1': self.imagen()}).json[0]
        self.assertEqual(self.client.get(registro['url']).status_code, 401)
        otra = self.url(2) + '/' + str(registro['id_imagen'])
        self.assertEqual(self.client.get(otra, headers=self.headers()).status_code, 404)
        self.assertEqual(self.guardar({'imagen_1': self.imagen()}, centro=999).status_code, 404)

    def test_respeta_permisos_configurados_en_roles_personalizados(self):
        rol = fixture.models.Role(nombre='sin_acceso')
        fixture.db.session.add(rol)
        fixture.db.session.flush()
        permiso = fixture.models.RolePage(role_id=rol.id_role, page_key='consulta_centro')
        fixture.db.session.add(permiso)
        fixture.db.session.commit()
        self.assertEqual(self.client.get(self.url(), headers=self.headers(3)).status_code, 200)
        self.assertEqual(self.guardar({'imagen_1': self.imagen()}, user=3).status_code, 403)
        permiso.page_key = 'registrosdocumentos'
        fixture.db.session.commit()
        self.assertEqual(self.guardar({'imagen_1': self.imagen()}, user=3).status_code, 200)

    def test_reemplaza_una_y_elimina_otra_sin_duplicar(self):
        self.guardar({'imagen_1': self.imagen(), 'imagen_2': self.imagen()})
        anteriores = {p.name for p in self.root.iterdir()}
        response = self.guardar({'imagen_1': self.imagen('actualizada.png'), 'eliminar_2': '1'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json), 1)
        self.assertEqual(response.json[0]['nombre'], 'actualizada.png')
        self.assertEqual(len(list(self.root.iterdir())), 1)
        self.assertFalse(anteriores.intersection(p.name for p in self.root.iterdir()))

    def test_rechaza_tercera_imagen_y_archivos_invalidos_sin_guardar_parcialmente(self):
        for data in [
            {'imagen_3': self.imagen()},
            {'imagen_1': self.imagen(), 'imagen_2': (io.BytesIO(b'no es imagen'), 'falsa.png')},
            {'imagen_1': (io.BytesIO(b'%PDF-1.4'), 'archivo.pdf')},
            {'imagen_1': self.imagen(), 'eliminar_1': '1'},
            {'imagen_1': (io.BytesIO(b'x' * (5 * 1024 * 1024 + 1)), 'grande.jpg')},
        ]:
            with self.subTest(campos=list(data)):
                self.assertEqual(self.guardar(data).status_code, 400)
                self.assertEqual(fixture.models.CentroImagenGeorreferencial.query.count(), 0)
                self.assertFalse(self.root.exists())

    def test_error_bd_conserva_las_anteriores_y_limpia_archivos_nuevos(self):
        original = self.guardar({'imagen_1': self.imagen()}).json
        archivos = {p.name for p in self.root.iterdir()}
        with patch.object(fixture.db.session, 'commit', side_effect=RuntimeError('Fallo controlado')):
            self.assertEqual(self.guardar({'imagen_1': self.imagen(), 'imagen_2': self.imagen()}).status_code, 500)
        self.assertEqual(self.client.get(self.url(), headers=self.headers()).json, original)
        self.assertEqual({p.name for p in self.root.iterdir()}, archivos)

    def test_archivo_faltante_no_borra_el_registro(self):
        registro = self.guardar({'imagen_1': self.imagen()}).json[0]
        next(self.root.iterdir()).unlink()
        response = self.client.get(registro['url'], headers=self.headers())
        self.assertEqual(response.status_code, 404)
        self.assertIn('servidor', response.json['error'])
        self.assertEqual(fixture.models.CentroImagenGeorreferencial.query.count(), 1)


if __name__ == '__main__':
    unittest.main()
