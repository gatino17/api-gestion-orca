from datetime import datetime, timezone
import json
import unicodedata

import jwt
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload, selectinload
from sqlalchemy.exc import IntegrityError
from flask import Blueprint, current_app, g, jsonify, request

from ..database import db
from ..equipo_revision_trazabilidad import normalizar_ip
from ..socketio_ext import emit_inventario_event
from ..reservas_equipos import (reserva_activa, serializar_reserva, normalizar_serie,
                               invalidar_reservas, bloquear_serie_reserva)
from ..models import (
    Actividad,
    Armado,
    ArmadoParticipacion,
    BodegaInventarioEquipo,
    Centro,
    RetiroTerreno,
    RetiroTerrenoEquipo,
    RevisionEquipoDetalle,
    RevisionEquipoEvento,
    RevisionEquipoOrden,
    ReservaEquipoTrabajo,
    Soporte,
    User,
)


revision_equipos_blueprint = Blueprint("revision_equipos", __name__)

AREAS_VALIDAS = {"camaras", "pc", "energia"}
ESTADOS_VALIDOS = {"pendiente", "en_revision", "diagnosticado", "cerrado", "anulado"}
RESULTADOS_VALIDOS = {"operativo", "no_operativo", "reparable", "no_reparable", "requiere_repuesto", ""}


def _evento_revision(orden, tipo, areas_anteriores=None):
    # Broadcast invalidation metadata only; details still require authorized REST access.
    detalles = list(orden.detalles or [])
    bodega_ids = {d.bodega_equipo_id for d in detalles if d.bodega_equipo_id}
    retiro_ids = {d.retiro_equipo_id for d in detalles if d.retiro_equipo_id}
    series = {(d.numero_serie or '').strip().lower() for d in detalles if (d.numero_serie or '').strip()}
    areas = set(areas_anteriores or []) | {orden.area}
    if bodega_ids or retiro_ids or series:
        relacionadas = db.session.query(RevisionEquipoOrden.area).join(RevisionEquipoDetalle).filter(or_(
            RevisionEquipoDetalle.bodega_equipo_id.in_(bodega_ids),
            RevisionEquipoDetalle.retiro_equipo_id.in_(retiro_ids),
            func.lower(func.trim(RevisionEquipoDetalle.numero_serie)).in_(series),
        )).distinct().all()
        areas.update(area for (area,) in relacionadas)
    return {
        'tipo': tipo,
        'id_revision_orden': orden.id_revision_orden,
        'areas': sorted(area for area in areas if area),
        'ids_bodega_equipo': sorted(bodega_ids),
        'ids_retiro_equipo': sorted(retiro_ids),
    }


def _usuario_actual():
    if hasattr(g, 'revision_usuario'):
        return g.revision_usuario
    token_header = request.headers.get("Authorization") or ""
    if not token_header.startswith("Bearer "):
        return None
    token_value = token_header.split("Bearer ", 1)[1].strip()
    if not token_value:
        return None

    secret_candidates = [
        current_app.config.get("SECRET_KEY"),
        "remoto753524",
    ]
    for secret in secret_candidates:
        if not secret:
            continue
        try:
            payload = jwt.decode(token_value, secret, algorithms=["HS256"])
            user_id = payload.get("user_id") or payload.get("id") or payload.get("sub")
            return User.query.get(int(user_id)) if user_id is not None else None
        except Exception:
            continue
    return None


@revision_equipos_blueprint.before_request
def limitar_acceso_departamento():
    if request.method == 'OPTIONS':
        return None
    usuario = _usuario_actual()
    if not usuario:
        return jsonify({'error': 'Sesion invalida o expirada.'}), 401
    g.revision_usuario = usuario
    rol = ''.join(c for c in unicodedata.normalize('NFD', usuario.rol or '') if not unicodedata.combining(c))
    rol = ' '.join(rol.lower().replace('_', ' ').replace('-', ' ').split())
    g.revision_area = 'energia' if rol == 'departamento energia' else None


def _consulta_ordenes():
    query = RevisionEquipoOrden.query
    if g.revision_area:
        query = query.filter(RevisionEquipoOrden.area == g.revision_area)
    return query


def _detalles_con_revision_posterior():
    # Check global asset history without exposing another department's orders.
    rows = db.session.query(
        RevisionEquipoDetalle.id_revision_detalle, RevisionEquipoDetalle.bodega_equipo_id,
        RevisionEquipoDetalle.retiro_equipo_id, RevisionEquipoDetalle.numero_serie,
    ).order_by(RevisionEquipoDetalle.revision_orden_id.desc(), RevisionEquipoDetalle.id_revision_detalle.desc()).all()
    vistos, superados = set(), set()
    for row in rows:
        serie = (row.numero_serie or '').strip().lower()
        claves = {clave for clave in (
            f'bodega:{row.bodega_equipo_id}' if row.bodega_equipo_id else None,
            f'retiro:{row.retiro_equipo_id}' if row.retiro_equipo_id else None,
            f'serie:{serie}' if serie else None,
        ) if clave}
        if claves.intersection(vistos):
            superados.add(row.id_revision_detalle)
        vistos.update(claves)
    return superados


