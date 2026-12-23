from datetime import datetime, date
import json
from flask import Blueprint, request, jsonify
from sqlalchemy import asc, desc, func
from sqlalchemy.exc import SQLAlchemyError
from ..armado_destino import referencias_centro
from ..models import Centro,  Cliente, RazonSocial, EquiposIP, ConexionesEspeciales, InstalacionNueva, User, Cese, Soporte
from ..database import db
from ..cese_documentos import LectorPDFNoDisponible, autorizar_documento_cese, preparar_documento_cese, escribir_documento_cese, limpiar_documento_cese

centros_blueprint = Blueprint('centros', __name__)


def _parse_date(value):
    if not value:
        return None
    if isinstance(value, date):
        return value
    if isinstance(value, datetime):
        return value.date()
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None


def _sincronizar_instalacion(centro_id, fecha, confirmar=True):
    if not fecha:
        return
    instalacion = (
        InstalacionNueva.query.filter_by(centro_id=centro_id)
        .order_by(InstalacionNueva.id_instalacion.asc())
        .first()
    )
    if instalacion:
        instalacion.fecha_instalacion = fecha
        if not instalacion.inicio_monitoreo:
            instalacion.inicio_monitoreo = fecha
    else:
        nueva = InstalacionNueva(
            centro_id=centro_id,
            fecha_instalacion=fecha,
            inicio_monitoreo=fecha,
            documento_acta=None,
            observacion="Sincronizado automaticamente desde Centros"
        )
        db.session.add(nueva)
    if confirmar:
        db.session.commit()


def _registrar_cese_automatico(centro, data, estado_anterior):
    estado_nuevo = (data.get('estado', centro.estado) or '').strip().lower()
    if estado_nuevo != 'cese':
        return

    # Prioriza fecha_cese explicita, luego fecha_termino, y finalmente hoy.
    fecha_cese = (
        _parse_date(data.get('fecha_cese'))
        or _parse_date(data.get('fecha_termino'))
        or centro.fecha_termino
        or date.today()
    )

    ultimo_cese = (
        Cese.query.filter_by(centro_id=centro.id_centro)
        .order_by(Cese.fecha_cese.desc(), Cese.id_cese.desc())
        .first()
    )
    era_cese = (estado_anterior or '').strip().lower() == 'cese'

    # Si ya estaba en cese y existe registro, solo actualiza la fecha cuando cambia.
    if era_cese and ultimo_cese:
        if ultimo_cese.fecha_cese != fecha_cese:
            ultimo_cese.fecha_cese = fecha_cese
        return ultimo_cese

    # Si no estaba en cese, evita duplicado exacto.
    if ultimo_cese and ultimo_cese.fecha_cese == fecha_cese:
        return ultimo_cese

    nuevo_cese = Cese(
            centro_id=centro.id_centro,
            fecha_cese=fecha_cese,
            documento_cese=None
        )
    db.session.add(nuevo_cese)
    return nuevo_cese

