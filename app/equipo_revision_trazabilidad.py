from datetime import datetime
import hashlib
from ipaddress import IPv4Address

import jwt
from flask import current_app, request
from sqlalchemy import func, text

from .database import db
from .models import (Actividad, Armado, ArmadoParticipacion, BodegaInventarioEquipo, EquiposIP,
                     MantencionTerreno, RevisionEquipoDetalle, RevisionEquipoEvento, Soporte, User)


def normalizar_ip(value):
    value = str(value or '').strip()
    if not value:
        return None
    try:
        return str(IPv4Address(value))
    except ValueError:
        raise ValueError('Ingresa una direccion IPv4 valida o deja el campo vacio.')


def usuario_actual():
    token = request.headers.get('Authorization', '')
    try:
        payload = jwt.decode(token.removeprefix('Bearer '), current_app.config['SECRET_KEY'], algorithms=['HS256'])
        return db.session.get(User, int(payload.get('user_id') or payload.get('id') or payload.get('sub')))
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        return None


def detalle_serie(serie):
    serie = str(serie or '').strip().lower()
    if not serie:
        return None
    return RevisionEquipoDetalle.query.filter(func.lower(func.trim(RevisionEquipoDetalle.numero_serie)) == serie).order_by(
        RevisionEquipoDetalle.revision_orden_id.desc(), RevisionEquipoDetalle.id_revision_detalle.desc()).first()


def trabajo_reserva(reserva):
    destino = db.session.get(Armado, reserva.armado_id) if reserva.tipo == 'armado' and reserva.armado_id else (
        db.session.get(Soporte, reserva.soporte_id) if reserva.soporte_id else None)
    estados = {'pendiente', 'en_proceso', 'prefinalizado'} if reserva.tipo == 'armado' else {
        'pendiente', 'en_proceso', 'en proceso', 'en_seguimiento', 'en seguimiento'}
    if not destino or (destino.estado or '').strip().lower() not in estados or (
            reserva.tipo == 'mantencion' and (destino.tipo or '').strip().lower() != 'terreno'):
        return None
    return destino


def tecnicos_reserva(reserva):
    destino = trabajo_reserva(reserva)
    if not destino:
        return []
    ids = set()
    if reserva.tipo == 'armado':
        participaciones = ArmadoParticipacion.query.filter_by(armado_id=destino.id_armado, fecha_fin=None).all()
        ids.update(p.tecnico_id for p in participaciones)
        if not ids:
            ids.add(destino.tecnico_id)
    else:
        for actividad in Actividad.query.filter_by(soporte_id=destino.id_soporte, centro_id=destino.centro_id).all():
            if (actividad.estado or '').strip().lower() in {'cancelado', 'cancelada', 'anulado', 'anulada', 'finalizado', 'finalizada', 'cerrado', 'resuelto', 'terminado', 'completado'}:
                continue
            for encargado in [actividad.encargado_principal, actividad.encargado_ayudante, *(actividad.encargados or [])]:
                if encargado and encargado.user_id:
                    ids.add(encargado.user_id)
    return [{'id': user.id, 'nombre': user.name} for user in User.query.filter(User.id.in_(ids)).order_by(User.name).all()] if ids else []