def _fecha_ingreso_bodega(d: RevisionEquipoDetalle):
    retiro_equipo = d.retiro_equipo.retiro if d.retiro_equipo else None
    retiro_orden = d.orden.retiro if d.orden else None
    bodega = d.bodega_equipo
    candidatos = [
        (retiro_equipo.fecha_recepcion_bodega if retiro_equipo else None, 'recepcion_retiro'),
        (retiro_orden.fecha_recepcion_bodega if retiro_orden else None, 'recepcion_retiro'),
        (bodega.fecha_ingreso if bodega else None, 'ingreso_inventario'),
        (bodega.created_at if bodega else None, 'registro_inventario'),
    ]
    for fecha, origen in candidatos:
        if fecha is None:
            continue
        if isinstance(fecha, datetime):
            fecha = fecha.replace(tzinfo=timezone.utc) if fecha.tzinfo is None else fecha.astimezone(timezone.utc)
        return fecha.isoformat().replace('+00:00', 'Z'), origen
    return None, None


def _serialize_detalle(d: RevisionEquipoDetalle, detalles_superados=None):
    fecha_ingreso, origen_ingreso = _fecha_ingreso_bodega(d)
    return {
        "id_revision_detalle": d.id_revision_detalle,
        "revision_orden_id": d.revision_orden_id,
        "retiro_equipo_id": d.retiro_equipo_id,
        "bodega_equipo_id": d.bodega_equipo_id,
        "equipo_nombre": d.equipo_nombre,
        "numero_serie": d.numero_serie,
        "codigo": d.codigo,
        "ip_configurada": d.ip_configurada,
        "estado_asignacion": d.bodega_equipo.estado_asignacion if d.bodega_equipo else None,
        "fecha_ingreso_bodega": fecha_ingreso,
        "fecha_ingreso_bodega_origen": origen_ingreso,
        "checklist_ok": bool(d.checklist_ok),
        "diagnostico": d.diagnostico,
        "resultado": d.resultado,
        "disponible_bodega": bool(d.disponible_bodega),
        "reserva": serializar_reserva(reserva_activa(d.bodega_equipo_id, d.retiro_equipo_id, d.numero_serie, d.id_revision_detalle)),
        "tiene_revision_posterior": d.id_revision_detalle in (detalles_superados or set()),
        "fecha_disponible_bodega": d.fecha_disponible_bodega.isoformat() if d.fecha_disponible_bodega else None,
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
    }


def _serialize_orden(o: RevisionEquipoOrden, include_detalles=True, detalles_superados=None):
    if detalles_superados is None and getattr(g, 'revision_area', None):
        detalles_superados = _detalles_con_revision_posterior()
    centro = o.centro
    cliente = centro.cliente if centro else None
    retiro = o.retiro
    checklist_items = []
    if o.checklist_json:
        try:
            parsed = json.loads(o.checklist_json)
            if isinstance(parsed, list):
                checklist_items = parsed
        except Exception:
            checklist_items = []
    return {
        "id_revision_orden": o.id_revision_orden,
        "retiro_terreno_id": o.retiro_terreno_id,
        "centro_id": o.centro_id,
        "area": o.area,
        "estado": o.estado,
        "asignado_user_id": o.asignado_user_id,
        "asignado_nombre": o.asignado_nombre,
        "creado_por_user_id": o.creado_por_user_id,
        "fecha_asignacion": o.fecha_asignacion.isoformat() if o.fecha_asignacion else None,
        "fecha_inicio_revision": o.fecha_inicio_revision.isoformat() if o.fecha_inicio_revision else None,
        "fecha_cierre": o.fecha_cierre.isoformat() if o.fecha_cierre else None,
        "observacion": o.observacion,
        "checklist_items": checklist_items,
        "centro": {
            "id_centro": centro.id_centro,
            "nombre": centro.nombre,
            "nombre_ponton": centro.nombre_ponton,
            "area": centro.area,
        } if centro else None,
        "cliente": {
            "id_cliente": cliente.id_cliente,
            "nombre": cliente.nombre,
        } if cliente else None,
        "retiro": {
            "id_retiro_terreno": retiro.id_retiro_terreno,
            "fecha_retiro": retiro.fecha_retiro.isoformat() if retiro and retiro.fecha_retiro else None,
            "fecha_recepcion_bodega": retiro.fecha_recepcion_bodega.isoformat() if retiro and retiro.fecha_recepcion_bodega else None,
            "tecnico_1": retiro.tecnico_1 if retiro else None,
            "tecnico_2": retiro.tecnico_2 if retiro else None,
            "observacion": retiro.observacion if retiro else None,
        } if retiro else None,
        "detalles": [_serialize_detalle(d, detalles_superados) for d in (o.detalles or [])] if include_detalles else [],
        "eventos": [
            {
                "id_evento": ev.id_evento,
                "revision_detalle_id": ev.revision_detalle_id,
                "evento": ev.evento,
                "resultado": ev.resultado,
                "observacion": ev.observacion,
                "user_nombre": ev.user_nombre,
                "created_at": ev.created_at.isoformat() if ev.created_at else None,
            }
            for ev in sorted((o.eventos or []), key=lambda x: x.created_at or datetime.min, reverse=True)
        ] if include_detalles else [],
    }


def _reserva_detalle(detalle):
    return reserva_activa(detalle.bodega_equipo_id, detalle.retiro_equipo_id, detalle.numero_serie, detalle.id_revision_detalle)