# Ruta para obtener todos los centros
@centros_blueprint.route('/', methods=['GET'])
def get_centros():
    # Filtros
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 30, type=int)
    search_cliente = request.args.get('cliente', '', type=str)
    search_centro = request.args.get('centro', '', type=str)
    sort_by = request.args.get('sort_by', 'created_at', type=str)
    sort_order = request.args.get('sort_order', 'asc', type=str)

    query = Centro.query

    # Filtro por cliente
    if search_cliente:
        query = query.join(Centro.cliente).filter(Centro.cliente.has(nombre=search_cliente))

    # Filtro por centro
    if search_centro:
        query = query.filter(Centro.nombre.ilike(f"%{search_centro}%"))

    # Ordenamiento por fecha u otros campos
    if sort_by in ['created_at', 'fecha_activacion', 'fecha_termino']:
        if sort_order == 'asc':
            query = query.order_by(asc(getattr(Centro, sort_by)))
        else:
            query = query.order_by(desc(getattr(Centro, sort_by)))

    # Verificar si per_page es 0, lo que significa que no se quiere paginación
    if per_page == 0:
        # Obtener todos los centros sin paginación
        centros = query.all()
        total = len(centros)
        page = 1
        pages = 1
    else:
        # Aplicar paginación
        paginated_result = query.paginate(page=page, per_page=per_page, error_out=False)
        centros = paginated_result.items
        total = paginated_result.total
        page = paginated_result.page
        pages = paginated_result.pages

    ceses_actuales = {}
    if centros:
        for cese in Cese.query.filter(Cese.centro_id.in_([c.id_centro for c in centros])).order_by(Cese.fecha_cese.desc(), Cese.id_cese.desc()).all():
            ceses_actuales.setdefault(cese.centro_id, cese)

    primeros_soportes = {}
    historial_operativo = {}
    incluir_historial = request.args.get('incluir_historial_operativo') == '1'
    if incluir_historial and centros:
        primeros_soportes = dict(db.session.query(Soporte.centro_id, func.min(Soporte.fecha_soporte))
                                 .filter(Soporte.centro_id.in_([c.id_centro for c in centros]))
                                 .group_by(Soporte.centro_id).all())
        for centro in centros:
            ultimo_cese = ceses_actuales.get(centro.id_centro)
            fecha_cese = None
            if (centro.estado or '').strip().lower() in ('cese', 'inactivo'):
                fecha_cese = centro.fecha_termino or (ultimo_cese.fecha_cese if ultimo_cese else None)
            historial_operativo[centro.id_centro] = {
                'fecha_primer_soporte': primeros_soportes.get(centro.id_centro),
                'fecha_cese': fecha_cese.isoformat() if fecha_cese else None,
            }

    # Construcción de la respuesta JSON
    centros_data = [{
        'id': centro.id_centro,
        'nombre': centro.nombre,
        'estado': centro.estado,
        'fecha_instalacion': centro.fecha_instalacion,
        'fecha_activacion': centro.fecha_activacion,
        'fecha_termino': centro.fecha_termino,
        'cese_documento': ('/api/filtro/documento/Ceses/' + str(ceses_actuales[centro.id_centro].id_cese)
                           if (centro.estado or '').strip().lower() == 'cese' and centro.id_centro in ceses_actuales and ceses_actuales[centro.id_centro].documento_cese else None),
        'cliente_id': centro.cliente_id,
        'razon_social_id': centro.razon_social_id,
        'cliente': centro.cliente.nombre if centro.cliente else "N/A",
        'razon_social': centro.razon_social.razon_social if centro.razon_social else "N/A",
        'nombre_ponton': centro.nombre_ponton,
        'ubicacion': centro.ubicacion,
        'correo_centro': centro.correo_centro,
        'area': centro.area,
        'telefono': centro.telefono,
        'cantidad_radares': centro.cantidad_radares,
        'cantidad_camaras': centro.cantidad_camaras,
        'base_tierra': "Sí" if centro.base_tierra else "No",
        'respaldo_adicional': "Sí" if centro.respaldo_adicional else "No",
        'valor_contrato': str(centro.valor_contrato),
        'es_central': bool(centro.es_central),
        'created_at': centro.created_at,
        **historial_operativo.get(centro.id_centro, {})
    } for centro in centros]

    # Respuesta JSON
    return jsonify({
        'centros': centros_data,
        'total': total,
        'page': page,
        'pages': pages
    })

# Ruta para crear un nuevo centro
@centros_blueprint.route('/', methods=['POST'])
def crear_centro():
    data = request.get_json()
    # Validaciones basicas
    if not data.get('nombre') or not data.get('cliente_id') or not data.get('razon_social_id'):
        return jsonify({"message": "Datos incompletos"}), 400

    fecha_instalacion = _parse_date(data.get('fecha_instalacion'))
    fecha_activacion = _parse_date(data.get('fecha_activacion'))
    fecha_termino = _parse_date(data.get('fecha_termino'))

    try:
        nuevo_centro = Centro(
            nombre=data.get('nombre'),
            nombre_ponton=data.get('nombre_ponton'),
            ubicacion=data.get('ubicacion'),
            correo_centro=data.get('correo_centro'),
            area=data.get('area'),
            telefono=data.get('telefono'),
            cliente_id=data.get('cliente_id'),
            razon_social_id=data.get('razon_social_id'),
            fecha_instalacion=fecha_instalacion,
            fecha_activacion=fecha_activacion,
            fecha_termino=fecha_termino,
            cantidad_radares=data.get('cantidad_radares'),
            cantidad_camaras=data.get('cantidad_camaras'),
            base_tierra=data.get('base_tierra'),
            respaldo_adicional=data.get('respaldo_adicional'),
            valor_contrato=data.get('valor_contrato'),
            estado=data.get('estado', 'activo'),  # Por defecto es 'activo'
            es_central=bool(data.get('es_central', False))
        )

        db.session.add(nuevo_centro)
        db.session.commit()
        _sincronizar_instalacion(nuevo_centro.id_centro, fecha_instalacion)
        return jsonify({"message": "Centro creado exitosamente"}), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Error al crear el centro: {str(e)}"}), 500

