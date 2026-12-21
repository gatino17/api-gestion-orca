from datetime import datetime, timezone

import pytz

from .permisos_schema import _ensure_columnas


CANCELADOS = {'cancelado', 'cancelada', 'anulado', 'anulada'}


def _cancelado(estado):
    return str(estado or '').strip().lower() in CANCELADOS


def registrar_cancelacion(actividad, estado_anterior=None, ahora=None):
    if _cancelado(actividad.estado):
        # Editing an already cancelled activity must not restart its day in Home.
        if not _cancelado(estado_anterior):
            instante = ahora or datetime.now(timezone.utc)
            if instante.tzinfo is None:
                instante = instante.replace(tzinfo=timezone.utc)
            actividad.fecha_cancelacion = instante.astimezone(timezone.utc).replace(tzinfo=None)
    else:
        actividad.fecha_cancelacion = None


def fechas_cancelacion(actividad):
    instante = getattr(actividad, 'fecha_cancelacion', None)
    if not instante:
        return {'fecha_cancelacion': None, 'fecha_cancelacion_chile': None}
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=timezone.utc)
    return {
        'fecha_cancelacion': instante.astimezone(timezone.utc).isoformat(),
        'fecha_cancelacion_chile': instante.astimezone(pytz.timezone('America/Santiago')).date().isoformat(),
    }


def ensure_actividades_cancelacion_schema(engine):
    return _ensure_columnas(engine, (('fecha_cancelacion', 'TIMESTAMP'),), 'actividades')