@revision_equipos_blueprint.route('/ordenes/<int:id_orden>/detalles/<int:id_detalle>/reserva', methods=['POST'])
def reservar_equipo_trabajo(id_orden, id_detalle):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or data.get('tipo') not in ('armado', 'mantencion') or type(data.get('destino_id')) is not int or data['destino_id'] < 1:
        return jsonify({'error': 'Selecciona un tipo de trabajo y un destino valido.'}), 400
    try:
        orden = _consulta_ordenes().filter_by(id_revision_orden=id_orden).first()
        detalle = next((d for d in orden.detalles if d.id_revision_detalle == id_detalle), None) if orden else None
        if not detalle:
            return jsonify({'error': 'Equipo de revision no encontrado.'}), 404
        serie_inicial = normalizar_serie(detalle.numero_serie)
        bloquear_serie_reserva(detalle.numero_serie)
        orden = _consulta_ordenes().filter_by(id_revision_orden=id_orden).populate_existing().with_for_update().first()
        db.session.refresh(detalle)
        if normalizar_serie(detalle.numero_serie) != serie_inicial:
            return jsonify({'error': 'La serie del equipo cambio. Actualiza la lista antes de reservar.'}), 409
        if detalle.bodega_equipo_id:
            equipo = BodegaInventarioEquipo.query.filter_by(id_bodega_equipo=detalle.bodega_equipo_id).populate_existing().with_for_update().first()
            if not equipo or (equipo.estado_asignacion or 'en_bodega') != 'en_bodega' or 'baja' in (equipo.estado_equipo or '').lower():
                return jsonify({'error': 'El equipo ya no esta disponible para reservar.'}), 409
        if orden.estado != 'cerrado' or detalle.resultado != 'operativo' or detalle.disponible_bodega:
            return jsonify({'error': 'Solo puedes reservar equipos operativos, con revision finalizada y aun en el departamento.'}), 409
        if detalle.id_revision_detalle in _detalles_con_revision_posterior():
            return jsonify({'error': 'El equipo tiene una revision posterior. Actualiza la lista.'}), 409
        existente = _reserva_detalle(detalle)
        if existente:
            return jsonify({'error': 'El equipo ya esta reservado para otro trabajo.', 'reserva': serializar_reserva(existente)}), 409
        modelo = Armado if data['tipo'] == 'armado' else Soporte
        destino = modelo.query.filter_by(**({'id_armado': data['destino_id']} if modelo is Armado else {'id_soporte': data['destino_id']})).with_for_update().first()
        if not destino:
            return jsonify({'error': 'El trabajo seleccionado ya no existe.'}), 404
        estado = (destino.estado or '').strip().lower()
        abierto = estado in {'pendiente', 'en_proceso', 'prefinalizado'} if modelo is Armado else (
            (destino.tipo or '').strip().lower() == 'terreno' and estado in {'pendiente', 'en_proceso', 'en proceso', 'en_seguimiento', 'en seguimiento'})
        if not abierto:
            return jsonify({'error': 'El trabajo ya no esta abierto. Selecciona otro destino.'}), 409
        centro = destino.centro
        usuario = _usuario_actual()
        reserva = ReservaEquipoTrabajo(revision_detalle_id=id_detalle, bodega_equipo_id=detalle.bodega_equipo_id,
            retiro_equipo_id=detalle.retiro_equipo_id, serie_normalizada=normalizar_serie(detalle.numero_serie),
            equipo_nombre=detalle.equipo_nombre, tipo=data['tipo'], destino_numero=data['destino_id'],
            armado_id=data['destino_id'] if modelo is Armado else None,
            soporte_id=data['destino_id'] if modelo is Soporte else None,
            centro_nombre=centro.nombre if centro else 'Centro sin registro',
            cliente_nombre=centro.cliente.nombre if centro and centro.cliente else None,
            creado_por_id=usuario.id, creado_por_nombre=usuario.name)
        db.session.add(reserva)
        db.session.add(RevisionEquipoEvento(revision_orden_id=id_orden, revision_detalle_id=id_detalle,
            evento='equipo_reservado', observacion=f"{data['tipo']} #{data['destino_id']} / {reserva.centro_nombre}",
            user_id=usuario.id, user_nombre=usuario.name))
        db.session.commit()
        invalidar_reservas()
        emit_inventario_event('revision_updated', _evento_revision(orden, 'equipo_reservado'))
        emit_inventario_event('inventario_updated', {'tipo': 'equipo_reservado_trabajo', 'id_bodega_equipo': detalle.bodega_equipo_id})
        return jsonify({'message': 'Equipo reservado. No se ha registrado una entrega fisica.', 'reserva': serializar_reserva(reserva)}), 201
    except IntegrityError:
        db.session.rollback()
        return jsonify({'error': 'El equipo acaba de ser reservado por otra persona. Actualiza la lista.'}), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception('No se pudo reservar equipo de revision')
        return jsonify({'error': 'No se pudo guardar la reserva.'}), 500