@centros_blueprint.route('/<int:id_centro>', methods=['PUT'])
def actualizar_centro(id_centro):
    preparado = None
    if request.mimetype == 'multipart/form-data':
        try:
            data = json.loads(request.form.get('datos_centro', 'null'))
            if not isinstance(data, dict):
                raise ValueError('Datos de centro invalidos.')
            if set(request.files) != {'documento_cese'} or len(request.files.getlist('documento_cese')) != 1:
                raise ValueError('Adjunta un solo documento de cese.')
            permiso = autorizar_documento_cese('centros')
            if permiso:
                return jsonify(message=permiso[0]), permiso[1]
            if (data.get('estado') or '').strip().lower() != 'cese':
                raise ValueError('El documento solo puede adjuntarse si el centro esta en cese.')
            if not _parse_date(data.get('fecha_cese') or data.get('fecha_termino')):
                raise ValueError('Indica una fecha de termino por cese valida.')
            preparado = preparar_documento_cese(request.files['documento_cese'])
        except LectorPDFNoDisponible as error:
            return jsonify(message=str(error)), 503
        except (ValueError, TypeError) as error:
            return jsonify(message=str(error)), 400
        # Solo bloquea centros, sin las relaciones eager con outer joins.
        Centro.query.with_entities(Centro.id_centro).filter_by(id_centro=id_centro).with_for_update(of=Centro).first()
    else:
        data = request.get_json()
    centro = Centro.query.get(id_centro)

    if not centro:
        return jsonify({"message": "Centro no encontrado"}), 404

    nuevo_documento = anterior_documento = None
    # Validacion de cliente_id y razon_social_id
    try:
        estado_anterior = centro.estado
        if data.get('cliente_id'):
            cliente_existente = Cliente.query.get(data['cliente_id'])
            if not cliente_existente:
                return jsonify({"message": "Cliente no encontrado"}), 404
            centro.cliente_id = data['cliente_id']

        if data.get('razon_social_id'):
            razon_social_existente = RazonSocial.query.get(data['razon_social_id'])
            if not razon_social_existente:
                return jsonify({"message": "Razon social no encontrada"}), 404
            centro.razon_social_id = data['razon_social_id']

        # Actualizacion de los demas campos
        centro.nombre = data.get('nombre', centro.nombre)
        centro.nombre_ponton = data.get('nombre_ponton', centro.nombre_ponton)
        centro.ubicacion = data.get('ubicacion', centro.ubicacion)
        centro.correo_centro = data.get('correo_centro', centro.correo_centro)
        centro.area = data.get('area', centro.area)
        centro.telefono = data.get('telefono', centro.telefono)
        nueva_fecha_instalacion = _parse_date(data.get('fecha_instalacion'))
        centro.fecha_instalacion = nueva_fecha_instalacion or centro.fecha_instalacion
        centro.fecha_activacion = _parse_date(data.get('fecha_activacion')) or centro.fecha_activacion
        fecha_cese_form = _parse_date(data.get('fecha_cese'))
        centro.fecha_termino = fecha_cese_form or _parse_date(data.get('fecha_termino')) or centro.fecha_termino
        centro.cantidad_radares = data.get('cantidad_radares', centro.cantidad_radares)
        centro.cantidad_camaras = data.get('cantidad_camaras', centro.cantidad_camaras)
        centro.base_tierra = data.get('base_tierra', centro.base_tierra)
        centro.respaldo_adicional = data.get('respaldo_adicional', centro.respaldo_adicional)
        centro.valor_contrato = data.get('valor_contrato', centro.valor_contrato)
        centro.estado = data.get('estado', centro.estado)
        if 'es_central' in data:
            centro.es_central = bool(data.get('es_central'))

        cese = _registrar_cese_automatico(centro, data, estado_anterior)
        if preparado:
            nuevo_documento, anterior_documento = escribir_documento_cese(cese, preparado)

        fecha_sync = nueva_fecha_instalacion or centro.fecha_instalacion
        if fecha_sync:
            _sincronizar_instalacion(centro.id_centro, fecha_sync, confirmar=False)
        # Centro, fecha y documento quedan confirmados en una sola transaccion.
        db.session.commit()
        limpiar_documento_cese(anterior_documento)
        return jsonify({"message": "Centro actualizado exitosamente"}), 200

    except Exception as e:
        db.session.rollback()
        limpiar_documento_cese(nuevo_documento)
        print(f"Error al actualizar el centro {id_centro}: {e}")
        return jsonify({"message": f"Error al actualizar el centro: {str(e)}"}), 500