def error_uso_reserva(reserva, centro_id, armado_id=None, mantencion_id=None):
    detalle = db.session.get(RevisionEquipoDetalle, reserva.revision_detalle_id) if reserva.revision_detalle_id else None
    bodega = db.session.get(BodegaInventarioEquipo, reserva.bodega_equipo_id) if reserva.bodega_equipo_id else None
    if not detalle or not detalle.disponible_bodega:
        return 'El equipo aun esta en el departamento de revision. Falta registrar su entrega a bodega.'
    if not bodega or bodega.estado_asignacion != 'asignado_tecnico':
        return 'Falta registrar la entrega del equipo reservado al tecnico.'
    destino = trabajo_reserva(reserva)
    if not destino or str(destino.centro_id) != str(centro_id):
        return 'La reserva corresponde a otro centro o el trabajo ya no esta abierto.'
    if reserva.tipo == 'armado':
        if str(armado_id or '') != str(reserva.armado_id):
            return 'El equipo solo puede registrarse en el armado reservado.'
    else:
        mantencion = db.session.get(MantencionTerreno, int(mantencion_id)) if str(mantencion_id or '').isdigit() else None
        actividad = db.session.get(Actividad, mantencion.actividad_id) if mantencion and mantencion.actividad_id else None
        if not mantencion or str(mantencion.centro_id) != str(centro_id) or not actividad or actividad.soporte_id != reserva.soporte_id or (
                actividad.estado or '').strip().lower() in {'cancelado', 'cancelada', 'anulado', 'anulada'}:
            return 'La mantencion debe estar vinculada a la actividad del soporte reservado.'
    usuario = usuario_actual()
    if not usuario or bodega.tecnico_asignado_id != usuario.id or usuario.id not in {t['id'] for t in tecnicos_reserva(reserva)}:
        return 'Solo el tecnico asignado al trabajo y a este equipo puede registrarlo.'
    if detalle_serie(reserva.serie_normalizada) != detalle or detalle.resultado != 'operativo':
        return 'El equipo tiene otra revision o ya no esta operativo.'
    return None


def ip_revision(serie):
    detalle = detalle_serie(serie)
    if detalle and detalle.orden.estado == 'cerrado' and detalle.resultado == 'operativo' and detalle.disponible_bodega:
        return detalle.ip_configurada
    return None


def preparar_ip(serie, centro_id, data, equipo=None):
    ip = normalizar_ip(data.get('ip', equipo.ip if equipo else None))
    configurada = ip_revision(serie)
    cambia_serie = not equipo or str(equipo.numero_serie or '').strip().lower() != str(serie or '').strip().lower()
    if cambia_serie and configurada:
        if ip and ip != configurada and not (data.get('confirmar_cambio_ip') is True and data.get('confirmar_ip_revision') == configurada):
            return None, {'tipo': 'ip_revision_conflicto', 'error': f'El equipo tiene IP {ip}. En revision se configuro {configurada}. Confirma el cambio antes de reemplazarla.',
                          'ip_actual': ip, 'ip_configurada': configurada}
        ip = configurada
    if ip and db.session.get_bind().dialect.name == 'postgresql':
        clave = int.from_bytes(hashlib.sha256(f'centro-ip:{centro_id}:{ip}'.encode()).digest()[:8], 'big', signed=True)
        db.session.execute(text("SET LOCAL lock_timeout = '5s'"))
        db.session.execute(text('SELECT pg_advisory_xact_lock(:clave)'), {'clave': clave})
    if ip and EquiposIP.query.filter(EquiposIP.centro_id == centro_id, EquiposIP.ip == ip,
                                    EquiposIP.id_equipo != (equipo.id_equipo if equipo else -1)).first():
        return None, {'tipo': 'ip_duplicada_centro', 'error': f'La IP {ip} ya esta asignada a otro equipo del centro. Corrigela antes de registrar.'}
    return ip, None


def aplicar_reserva(reserva, equipo):
    reserva.estado = 'aplicado'
    reserva.equipo_aplicado_id = equipo.id_equipo
    reserva.fecha_aplicacion = datetime.utcnow()
    bodega = db.session.get(BodegaInventarioEquipo, reserva.bodega_equipo_id)
    bodega.estado_asignacion = 'asignado_armado' if reserva.tipo == 'armado' else 'instalado'
    bodega.ubicacion = f'Centro {reserva.centro_nombre}'
    usuario = usuario_actual()
    if reserva.revision_detalle_id:
        detalle = db.session.get(RevisionEquipoDetalle, reserva.revision_detalle_id)
        db.session.add(RevisionEquipoEvento(revision_orden_id=detalle.revision_orden_id,
            revision_detalle_id=detalle.id_revision_detalle, evento='reserva_aplicada',
            observacion=f'Equipo #{equipo.id_equipo} registrado en centro #{equipo.centro_id}. IP: {equipo.ip or "Sin IP"}',
            user_id=usuario.id, user_nombre=usuario.name))