@revision_equipos_blueprint.route('/reservas/<int:id_reserva>/cancelar', methods=['POST'])
def cancelar_reserva_equipo(id_reserva):
    data = request.get_json(silent=True)
    motivo = str(data.get('motivo') or '').strip() if isinstance(data, dict) else ''
    if not motivo or len(motivo) > 1000:
        return jsonify({'error': 'Indica el motivo de cancelacion (maximo 1000 caracteres).'}), 400
    try:
        reserva = db.session.get(ReservaEquipoTrabajo, id_reserva)
        detalle = db.session.get(RevisionEquipoDetalle, reserva.revision_detalle_id) if reserva else None
        orden = _consulta_ordenes().filter_by(id_revision_orden=detalle.revision_orden_id).first() if detalle else None
        if not orden:
            return jsonify({'error': 'Reserva no encontrada.'}), 404
        bloquear_serie_reserva(reserva.serie_normalizada)
        reserva = ReservaEquipoTrabajo.query.filter_by(id_reserva=id_reserva).populate_existing().with_for_update().first()
        if reserva.estado != 'reservado':
            return jsonify({'error': 'La reserva ya fue cancelada.'}), 409
        bodega = db.session.get(BodegaInventarioEquipo, reserva.bodega_equipo_id) if reserva.bodega_equipo_id else None
        if bodega and bodega.estado_asignacion == 'asignado_tecnico':
            return jsonify({'error': 'El equipo esta entregado al tecnico. Registra su devolucion a bodega antes de cancelar la reserva.'}), 409
        usuario = _usuario_actual()
        reserva.estado = 'cancelado'
        reserva.fecha_cancelacion = datetime.utcnow()
        reserva.motivo_cancelacion = motivo
        reserva.cancelado_por_nombre = usuario.name
        db.session.add(RevisionEquipoEvento(revision_orden_id=orden.id_revision_orden,
            revision_detalle_id=detalle.id_revision_detalle, evento='reserva_cancelada',
            observacion=f'{reserva.tipo} #{reserva.destino_numero} / {motivo}', user_id=usuario.id, user_nombre=usuario.name))
        db.session.commit()
        invalidar_reservas()
        emit_inventario_event('revision_updated', _evento_revision(orden, 'reserva_cancelada'))
        emit_inventario_event('inventario_updated', {'tipo': 'reserva_cancelada', 'id_bodega_equipo': detalle.bodega_equipo_id})
        return jsonify({'message': 'Reserva cancelada. La ubicacion fisica no cambia.'}), 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception('No se pudo cancelar la reserva')
        return jsonify({'error': 'No se pudo cancelar la reserva.'}), 500


@revision_equipos_blueprint.route('/armados-pendientes', methods=['GET'])
def listar_armados_pendientes():
    armados = Armado.query.options(
        joinedload(Armado.centro).joinedload(Centro.cliente), joinedload(Armado.tecnico),
        selectinload(Armado.participaciones).joinedload(ArmadoParticipacion.tecnico),
    ).filter(func.lower(func.trim(Armado.estado)).in_(
        ['pendiente', 'en_proceso', 'prefinalizado']),
    ).order_by(Armado.fecha_asignacion.desc(), Armado.id_armado.desc()).all()
    resultado = []
    for armado in armados:
        # Match the assembly roster: active participations replace the legacy assignee.
        participaciones = sorted((p for p in armado.participaciones if p.fecha_fin is None),
                                key=lambda p: (p.fecha_inicio or datetime.min.date(), p.id_participacion))
        candidatos = [p.tecnico for p in participaciones] or [armado.tecnico]
        tecnicos, vistos = [], set()
        for tecnico in candidatos:
            if tecnico and tecnico.id not in vistos:
                vistos.add(tecnico.id)
                tecnicos.append({'id': tecnico.id, 'nombre': tecnico.name})
        centro = armado.centro
        resultado.append({
            'id_armado': armado.id_armado,
            'centro': {'id': armado.centro_id, 'nombre': centro.nombre if centro else None,
                       'cliente': centro.cliente.nombre if centro and centro.cliente else None},
            'estado': armado.estado.strip().lower(),
            'fecha_asignacion': armado.fecha_asignacion.isoformat() if armado.fecha_asignacion else None,
            'fecha_inicio': armado.fecha_inicio.isoformat() if armado.fecha_inicio else None,
            'tecnicos': tecnicos,
        })
    return jsonify(resultado), 200


@revision_equipos_blueprint.route('/terrenos-pendientes', methods=['GET'])
def listar_terrenos_pendientes():
    soportes = Soporte.query.options(joinedload(Soporte.centro).joinedload(Centro.cliente)).filter(
        func.lower(func.trim(Soporte.tipo)) == 'terreno',
        func.lower(func.trim(func.coalesce(Soporte.estado, 'pendiente'))).in_(
            ['pendiente', 'en_proceso', 'en proceso', 'en_seguimiento', 'en seguimiento']),
    ).order_by(Soporte.fecha_soporte.desc(), Soporte.id_soporte.desc()).all()
    ids = [soporte.id_soporte for soporte in soportes]
    actividades = Actividad.query.options(
        joinedload(Actividad.encargado_principal), joinedload(Actividad.encargado_ayudante),
        selectinload(Actividad.encargados),
    ).filter(Actividad.soporte_id.in_(ids)).order_by(Actividad.fecha_inicio.asc(), Actividad.id_actividad.asc()).all() if ids else []
    por_soporte = {soporte.id_soporte: [] for soporte in soportes}
    centros = {soporte.id_soporte: soporte.centro_id for soporte in soportes}
    estados_inactivos = {'cancelado', 'cancelada', 'anulado', 'anulada', 'finalizado', 'finalizada',
                        'resuelto', 'resuelta', 'cerrado', 'cerrada', 'terminado', 'terminada', 'completado', 'completada'}
    for actividad in actividades:
        if actividad.centro_id != centros[actividad.soporte_id] or (actividad.estado or '').strip().lower() in estados_inactivos:
            continue
        tecnicos, vistos = [], set()
        for tecnico in [actividad.encargado_principal, actividad.encargado_ayudante, *(actividad.encargados or [])]:
            if tecnico and tecnico.id_encargado not in vistos:
                vistos.add(tecnico.id_encargado)
                tecnicos.append({'id': tecnico.id_encargado, 'nombre': tecnico.nombre_encargado})
        por_soporte[actividad.soporte_id].append({
            'id_actividad': actividad.id_actividad, 'nombre': actividad.nombre_actividad,
            'fecha_inicio': actividad.fecha_inicio.isoformat() if actividad.fecha_inicio else None,
            'estado': actividad.estado, 'tecnicos': tecnicos,
        })
    # This is a shared work-request inbox, not another department's equipment inventory.
    return jsonify([{
        'id_soporte': soporte.id_soporte, 'case_code': soporte.case_code,
        'centro': {'id': soporte.centro_id, 'nombre': soporte.centro.nombre if soporte.centro else None,
                   'cliente': soporte.centro.cliente.nombre if soporte.centro and soporte.centro.cliente else None},
        'problema': soporte.problema, 'sugerencia': soporte.sugerencia,
        'responsabilidad_falla': soporte.responsabilidad_falla or 'por_determinar',
        'prioridad': soporte.prioridad or 'media',
        'estado': 'pendiente' if (soporte.estado or 'pendiente').strip().lower() == 'pendiente' else 'en_proceso',
        'fecha_soporte': soporte.fecha_soporte.isoformat() if soporte.fecha_soporte else None,
        'actividades': por_soporte[soporte.id_soporte],
    } for soporte in soportes]), 200