# Ruta para eliminar un centro
@centros_blueprint.route('/<int:id_centro>', methods=['DELETE'])
def eliminar_centro(id_centro):
    try:
        centro = Centro.query.filter_by(id_centro=id_centro).with_for_update(of=Centro).first()
        if not centro:
            return jsonify({"message": "Centro no encontrado"}), 404
        referencias = referencias_centro(id_centro)
        if referencias:
            db.session.rollback()
            etiquetas = {'actividades': 'actividades', 'soporte': 'soportes', 'equipos_ip': 'equipos',
                         'armados': 'armados', 'conexiones_especiales': 'conexiones', 'instalaciones_nuevas': 'instalaciones'}
            detalle = ', '.join(f"{r['total']} {etiquetas.get(r['tabla'], r['tabla'].replace('_', ' '))}" for r in referencias)
            return jsonify({'message': 'No puedes eliminar este centro: conserva registros relacionados (' + detalle + '). Se debe conservar su historial.',
                            'referencias': referencias}), 409
        db.session.delete(centro)
        db.session.commit()
        return jsonify({"message": "Centro eliminado exitosamente"}), 200
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({'message': 'No se pudo eliminar el centro. No se modificaron sus registros.'}), 409

# Ruta para buscar detalle un centro equipos y team any
@centros_blueprint.route('/detalles', methods=['GET'])
def obtener_detalles_centro():
    centro_id = request.args.get('centro_id', type=int)
    nombre_centro = request.args.get('nombre', type=str)

    if not centro_id and not nombre_centro:
        return jsonify({"error": "Centro (id o nombre) es requerido"}), 400

    centro = None
    if centro_id:
        centro = Centro.query.get(centro_id)
    elif nombre_centro:
        nombre_limpio = nombre_centro.strip()
        centro = Centro.query.filter(func.lower(Centro.nombre) == nombre_limpio.lower()).first()
        if not centro:
            centro = Centro.query.filter(Centro.nombre.ilike(f'%{nombre_limpio}%')).first()

    if not centro:
        return jsonify({"error": "Centro no encontrado"}), 404

    # Si el centro existe, devuelve sus datos
    equipos = EquiposIP.query.filter_by(centro_id=centro.id_centro).all()
    conexiones = ConexionesEspeciales.query.filter_by(centro_id=centro.id_centro).all()
    
    centro_data = {
        "id_centro": centro.id_centro,
        "nombre": centro.nombre,
        "nombre_ponton": centro.nombre_ponton,
        "cliente": centro.cliente.nombre if centro.cliente else None,
        "estado": centro.estado,
        "es_central": bool(centro.es_central),
        "equipos": [
            {
                "id_equipo": equipo.id_equipo,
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
        ],
        "conexiones": [
            {
                "id": conexion.id,
                "nombre": conexion.nombre,
                "numero_conexion": conexion.numero_conexion
            } for conexion in conexiones
        ]
    }
    return jsonify(centro_data), 200
