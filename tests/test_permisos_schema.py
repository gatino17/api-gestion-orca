import importlib
import sys
import types
import unittest
from pathlib import Path

from sqlalchemy import create_engine, inspect, text


NAMESPACE = '_permisos_schema_tests_app'
package = types.ModuleType(NAMESPACE)
package.__path__ = [str(Path(__file__).resolve().parents[1] / 'app')]
sys.modules[NAMESPACE] = package
schema = importlib.import_module(NAMESPACE + '.permisos_schema')


class PermisosConexionSchemaTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')

    def tearDown(self):
        self.engine.dispose()

    def anterior(self):
        with self.engine.begin() as connection:
            connection.execute(text('CREATE TABLE permisos_trabajo (id_permiso_trabajo INTEGER PRIMARY KEY, descripcion_trabajo TEXT)'))
            connection.execute(text("INSERT INTO permisos_trabajo VALUES (1, 'Permiso anterior')"))

    def test_agrega_columnas_sin_modificar_permisos_anteriores(self):
        self.anterior()
        self.assertEqual(schema.ensure_permisos_conexion_schema(self.engine), ['boca_conexion_numero', 'boca_conexion_nombre'])
        with self.engine.connect() as connection:
            row = connection.execute(text('SELECT descripcion_trabajo, boca_conexion_numero, boca_conexion_nombre FROM permisos_trabajo')).one()
        self.assertEqual(tuple(row), ('Permiso anterior', None, None))

    def test_repetir_la_migracion_no_duplica_columnas(self):
        self.anterior()
        schema.ensure_permisos_conexion_schema(self.engine)
        self.assertEqual(schema.ensure_permisos_conexion_schema(self.engine), [])
        self.assertEqual(len(inspect(self.engine).get_columns('permisos_trabajo')), 4)

    def test_completa_una_migracion_parcial(self):
        self.anterior()
        with self.engine.begin() as connection:
            connection.execute(text('ALTER TABLE permisos_trabajo ADD COLUMN boca_conexion_numero VARCHAR(20)'))
            connection.execute(text("UPDATE permisos_trabajo SET boca_conexion_numero = '01'"))
        self.assertEqual(schema.ensure_permisos_conexion_schema(self.engine), ['boca_conexion_nombre'])
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text('SELECT boca_conexion_numero FROM permisos_trabajo')).scalar(), '01')

    def test_informa_si_falta_la_tabla(self):
        with self.assertRaisesRegex(RuntimeError, 'No existe la tabla permisos_trabajo'):
            schema.ensure_permisos_conexion_schema(self.engine)

    def test_pendiente_agrega_columna_opcional_sin_cambiar_registros(self):
        self.anterior()
        self.assertEqual(schema.ensure_permisos_pendientes_schema(self.engine), ['trabajo_pendiente'])
        with self.engine.connect() as connection:
            row = connection.execute(text('SELECT descripcion_trabajo, trabajo_pendiente FROM permisos_trabajo')).one()
        self.assertEqual(tuple(row), ('Permiso anterior', None))

    def test_pendiente_idempotente_y_conserva_detalle(self):
        self.anterior()
        schema.ensure_permisos_pendientes_schema(self.engine)
        with self.engine.begin() as connection:
            connection.execute(text("UPDATE permisos_trabajo SET trabajo_pendiente = 'Cambiar cable'"))
        self.assertEqual(schema.ensure_permisos_pendientes_schema(self.engine), [])
        schema.ensure_permisos_conexion_schema(self.engine)
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text('SELECT trabajo_pendiente FROM permisos_trabajo')).scalar(), 'Cambiar cable')

    def test_pendiente_informa_si_falta_la_tabla(self):
        with self.assertRaisesRegex(RuntimeError, 'No existe la tabla permisos_trabajo'):
            schema.ensure_permisos_pendientes_schema(self.engine)

    def mantencion_anterior(self):
        with self.engine.begin() as connection:
            connection.execute(text('CREATE TABLE mantenciones_terreno (id_mantencion_terreno INTEGER PRIMARY KEY, descripcion_trabajo TEXT)'))
            connection.execute(text("INSERT INTO mantenciones_terreno VALUES (1, 'Informe anterior')"))

    def test_mantencion_agrega_tres_columnas_opcionales(self):
        self.mantencion_anterior()
        self.assertEqual(schema.ensure_mantenciones_campos_schema(self.engine), ['boca_conexion_numero', 'boca_conexion_nombre', 'trabajo_pendiente'])
        with self.engine.connect() as connection:
            row = connection.execute(text('SELECT descripcion_trabajo, boca_conexion_numero, boca_conexion_nombre, trabajo_pendiente FROM mantenciones_terreno')).one()
        self.assertEqual(tuple(row), ('Informe anterior', None, None, None))

    def test_mantencion_migracion_idempotente_preserva_datos(self):
        self.mantencion_anterior()
        schema.ensure_mantenciones_campos_schema(self.engine)
        with self.engine.begin() as connection:
            connection.execute(text("UPDATE mantenciones_terreno SET boca_conexion_numero='01', boca_conexion_nombre='Router', trabajo_pendiente='Cable'"))
        self.assertEqual(schema.ensure_mantenciones_campos_schema(self.engine), [])
        with self.engine.connect() as connection:
            row = connection.execute(text('SELECT boca_conexion_numero, boca_conexion_nombre, trabajo_pendiente FROM mantenciones_terreno')).one()
        self.assertEqual(tuple(row), ('01', 'Router', 'Cable'))

    def test_mantencion_completa_migracion_parcial_sin_tocar_permisos(self):
        self.anterior()
        self.mantencion_anterior()
        with self.engine.begin() as connection:
            connection.execute(text('ALTER TABLE mantenciones_terreno ADD COLUMN boca_conexion_numero VARCHAR(20)'))
        self.assertEqual(schema.ensure_mantenciones_campos_schema(self.engine), ['boca_conexion_nombre', 'trabajo_pendiente'])
        self.assertEqual(len(inspect(self.engine).get_columns('permisos_trabajo')), 2)

    def test_mantencion_informa_si_falta_la_tabla(self):
        with self.assertRaisesRegex(RuntimeError, 'No existe la tabla mantenciones_terreno'):
            schema.ensure_mantenciones_campos_schema(self.engine)