@revision_equipos_blueprint.route("/ordenes", methods=["GET"])
def listar_ordenes():
    try:
        estado = (request.args.get("estado") or "").strip().lower()
        area = (request.args.get("area") or "").strip().lower()
        asignado_user_id = request.args.get("asignado_user_id", type=int)

        if g.revision_area and area and area != g.revision_area:
            return jsonify({'error': 'Solo puedes consultar el departamento Energia.'}), 403
        query = _consulta_ordenes()
        if estado:
            query = query.filter(RevisionEquipoOrden.estado == estado)
        if area:
            query = query.filter(RevisionEquipoOrden.area == area)
        if asignado_user_id:
            query = query.filter(RevisionEquipoOrden.asignado_user_id == asignado_user_id)

        rows = query.order_by(
            RevisionEquipoOrden.fecha_asignacion.desc(),
            RevisionEquipoOrden.id_revision_orden.desc(),
        ).all()
        superados = _detalles_con_revision_posterior() if g.revision_area else set()
        return jsonify([_serialize_orden(o, include_detalles=True, detalles_superados=superados) for o in rows]), 200
    except Exception as e:
        return jsonify({"error": f"Error al listar ordenes de revision: {str(e)}"}), 500


@revision_equipos_blueprint.route("/ordenes/<int:id_orden>", methods=["GET"])
def obtener_orden(id_orden):
    try:
        row = _consulta_ordenes().filter_by(id_revision_orden=id_orden).first()
        if not row:
            return jsonify({"error": "Orden no encontrada"}), 404
        return jsonify(_serialize_orden(row, include_detalles=True)), 200
    except Exception as e:
        return jsonify({"error": f"Error al obtener orden de revision: {str(e)}"}), 500


