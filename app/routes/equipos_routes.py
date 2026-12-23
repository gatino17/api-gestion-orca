import json
import hashlib
from sqlalchemy import text

from flask import Blueprint, request, jsonify
from ..models import EquiposIP, Centro, db, Armado, ArmadoCajaMovimiento, ActaEntrega, BodegaInventarioEquipo, RevisionEquipoDetalle
from ..socketio_ext import emit_armado_event, emit_inventario_event
from ..reservas_equipos import reserva_activa, serializar_reserva, bloquear_serie_reserva
from ..equipo_revision_trazabilidad import error_uso_reserva, ip_revision, preparar_ip, aplicar_reserva
from ..armado_destino import validar_contexto_armado
from datetime import datetime

equipos_bp = Blueprint('equipos', __name__)
ESTADOS_LOGISTICA_BODEGA_CERRADA = {"recepcionado_bodega", "revision_bodega", "baja_bodega"}
ESTADOS_INVENTARIO_DISPONIBLE_ARMADO = {"operativo"}


def tocar_fecha_inicio(armado_id):
    """Marca la fecha_inicio del armado si aún no está seteada."""
    if not armado_id:
        return
    armado = Armado.query.get(armado_id)
    if armado and not armado.fecha_inicio:
        armado.fecha_inicio = datetime.utcnow().date()
        db.session.add(armado)


def caja_movimiento_equipo(equipo):
    estado_registro = str(getattr(equipo, 'estado_registro', '') or '').strip().lower()
    if estado_registro == 'no_aplica':
        return 'N/A'
    if estado_registro == 'pendiente':
        return 'Pendiente'
    return equipo.caja or "Caja 1"


def _parse_armado_equipos_json(raw_value):
    if not raw_value:
        return []
    payload = raw_value
    if isinstance(raw_value, str):
        try:
            payload = json.loads(raw_value)
        except Exception:
            return []
    return payload if isinstance(payload, list) else []


def _serie_conflicto_ya_en_bodega(equipo_conflicto, numero_serie):
    if not equipo_conflicto or not numero_serie:
        return False

    serie = str(numero_serie or "").strip()
    if not serie:
        return False

    actas = (
        ActaEntrega.query
        .filter(ActaEntrega.centro_id == equipo_conflicto.centro_id)
        .order_by(ActaEntrega.updated_at.desc(), ActaEntrega.id_acta_entrega.desc())
        .limit(30)
        .all()
    )

    equipo_id_conflicto = int(equipo_conflicto.id_equipo or 0)
    for acta in actas:
        for item in _parse_armado_equipos_json(acta.armado_equipos_json):
            if not isinstance(item, dict):
                continue
            try:
                equipo_id_item = int(item.get("equipo_id") or 0)
            except Exception:
                equipo_id_item = 0
            serie_item = str(item.get("numero_serie") or "").strip()
            coincide_equipo = equipo_id_conflicto > 0 and equipo_id_item == equipo_id_conflicto
            coincide_serie = serie_item == serie
            if not coincide_equipo and not coincide_serie:
                continue

            estado_uso = str(item.get("estado_uso") or "instalado").strip().lower()
            estado_logistico = str(item.get("estado_logistico") or "sin_movimiento").strip().lower()
            return estado_uso == "devuelto_bodega" and estado_logistico in ESTADOS_LOGISTICA_BODEGA_CERRADA

    return False


def _normalizar_texto(valor):
    return str(valor or "").strip().lower()


def _buscar_conflicto_serie(numero_serie, exclude_equipo_id=None):
    serie = _normalizar_texto(numero_serie)
    if not serie:
        return None
    query = EquiposIP.query.filter(db.func.lower(db.func.trim(EquiposIP.numero_serie)) == serie)
    if exclude_equipo_id:
        query = query.filter(EquiposIP.id_equipo != exclude_equipo_id)
    for equipo in query.order_by(EquiposIP.id_equipo.desc()).all():
        if not _serie_conflicto_ya_en_bodega(equipo, equipo.numero_serie):
            return equipo
    return None


