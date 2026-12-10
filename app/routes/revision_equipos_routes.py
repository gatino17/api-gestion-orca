from datetime import datetime, timezone
import json
import unicodedata

import jwt
from sqlalchemy import func, or_
from flask import Blueprint, current_app, g, jsonify, request

from ..database import db
from ..socketio_ext import emit_inventario_event
from ..models import (
    BodegaInventarioEquipo,
    Centro,
    RetiroTerreno,
    RetiroTerrenoEquipo,
    RevisionEquipoDetalle,
    RevisionEquipoEvento,
    RevisionEquipoOrden,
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
        "estado_asignacion": d.bodega_equipo.estado_asignacion if d.bodega_equipo else None,
        "fecha_ingreso_bodega": fecha_ingreso,
        "fecha_ingreso_bodega_origen": origen_ingreso,
        "checklist_ok": bool(d.checklist_ok),
        "diagnostico": d.diagnostico,
        "resultado": d.resultado,
        "disponible_bodega": bool(d.disponible_bodega),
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
            if estado in {"cerrado", "anulado"}:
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