@revision_equipos_blueprint.route("/ordenes", methods=["POST"])
def crear_orden():
    data = request.get_json() or {}
    try:
        area = str(data.get("area") or "").strip().lower()
        if area not in AREAS_VALIDAS:
            return jsonify({"error": "area invalida"}), 400
        if g.revision_area and area != g.revision_area:
            return jsonify({'error': 'Solo puedes crear revisiones del departamento Energia.'}), 403

        retiro_id = data.get("retiro_terreno_id")
        retiro = RetiroTerreno.query.get(retiro_id) if retiro_id else None

        detalles_payload = data.get("detalles") if isinstance(data.get("detalles"), list) else None
        bodega_equipo_ids = []
        if detalles_payload is not None:
            for raw in detalles_payload:
                if not isinstance(raw, dict):
                    continue
                raw_bodega_id = raw.get("bodega_equipo_id")
                try:
                    bodega_id = int(raw_bodega_id) if raw_bodega_id else 0
                except Exception:
                    bodega_id = 0
                if bodega_id:
                    bodega_equipo_ids.append(bodega_id)

        centro_id = data.get("centro_id") or (retiro.centro_id if retiro else None)
        if not centro_id and not bodega_equipo_ids:
            return jsonify({"error": "centro_id es requerido"}), 400
        centro = Centro.query.get(centro_id) if centro_id else None
        if centro_id and not centro:
            return jsonify({"error": "Centro no encontrado"}), 404

        if retiro:
            existente = (
                RevisionEquipoOrden.query.filter(
                    RevisionEquipoOrden.retiro_terreno_id == retiro.id_retiro_terreno,
                    RevisionEquipoOrden.area == area,
                    RevisionEquipoOrden.estado != "cerrado",
                )
                .order_by(RevisionEquipoOrden.id_revision_orden.desc())
                .first()
            )
            if existente:
                return jsonify({"error": "Ya existe una orden activa para este retiro y area"}), 400
        if bodega_equipo_ids:
            existentes_bodega = {
                item.id_bodega_equipo
                for item in BodegaInventarioEquipo.query.filter(
                    BodegaInventarioEquipo.id_bodega_equipo.in_(bodega_equipo_ids)
                ).all()
            }
            faltantes_bodega = [item for item in bodega_equipo_ids if item not in existentes_bodega]
            if faltantes_bodega:
                return jsonify({"error": "Equipo de bodega no encontrado"}), 404
            existente_bodega = (
                RevisionEquipoOrden.query.join(RevisionEquipoDetalle)
                .filter(
                    RevisionEquipoDetalle.bodega_equipo_id.in_(bodega_equipo_ids),
                    RevisionEquipoOrden.area == area,
                    RevisionEquipoOrden.estado != "cerrado",
                )
                .order_by(RevisionEquipoOrden.id_revision_orden.desc())
                .first()
            )
            if existente_bodega:
                return jsonify({"error": "Ya existe una orden activa para este equipo y area"}), 400

        asignado_user_id = data.get("asignado_user_id")
        asignado_nombre = str(data.get("asignado_nombre") or "").strip() or None
        if asignado_user_id:
            u = User.query.get(asignado_user_id)
            if not u:
                return jsonify({"error": "Usuario asignado no encontrado"}), 404
            if not asignado_nombre:
                asignado_nombre = u.name

        usuario = _usuario_actual()

        candidatos_reserva = detalles_payload if detalles_payload is not None else [
            {'numero_serie': item.numero_serie, 'retiro_equipo_id': item.id_retiro_equipo}
            for item in (retiro.equipos if retiro else [])]
        for candidato in sorted((c for c in candidatos_reserva if isinstance(c, dict)), key=lambda c: str(c.get('numero_serie') or '')):
            item = db.session.get(BodegaInventarioEquipo, candidato.get('bodega_equipo_id')) if candidato.get('bodega_equipo_id') else None
            serie = item.numero_serie if item else candidato.get('numero_serie')
            bloquear_serie_reserva(serie)
            if item:
                BodegaInventarioEquipo.query.filter_by(id_bodega_equipo=item.id_bodega_equipo).with_for_update().first()
            if reserva_activa(candidato.get('bodega_equipo_id'), candidato.get('retiro_equipo_id'), serie):
                return jsonify({'error': 'El equipo esta reservado para un trabajo. Cancela su reserva antes de iniciar otra revision.'}), 409

        orden = RevisionEquipoOrden(
            retiro_terreno_id=retiro.id_retiro_terreno if retiro else None,
            centro_id=centro.id_centro if centro else None,
            area=area,
            estado="pendiente",
            asignado_user_id=asignado_user_id if asignado_user_id else None,
            asignado_nombre=asignado_nombre,
            creado_por_user_id=(usuario.id if usuario else None),
            observacion=data.get("observacion"),
            checklist_json=(json.dumps(data.get("checklist_items"), ensure_ascii=False) if isinstance(data.get("checklist_items"), list) else None),
        )
        db.session.add(orden)
        db.session.flush()

        if detalles_payload is not None:
            for raw in detalles_payload:
                if not isinstance(raw, dict):
                    continue
                nombre = str(raw.get("equipo_nombre") or "").strip()
                if not nombre:
                    continue
                det = RevisionEquipoDetalle(
                    revision_orden_id=orden.id_revision_orden,
                    retiro_equipo_id=raw.get("retiro_equipo_id"),
                    bodega_equipo_id=raw.get("bodega_equipo_id"),
                    equipo_nombre=nombre,
                    numero_serie=str(raw.get("numero_serie") or "").strip() or None,
                    codigo=str(raw.get("codigo") or "").strip() or None,
                )
                db.session.add(det)
        elif retiro and isinstance(retiro.equipos, list):
            for eq in retiro.equipos:
                if not eq.retirado:
                    continue
                db.session.add(
                    RevisionEquipoDetalle(
                        revision_orden_id=orden.id_revision_orden,
                        retiro_equipo_id=eq.id_retiro_equipo,
                        equipo_nombre=eq.equipo_nombre,
                        numero_serie=eq.numero_serie,
                        codigo=eq.codigo,
                    )
                )

        db.session.commit()
        emit_inventario_event('revision_updated', _evento_revision(orden, 'orden_creada'))
        return jsonify({"message": "Orden de revision creada", "orden": _serialize_orden(orden, include_detalles=True)}), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Error al crear orden de revision: {str(e)}"}), 500


