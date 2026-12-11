import hashlib

from flask import g, has_request_context
from sqlalchemy import text

from .database import db
from .models import ReservaEquipoTrabajo


def normalizar_serie(serie):
    valor = str(serie or '').strip().lower()
    return valor if valor not in ('', '-', 'sin serie', 's/n', 'no aplica') else None


def reservas_activas():
    # One query per request, even when serializing the full inventory or review list.
    if has_request_context() and hasattr(g, 'reservas_equipos_activas'):
        return g.reservas_equipos_activas
    rows = ReservaEquipoTrabajo.query.filter_by(estado='reservado').all()
    mapa = {}
    for reserva in rows:
        for clave, valor in [('detalle', reserva.revision_detalle_id), ('bodega', reserva.bodega_equipo_id),
                             ('retiro', reserva.retiro_equipo_id), ('serie', reserva.serie_normalizada)]:
            if valor is not None:
                mapa[(clave, valor)] = reserva
    if has_request_context():
        g.reservas_equipos_activas = mapa
    return mapa


def invalidar_reservas():
    if has_request_context():
        g.pop('reservas_equipos_activas', None)


def bloquear_serie_reserva(serie):
    serie = normalizar_serie(serie)
    if serie and db.session.get_bind().dialect.name == 'postgresql':
        clave = int.from_bytes(hashlib.sha256(('serie-equipo:' + serie).encode()).digest()[:8], 'big', signed=True)
        db.session.execute(text("SET LOCAL lock_timeout = '5s'"))
        db.session.execute(text('SELECT pg_advisory_xact_lock(:clave)'), {'clave': clave})
    invalidar_reservas()


def reserva_activa(bodega_id=None, retiro_id=None, serie=None, detalle_id=None):
    mapa = reservas_activas()
    return next((mapa[(clave, valor)] for clave, valor in [
        ('detalle', detalle_id), ('bodega', bodega_id), ('retiro', retiro_id),
        ('serie', normalizar_serie(serie))] if valor is not None and (clave, valor) in mapa), None)


def serializar_reserva(reserva):
    if not reserva:
        return None
    from .equipo_revision_trazabilidad import tecnicos_reserva
    from .models import RevisionEquipoDetalle
    detalle = db.session.get(RevisionEquipoDetalle, reserva.revision_detalle_id) if reserva.revision_detalle_id else None
    def iso(fecha):
        return fecha.isoformat() + 'Z' if fecha else None
    return {
        'id_reserva': reserva.id_reserva, 'estado': reserva.estado,
        'tipo': reserva.tipo, 'destino_id': reserva.destino_numero,
        'centro': reserva.centro_nombre, 'cliente': reserva.cliente_nombre,
        'etiqueta': f"{'Armado' if reserva.tipo == 'armado' else 'Mantencion / Soporte'} #{reserva.destino_numero}",
        'creado_por': reserva.creado_por_nombre, 'fecha_reserva': iso(reserva.fecha_reserva),
        'fecha_cancelacion': iso(reserva.fecha_cancelacion), 'motivo_cancelacion': reserva.motivo_cancelacion,
        'entregado_bodega': bool(detalle.disponible_bodega) if detalle else False,
        'ip_configurada': detalle.ip_configurada if detalle else None,
        'tecnicos': tecnicos_reserva(reserva) if reserva.estado == 'reservado' else [],
        'equipo_aplicado_id': reserva.equipo_aplicado_id, 'fecha_aplicacion': iso(reserva.fecha_aplicacion),
    }