def _datos_serie_duplicada(numero_serie, conflicto):
    centro = db.session.get(Centro, conflicto.centro_id)
    nombre_centro = centro.nombre if centro else 'Centro sin identificar'
    serie = str(numero_serie or '').strip()
    return {
        'duplicado': True, 'tipo': 'serie_duplicada', 'numero_serie': serie,
        'error': f'La serie {serie} ya esta registrada en el centro {nombre_centro} ({conflicto.nombre}).',
        'equipo': {'id_equipo': conflicto.id_equipo, 'nombre': conflicto.nombre, 'codigo': conflicto.codigo,
                   'caja': conflicto.caja, 'centro_id': conflicto.centro_id, 'centro_nombre': nombre_centro,
                   'cliente_nombre': centro.cliente.nombre if centro and centro.cliente else None},
    }


def _datos_equipo_reservado(numero_serie, reserva):
    destino = serializar_reserva(reserva)
    detalle = db.session.get(RevisionEquipoDetalle, reserva.revision_detalle_id) if reserva.revision_detalle_id else None
    entregado = bool(detalle.disponible_bodega) if detalle else None
    area = detalle.orden.area if detalle and detalle.orden else None
    mensaje = f"Equipo reservado para {destino['centro']} ({destino['etiqueta']})."
    if entregado is False:
        mensaje += ' Aun permanece en el departamento de revision; falta registrar su entrega a bodega.'
    elif entregado is True:
        mensaje += ' Ya fue entregado a bodega, pero sigue reservado para ese trabajo.'
    mensaje += ' No se puede registrar en este armado mientras la reserva siga activa.'
    return {
        'duplicado': True, 'tipo': 'equipo_reservado', 'numero_serie': str(numero_serie or '').strip(),
        'error': mensaje, 'reserva': destino, 'entregado_bodega': entregado, 'departamento_revision': area,
        'equipo': {'nombre': reserva.equipo_nombre, 'centro_nombre': destino['centro'], 'estado_equipo': 'Reservado'},
    }


def _validar_serie_al_guardar(numero_serie, exclude_equipo_id=None, contexto=None):
    serie = _normalizar_texto(numero_serie)
    if not serie:
        return None
    if db.session.get_bind().dialect.name == 'postgresql':
        # Serialize competing saves of the same serial without locking the whole table.
        clave = int.from_bytes(hashlib.sha256(('serie-equipo:' + serie).encode()).digest()[:8], 'big', signed=True)
        db.session.execute(text("SET LOCAL lock_timeout = '5s'"))
        db.session.execute(text('SELECT pg_advisory_xact_lock(:clave)'), {'clave': clave})
    conflicto = _buscar_conflicto_serie(numero_serie, exclude_equipo_id)
    bodega = _buscar_inventario_bodega_por_serie_o_codigo(numero_serie=numero_serie)
    reserva = reserva_activa(bodega_id=bodega.id_bodega_equipo if bodega else None, serie=numero_serie)
    if reserva:
        contexto = contexto if contexto is not None else (request.get_json(silent=True) or {})
        error = error_uso_reserva(reserva, contexto.get('centro_id'), contexto.get('armado_id'), contexto.get('mantencion_id'))
        if error:
            respuesta = _datos_equipo_reservado(numero_serie, reserva)
            respuesta['motivo_bloqueo'] = error
            return respuesta
    return _datos_serie_duplicada(numero_serie, conflicto) if conflicto else None


def _buscar_inventario_bodega_por_serie_o_codigo(numero_serie=None, codigo=None):
    serie = str(numero_serie or "").strip()
    cod = str(codigo or "").strip()
    if not serie and not cod:
        return None

    filtros = []
    if serie:
        filtros.append(db.func.lower(BodegaInventarioEquipo.numero_serie) == serie.lower())
    if cod:
        filtros.append(db.func.lower(BodegaInventarioEquipo.codigo) == cod.lower())
    if not filtros:
        return None

    return (
        BodegaInventarioEquipo.query
        .filter(db.or_(*filtros))
        .order_by(BodegaInventarioEquipo.updated_at.desc(), BodegaInventarioEquipo.id_bodega_equipo.desc())
        .first()
    )


def _inventario_disponible_para_armado(item):
    if not item:
        return False
    if reserva_activa(bodega_id=item.id_bodega_equipo, serie=item.numero_serie):
        return False
    estado_asignacion = _normalizar_texto(item.estado_asignacion or "en_bodega")
    ubicacion = _normalizar_texto(item.ubicacion or "Bodega central")
    estado_equipo = _normalizar_texto(item.estado_equipo or "Operativo")
    return (
        estado_asignacion == "en_bodega"
        and ubicacion == "bodega central"
        and estado_equipo in ESTADOS_INVENTARIO_DISPONIBLE_ARMADO
    )


