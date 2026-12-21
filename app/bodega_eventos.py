from flask import request


def registrar_cambios_bodega(blueprint, origen):
    """Invalidate the read-only dashboard after a successful write, never on GET."""
    @blueprint.after_request
    def notificar_cambio(respuesta):
        if request.method in {'POST', 'PUT', 'PATCH', 'DELETE'} and 200 <= respuesta.status_code < 300:
            # No equipment, personal data or credentials are broadcast.
            from .socketio_ext import emit_inventario_event
            emit_inventario_event('bodega_updated', {'origen': origen})
        return respuesta
