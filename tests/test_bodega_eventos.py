import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock

from flask import Blueprint, Flask


NS = '_bodega_eventos_tests'
package = types.ModuleType(NS)
package.__path__ = [str(Path(__file__).resolve().parents[1] / 'app')]
sys.modules[NS] = package
socket = types.ModuleType(NS + '.socketio_ext')
socket.emit_inventario_event = Mock()
sys.modules[socket.__name__] = socket
eventos = importlib.import_module(NS + '.bodega_eventos')


class BodegaEventosTest(unittest.TestCase):
    def setUp(self):
        socket.emit_inventario_event.reset_mock()
        app = Flask(__name__)
        blueprint = Blueprint('prueba', __name__)
        eventos.registrar_cambios_bodega(blueprint, 'retiros')

        @blueprint.route('/cambio/<int:codigo>', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'])
        def cambio(codigo):
            return {}, codigo

        app.register_blueprint(blueprint)
        self.client = app.test_client()

    def test_lecturas_y_errores_no_publican_cambios(self):
        for metodo, codigo in [('GET', 200), ('OPTIONS', 200), ('POST', 400), ('PUT', 403), ('DELETE', 500)]:
            self.client.open(f'/cambio/{codigo}', method=metodo)
        socket.emit_inventario_event.assert_not_called()

    def test_escrituras_exitosas_solo_emiten_invalidacion_sin_datos(self):
        for metodo in ['POST', 'PUT', 'PATCH', 'DELETE']:
            with self.subTest(metodo=metodo):
                socket.emit_inventario_event.reset_mock()
                response = self.client.open('/cambio/200', method=metodo)
                self.assertEqual(response.status_code, 200)
                socket.emit_inventario_event.assert_called_once_with('bodega_updated', {'origen': 'retiros'})