def _reservar_inventario_para_armado(numero_serie=None, codigo=None, armado_id=None, centro_nombre=None):
    item = _buscar_inventario_bodega_por_serie_o_codigo(numero_serie=numero_serie, codigo=codigo)
    if not _inventario_disponible_para_armado(item):
        return None

    item.estado_asignacion = "asignado_armado"
    item.ubicacion = "Asignado a armado"
    item.fecha_asignacion = datetime.utcnow()
    detalle = f"Armado {armado_id}" if armado_id else "Armado"
    if centro_nombre:
        detalle = f"{detalle} - {centro_nombre}"
    item.observacion_asignacion = detalle
    db.session.add(item)
    return item

# Obtener todos los equipos o equipos por centro_id
@equipos_bp.route('/', methods=['GET'])
def obtener_equipos():
    centro_id = request.args.get('centro_id', type=int)  # Permite filtrar por centro_id
    if centro_id:
        equipos = EquiposIP.query.filter_by(centro_id=centro_id).all()
    else:
        equipos = EquiposIP.query.all()
        
    equipos_data = [
        {
            "id_equipo": equipo.id_equipo,
            "centro_id": equipo.centro_id,
            "nombre": equipo.nombre,
            "ip": equipo.ip,
            "observacion": equipo.observacion,
            "codigo": equipo.codigo,
            "numero_serie": equipo.numero_serie,
            "estado": equipo.estado,
            "caja": equipo.caja,
            "caja_tecnico_id": equipo.caja_tecnico_id,
            "caja_tecnico_nombre": equipo.caja_tecnico.name if equipo.caja_tecnico else None,
            "estado_registro": equipo.estado_registro or "normal",
            "observacion_registro": equipo.observacion_registro
        } for equipo in equipos
    ]
    
    return jsonify(equipos_data), 200


@equipos_bp.route('/validar-serie', methods=['GET'])
def validar_serie_equipo():
    numero_serie = (request.args.get('numero_serie') or '').strip()
    if not numero_serie:
        return jsonify({"duplicado": False}), 200

    exclude_equipo_id = request.args.get('exclude_equipo_id', type=int)
    centro_id_actual = request.args.get('centro_id', type=int)

    bodega = _buscar_inventario_bodega_por_serie_o_codigo(numero_serie=numero_serie)
    reserva = reserva_activa(bodega_id=bodega.id_bodega_equipo if bodega else None, serie=numero_serie)
    if reserva:
        error = error_uso_reserva(reserva, centro_id_actual, request.args.get('armado_id'), request.args.get('mantencion_id'))
        if error:
            respuesta = _datos_equipo_reservado(numero_serie, reserva)
            respuesta['motivo_bloqueo'] = error
            return jsonify(respuesta), 200
        conflicto = _buscar_conflicto_serie(numero_serie, exclude_equipo_id)
        if conflicto:
            return jsonify(_datos_serie_duplicada(numero_serie, conflicto)), 200
        actual = db.session.get(EquiposIP, exclude_equipo_id) if exclude_equipo_id else None
        return jsonify({'duplicado': False, 'ip_configurada': ip_revision(numero_serie),
            'ip_actual': actual.ip if actual else None, 'reserva_autorizada': serializar_reserva(reserva)}), 200

    conflicto = _buscar_conflicto_serie(numero_serie, exclude_equipo_id)

    if not conflicto:
        item_bodega = _buscar_inventario_bodega_por_serie_o_codigo(numero_serie=numero_serie)
        equipo_actual = db.session.get(EquiposIP, exclude_equipo_id) if exclude_equipo_id else None
        reserva_propia = (equipo_actual and
            (not centro_id_actual or equipo_actual.centro_id == centro_id_actual) and
            _normalizar_texto(equipo_actual.numero_serie) == _normalizar_texto(numero_serie) and
            item_bodega and _normalizar_texto(item_bodega.estado_asignacion) == 'asignado_armado')
        if reserva_propia:
            return jsonify({'duplicado': False}), 200
        if item_bodega and not _inventario_disponible_para_armado(item_bodega):
            return jsonify({
                "duplicado": True,
                "numero_serie": numero_serie,
                "equipo": {
                    "id_bodega_equipo": item_bodega.id_bodega_equipo,
                    "nombre": item_bodega.equipo_nombre,
                    "codigo": item_bodega.codigo,
                    "centro_nombre": item_bodega.ubicacion or "Bodega",
                    "estado_equipo": item_bodega.estado_equipo,
                    "estado_asignacion": item_bodega.estado_asignacion,
                }
            }), 200
        return jsonify({'duplicado': False, 'ip_configurada': ip_revision(numero_serie),
            'ip_actual': equipo_actual.ip if equipo_actual else None}), 200

    return jsonify(_datos_serie_duplicada(numero_serie, conflicto)), 200