@revision_equipos_blueprint.route("/ordenes/<int:id_orden>", methods=["PUT"])
def actualizar_orden(id_orden):
    data = request.get_json() or {}
    try:
        orden = _consulta_ordenes().filter_by(id_revision_orden=id_orden).first()
        if not orden:
            return jsonify({"error": "Orden no encontrada"}), 404
        detalles_orden = list(orden.detalles or [])
        solo_ip = set(data) == {'detalles'} and isinstance(data['detalles'], list) and bool(data['detalles']) and all(
            isinstance(raw, dict) and set(raw) <= {'id_revision_detalle', 'ip_configurada'} for raw in data['detalles'])
        for detalle in sorted(detalles_orden, key=lambda d: d.numero_serie or ''):
            bloquear_serie_reserva(detalle.numero_serie)
            db.session.refresh(detalle)
            if _reserva_detalle(detalle) and not solo_ip:
                return jsonify({'error': 'La orden tiene equipos reservados. Cancela sus reservas antes de editarla.'}), 409
        if detalles_orden and all(bool(detalle.disponible_bodega) for detalle in detalles_orden):
            return jsonify({"error": "La orden ya forma parte del historial y no puede modificarse"}), 409

        areas_anteriores = _evento_revision(orden, 'antes_de_editar')['areas']
        if "area" in data:
            area = str(data.get("area") or "").strip().lower()
            if area not in AREAS_VALIDAS:
                return jsonify({"error": "area invalida"}), 400
            if g.revision_area and area != g.revision_area:
                return jsonify({'error': 'No puedes cambiar la orden a otro departamento.'}), 403
            orden.area = area

        estado_anterior = str(orden.estado or "").lower()
        if "estado" in data:
            estado = str(data.get("estado") or "").strip().lower()
            if estado not in ESTADOS_VALIDOS:
                return jsonify({"error": "estado invalido"}), 400
            orden.estado = estado
            if estado == "en_revision" and not orden.fecha_inicio_revision:
                orden.fecha_inicio_revision = datetime.utcnow()
            if estado in {"cerrado", "anulado"} and (estado != estado_anterior or not orden.fecha_cierre):
                orden.fecha_cierre = datetime.utcnow()
            if estado == "anulado" and estado_anterior != "anulado":
                usuario = _usuario_actual()
                db.session.add(
                    RevisionEquipoEvento(
                        revision_orden_id=orden.id_revision_orden,
                        revision_detalle_id=None,
                        evento="orden_anulada",
                        observacion=data.get("observacion"),
                        user_id=(usuario.id if usuario else None),
                        user_nombre=((usuario.name if usuario else None) or "Sistema"),
                    )
                )

        if "asignado_user_id" in data:
            uid = data.get("asignado_user_id")
            if uid:
                u = User.query.get(uid)
                if not u:
                    return jsonify({"error": "Usuario asignado no encontrado"}), 404
                orden.asignado_user_id = u.id
                orden.asignado_nombre = str(data.get("asignado_nombre") or u.name or "").strip() or u.name
            else:
                orden.asignado_user_id = None
                orden.asignado_nombre = str(data.get("asignado_nombre") or "").strip() or None

        if "observacion" in data:
            orden.observacion = data.get("observacion")
        if "checklist_items" in data:
            checklist_items = data.get("checklist_items")
            if checklist_items is None:
                orden.checklist_json = None
            elif isinstance(checklist_items, list):
                orden.checklist_json = json.dumps(checklist_items, ensure_ascii=False)
            else:
                return jsonify({"error": "checklist_items invalido"}), 400

        detalles_payload = data.get("detalles")
        if isinstance(detalles_payload, list):
            detalles_actuales = {d.id_revision_detalle: d for d in (orden.detalles or [])}
            for raw in detalles_payload:
                if not isinstance(raw, dict):
                    continue
                detalle_id = raw.get("id_revision_detalle")
                d = detalles_actuales.get(detalle_id)
                if not d:
                    continue
                if 'ip_configurada' in raw:
                    try:
                        ip = normalizar_ip(raw['ip_configurada'])
                    except ValueError as error:
                        db.session.rollback()
                        return jsonify({'error': str(error)}), 400
                    if ip != d.ip_configurada and (d.disponible_bodega or d.id_revision_detalle in _detalles_con_revision_posterior()):
                        db.session.rollback()
                        return jsonify({'error': 'No se puede cambiar la IP de un equipo entregado o con una revision posterior.'}), 409
                    if ip != d.ip_configurada:
                        usuario = _usuario_actual()
                        db.session.add(RevisionEquipoEvento(revision_orden_id=id_orden, revision_detalle_id=d.id_revision_detalle,
                            evento='ip_configurada', observacion=f'IP anterior: {d.ip_configurada or "Sin IP"}. IP nueva: {ip or "Sin IP"}',
                            user_id=usuario.id, user_nombre=usuario.name))
                        d.ip_configurada = ip
                if "checklist_ok" in raw:
                    d.checklist_ok = bool(raw.get("checklist_ok"))
                if "diagnostico" in raw:
                    d.diagnostico = raw.get("diagnostico")
                if "resultado" in raw:
                    resultado = str(raw.get("resultado") or "").strip().lower()
                    if resultado in {"reparable", "no_reparable"}:
                        resultado = "no_operativo"
                    if resultado not in RESULTADOS_VALIDOS:
                        return jsonify({"error": f"resultado invalido en detalle {detalle_id}"}), 400
                    d.resultado = resultado or None
                    d.disponible_bodega = False if d.resultado != "operativo" else d.disponible_bodega
                if "numero_serie" in raw:
                    d.numero_serie = str(raw.get("numero_serie") or "").strip() or None
                if "codigo" in raw:
                    d.codigo = str(raw.get("codigo") or "").strip() or None

        db.session.commit()
        emit_inventario_event('revision_updated', _evento_revision(orden, 'orden_actualizada', areas_anteriores))
        return jsonify({"message": "Orden actualizada", "orden": _serialize_orden(orden, include_detalles=True)}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Error al actualizar orden de revision: {str(e)}"}), 500


@revision_equipos_blueprint.route("/ordenes/<int:id_orden>", methods=["DELETE"])
def eliminar_orden(id_orden):
    try:
        orden = _consulta_ordenes().filter_by(id_revision_orden=id_orden).first()
        if not orden:
            return jsonify({"error": "Orden no encontrada"}), 404
        if str(orden.estado or "").lower() in {"cerrado", "anulado"} or orden.eventos:
            return jsonify({"error": "La orden tiene historial y no puede eliminarse"}), 409
        evento = _evento_revision(orden, 'orden_eliminada')
        db.session.delete(orden)
        db.session.commit()
        emit_inventario_event('revision_updated', evento)
        return jsonify({"message": "Orden eliminada"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Error al eliminar orden de revision: {str(e)}"}), 500


@revision_equipos_blueprint.route("/ordenes/<int:id_orden>/devolver_operativos_bodega", methods=["POST"])
@revision_equipos_blueprint.route("/ordenes/<int:id_orden>/entregar_disponibles", methods=["POST"])
def devolver_operativos_bodega(id_orden):
    data = request.get_json() or {}
    try:
        orden = _consulta_ordenes().filter_by(id_revision_orden=id_orden).with_for_update().first()
        if not orden:
            return jsonify({"error": "Orden no encontrada"}), 404

        seleccion = data.get('detalle_ids')
        entrega_individual = request.path.endswith('/entregar_disponibles')
        if entrega_individual and seleccion is None:
            return jsonify({'error': 'Selecciona los equipos que se entregaran.'}), 400
        detalles = list(orden.detalles or [])
        if seleccion is not None:
            if not isinstance(seleccion, list) or not seleccion or any(type(valor) is not int or valor < 1 for valor in seleccion):
                return jsonify({'error': 'detalle_ids debe ser una lista de identificadores validos.'}), 400
            ids = set(seleccion)
            detalles = [detalle for detalle in detalles if detalle.id_revision_detalle in ids]
            if len(detalles) != len(ids):
                return jsonify({'error': 'Los equipos seleccionados no pertenecen a esta orden.'}), 400
            if orden.estado != 'cerrado':
                return jsonify({'error': 'La revision debe estar finalizada antes de entregar equipos.'}), 409
            for detalle in detalles:
                if detalle.disponible_bodega or detalle.resultado != 'operativo':
                    return jsonify({'error': 'El equipo ya fue entregado o no esta operativo.'}), 409
                if detalle.bodega_equipo and detalle.bodega_equipo.estado_asignacion not in (None, '', 'en_bodega'):
                    return jsonify({'error': 'El equipo esta asignado a otro proceso y no esta disponible.'}), 409
                coincidencias = []
                if detalle.bodega_equipo_id:
                    coincidencias.append(RevisionEquipoDetalle.bodega_equipo_id == detalle.bodega_equipo_id)
                if detalle.retiro_equipo_id:
                    coincidencias.append(RevisionEquipoDetalle.retiro_equipo_id == detalle.retiro_equipo_id)
                if (detalle.numero_serie or '').strip():
                    coincidencias.append(func.lower(func.trim(RevisionEquipoDetalle.numero_serie)) == detalle.numero_serie.strip().lower())
                if coincidencias and RevisionEquipoDetalle.query.filter(
                    RevisionEquipoDetalle.revision_orden_id > id_orden, or_(*coincidencias)
                ).first():
                    return jsonify({'error': 'El equipo tiene una revision posterior. Actualiza la lista.'}), 409

        usuario = _usuario_actual()
        observacion = data.get("observacion")
        for detalle in detalles:
            reserva = _reserva_detalle(detalle)
            if reserva:
                destino = db.session.get(Armado, reserva.armado_id) if reserva.tipo == 'armado' and reserva.armado_id else (
                    db.session.get(Soporte, reserva.soporte_id) if reserva.soporte_id else None)
                estados = {'pendiente', 'en_proceso', 'prefinalizado'} if reserva.tipo == 'armado' else {
                    'pendiente', 'en_proceso', 'en proceso', 'en_seguimiento', 'en seguimiento'}
                if not destino or (destino.estado or '').strip().lower() not in estados or detalle.resultado != 'operativo' or (
                        reserva.tipo == 'mantencion' and (destino.tipo or '').strip().lower() != 'terreno'):
                    return jsonify({'error': 'El destino de la reserva ya no esta vigente. Cancela la reserva antes de entregar.'}), 409
        actualizados = 0
        ya_devueltos = 0
        for d in detalles:
            resultado = str(d.resultado or "").strip().lower()
            if resultado in {"operativo", "no_operativo", "no_reparable"}:
                if d.disponible_bodega:
                    ya_devueltos += 1
                    continue
                d.disponible_bodega = True
                if not d.fecha_disponible_bodega:
                    d.fecha_disponible_bodega = datetime.utcnow()
                if d.bodega_equipo_id:
                    equipo_bodega = BodegaInventarioEquipo.query.get(d.bodega_equipo_id)
                    if equipo_bodega:
                        if resultado == "operativo":
                            equipo_bodega.estado_equipo = "Operativo"
                            equipo_bodega.ubicacion = "Bodega central"
                        elif resultado in {"no_operativo", "no_reparable"}:
                            equipo_bodega.estado_equipo = "No operativo / baja"
                            equipo_bodega.ubicacion = "Bodega de baja"
                db.session.add(
                    RevisionEquipoEvento(
                        revision_orden_id=orden.id_revision_orden,
                        revision_detalle_id=d.id_revision_detalle,
                        evento="devuelto_bodega",
                        resultado=d.resultado,
                        observacion=observacion,
                        user_id=(usuario.id if usuario else None),
                        user_nombre=((usuario.name if usuario else None) or "Sistema"),
                    )
                )
                actualizados += 1

        if actualizados == 0:
            if ya_devueltos:
                return jsonify({"error": "Los equipos de esta orden ya fueron devueltos a bodega"}), 409
            return jsonify({"error": "No hay equipos listos para devolver a bodega"}), 400

        detalles_orden = list(orden.detalles or [])
        devolucion_completa = bool(detalles_orden) and all(bool(d.disponible_bodega) for d in detalles_orden)
        if devolucion_completa and str(orden.estado or "").lower() != "cerrado":
            orden.estado = "cerrado"
            orden.fecha_cierre = orden.fecha_cierre or datetime.utcnow()
        elif not devolucion_completa and seleccion is None:
            orden.estado = "diagnosticado"

        db.session.commit()
        emit_inventario_event('revision_updated', _evento_revision(orden, 'equipos_entregados'))
        return jsonify({
            "message": f"Equipos devueltos a bodega: {actualizados}",
            "orden": _serialize_orden(orden, include_detalles=True),
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Error al devolver equipos a bodega: {str(e)}"}), 500