# Crear equipo
@equipos_bp.route('/', methods=['POST'])
def crear_equipo():
    data = request.json
    centro = Centro.query.get(data.get('centro_id'))
    if not centro:
        return jsonify({"error": "Centro no encontrado"}), 404
    try:
        error_destino = validar_contexto_armado(data.get('armado_id'), centro.id_centro)
        if error_destino:
            db.session.rollback()
            return jsonify({'error': error_destino}), 409
        conflicto = _validar_serie_al_guardar(data.get('numero_serie'))
        if conflicto:
            return jsonify(conflicto), 409
        ip, error_ip = preparar_ip(data.get('numero_serie'), centro.id_centro, data)
        if error_ip:
            return jsonify(error_ip), 409
        nuevo_equipo = EquiposIP(
            centro_id=data.get('centro_id'),
            nombre=data.get('nombre'),
            ip=ip,
            observacion=data.get('observacion'),
            codigo=data.get('codigo'),
            numero_serie=data.get('numero_serie'),
            estado=data.get('estado'),
            caja=data.get('caja'),
            caja_tecnico_id=data.get('caja_tecnico_id'),
            estado_registro=data.get('estado_registro') or 'normal',
            observacion_registro=data.get('observacion_registro')
        )
        db.session.add(nuevo_equipo)
        reserva_trabajo = reserva_activa(serie=nuevo_equipo.numero_serie)
        if reserva_trabajo:
            db.session.flush()
            aplicar_reserva(reserva_trabajo, nuevo_equipo)
        # registrar movimiento si hay armado asociado opcionalmente
        armado_id = data.get('armado_id')
        inventario_reservado = None
        if armado_id:
            tocar_fecha_inicio(armado_id)
            inventario_reservado = _reservar_inventario_para_armado(
                numero_serie=nuevo_equipo.numero_serie,
                codigo=nuevo_equipo.codigo,
                armado_id=armado_id,
                centro_nombre=centro.nombre,
            )
            db.session.add(ArmadoCajaMovimiento(
                armado_id=armado_id,
                tipo="equipo",
                item_id=0,  # aún no tenemos id, lo llenamos tras flush
                nombre_item=data.get('nombre'),
                numero_serie=nuevo_equipo.numero_serie,
	                caja=caja_movimiento_equipo(nuevo_equipo),
                cantidad=1,
                tecnico_id=data.get('caja_tecnico_id')
            ))
        db.session.commit()
        if reserva_trabajo:
            emit_inventario_event('inventario_updated', {'tipo': 'reserva_aplicada', 'id_bodega_equipo': reserva_trabajo.bodega_equipo_id})
        if inventario_reservado:
            emit_inventario_event('inventario_updated', {
                'tipo': 'equipo_reservado_armado', 'id_bodega_equipo': inventario_reservado.id_bodega_equipo,
            })
        # si registramos movimiento sin id_equipo, actualizar item_id
        if armado_id:
            mov = ArmadoCajaMovimiento.query.order_by(ArmadoCajaMovimiento.id_movimiento.desc()).first()
            if mov and mov.item_id == 0:
                mov.item_id = nuevo_equipo.id_equipo
                db.session.commit()
            emit_armado_event("armado_updated", {
                "armado_id": armado_id,
                "tipo": "equipo",
                "item_id": nuevo_equipo.id_equipo,
                "ts": datetime.utcnow().isoformat()
            })
        return jsonify({"message": "Equipo creado con éxito", "equipo": nuevo_equipo.id_equipo}), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400

# Actualizar equipo
@equipos_bp.route('/<int:id_equipo>', methods=['PUT'])
def actualizar_equipo(id_equipo):
    equipo = EquiposIP.query.get_or_404(id_equipo)
    data = request.json
    try:
        if data.get('centro_id') is not None and str(data['centro_id']) != str(equipo.centro_id):
            return jsonify({'error': 'El equipo cambio de centro. Actualiza la planilla antes de guardar.'}), 409
        error_destino = validar_contexto_armado(data.get('armado_id'), equipo.centro_id)
        if error_destino:
            db.session.rollback()
            return jsonify({'error': error_destino}), 409
        serie_nueva = data.get('numero_serie', equipo.numero_serie)
        bloquear_serie_reserva(serie_nueva)
        contexto = {**data, 'centro_id': equipo.centro_id}
        if _normalizar_texto(serie_nueva) != _normalizar_texto(equipo.numero_serie):
            conflicto = _validar_serie_al_guardar(serie_nueva, equipo.id_equipo, contexto)
            if conflicto:
                return jsonify(conflicto), 409
        ip, error_ip = preparar_ip(serie_nueva, equipo.centro_id, contexto, equipo)
        if error_ip:
            return jsonify(error_ip), 409
        reserva_trabajo = reserva_activa(serie=serie_nueva)
        if reserva_trabajo:
            error = error_uso_reserva(reserva_trabajo, equipo.centro_id, data.get('armado_id'), data.get('mantencion_id'))
            if error:
                return jsonify({'tipo': 'equipo_reservado', 'error': error}), 409
        equipo.ip = ip
        equipo.observacion = data.get('observacion', equipo.observacion)
        equipo.codigo = data.get('codigo', equipo.codigo)
        equipo.numero_serie = data.get('numero_serie', equipo.numero_serie)
        equipo.estado = data.get('estado', equipo.estado)
        equipo.caja = data.get('caja', equipo.caja)
        equipo.caja_tecnico_id = data.get('caja_tecnico_id', equipo.caja_tecnico_id)
        if 'estado_registro' in data:
            equipo.estado_registro = data.get('estado_registro') or 'normal'
        if 'observacion_registro' in data:
            equipo.observacion_registro = data.get('observacion_registro')
        if reserva_trabajo:
            aplicar_reserva(reserva_trabajo, equipo)
        # registrar movimiento si viene armado_id
        armado_id = data.get('armado_id')
        inventario_reservado = None
        if armado_id:
            tocar_fecha_inicio(armado_id)
            centro_equipo = Centro.query.get(equipo.centro_id)
            inventario_reservado = _reservar_inventario_para_armado(
                numero_serie=equipo.numero_serie,
                codigo=equipo.codigo,
                armado_id=armado_id,
                centro_nombre=centro_equipo.nombre if centro_equipo else None,
            )
            db.session.add(ArmadoCajaMovimiento(
                armado_id=armado_id,
                tipo="equipo",
                item_id=equipo.id_equipo,
                nombre_item=equipo.nombre,
                numero_serie=equipo.numero_serie,
	                caja=caja_movimiento_equipo(equipo),
                cantidad=1,
                tecnico_id=equipo.caja_tecnico_id
            ))
        db.session.commit()
        if reserva_trabajo:
            emit_inventario_event('inventario_updated', {'tipo': 'reserva_aplicada', 'id_bodega_equipo': reserva_trabajo.bodega_equipo_id})
        if inventario_reservado:
            emit_inventario_event('inventario_updated', {
                'tipo': 'equipo_reservado_armado', 'id_bodega_equipo': inventario_reservado.id_bodega_equipo,
            })
        if armado_id:
            emit_armado_event("armado_updated", {
                "armado_id": armado_id,
                "tipo": "equipo",
                "item_id": equipo.id_equipo,
                "ts": datetime.utcnow().isoformat()
            })
        return jsonify({"message": "Equipo actualizado con exito"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400


# Eliminar equipo
@equipos_bp.route('/<int:id_equipo>', methods=['DELETE'])
def eliminar_equipo(id_equipo):
    equipo = EquiposIP.query.get_or_404(id_equipo)
    try:
        db.session.delete(equipo)
        db.session.commit()
        return jsonify({"message": "Equipo eliminado con éxito"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400
