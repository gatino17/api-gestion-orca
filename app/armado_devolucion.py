"""Physical receipt of an uninstalled assembly; never a withdrawal from an installed center."""
import hashlib
import json
from datetime import datetime

from sqlalchemy import MetaData, Table, func, inspect, or_, select
from sqlalchemy.orm import lazyload

from .database import db
from .models import (Armado, ArmadoDevolucion, ArmadoGuiaSalida, ArmadoMaterial,
                     BodegaInventarioEquipo, BodegaMaterialDevuelto, Centro,
                     ConexionesEspeciales, EquiposIP, ReservaEquipoTrabajo)
from .armado_destino import CambioDestinoError, bloqueo_cambio
from .armado_seguimiento import clave_bulto, hoy_chile
from .reservas_equipos import bloquear_serie_reserva, normalizar_serie


DEVUELTO = 'devuelto_bodega'
CONDICIONES = {'Operativo', 'Requiere revision'}


def serializar_devolucion(registro):
    return dict(id_devolucion=registro.id_devolucion, armado_id=registro.armado_id,
                centro_id=registro.centro_id, centro=registro.centro_nombre, cliente=registro.cliente_nombre,
                motivo=registro.motivo, recibido_por=registro.recibido_por_nombre,
                fecha=registro.fecha.isoformat() + 'Z', detalle=json.loads(registro.detalle_json))


def _fila(obj):
    return {col.name: getattr(obj, col.name) for col in obj.__table__.columns}


def _snapshot(armado):
    equipos = EquiposIP.query.filter_by(centro_id=armado.centro_id).order_by(EquiposIP.id_equipo).all()
    materiales = ArmadoMaterial.query.filter_by(armado_id=armado.id_armado).order_by(ArmadoMaterial.id_material).all()
    conexiones = ConexionesEspeciales.query.filter_by(centro_id=armado.centro_id).order_by(ConexionesEspeciales.id).all()
    guias = ArmadoGuiaSalida.query.filter_by(armado_id=armado.id_armado).order_by(ArmadoGuiaSalida.id_guia_salida).all()
    return dict(armado=_fila(armado), equipos=[_fila(e) for e in equipos],
                materiales=[_fila(m) for m in materiales], conexiones=[_fila(c) for c in conexiones],
                guias=[_fila(g) for g in guias])


def _json(datos):
    return json.dumps(datos, default=str, ensure_ascii=True, sort_keys=True)


def _version(datos):
    return hashlib.sha256(_json(datos).encode()).hexdigest()


def _fisico(item):
    return str(item.get('estado_registro') or '').strip().lower() not in {'no_aplica', 'pendiente'}


def _serie(valor):
    return normalizar_serie(valor) if str(valor or '').strip().lower() not in {'n/a', 'na', 'no aplica', '0'} else None


def _contenido(datos):
    equipos, materiales = [], []
    for e in datos['equipos']:
        if not _fisico(e):
            continue
        if _serie(e['numero_serie']):
            equipos.append(e)
        elif clave_bulto(e['caja']):
            materiales.append(dict(origen='equipo_sin_serie', item_id=e['id_equipo'], nombre=e['nombre'], cantidad='1', caja=e['caja']))
    materiales.extend(dict(origen='material', item_id=m['id_material'], nombre=m['nombre'],
                          cantidad=str(m['cantidad']), caja=m['caja']) for m in datos['materiales']
                      if _fisico(m) and m['cantidad'] and m['cantidad'] > 0)
    return equipos, materiales


def _total_bultos(datos):
    armado = datos['armado']
    try:
        cajas = json.loads(armado['cajas_estado_json'] or '{}')
        if not isinstance(cajas, (dict, list)):
            cajas = {}
    except (TypeError, ValueError):
        cajas = {}
    claves = {c for c in (clave_bulto(v) for v in cajas) if c}
    if not claves:
        claves = {c for c in (clave_bulto(e['caja']) for e in [*datos['equipos'], *datos['materiales']]) if c}
    return len(claves) or int(armado['total_cajas_manual'] or 0)


def preparar_devolucion(armado):
    registro = ArmadoDevolucion.query.filter_by(armado_id=armado.id_armado).first()
    if registro:
        return dict(devolucion=serializar_devolucion(registro))
    datos = _snapshot(armado)
    equipos, materiales = _contenido(datos)
    bloqueo = bloqueo_cambio(armado)
    if armado.estado != 'finalizado':
        bloqueo = 'Solo se pueden devolver armados finalizados.'
    elif not datos['guias']:
        bloqueo = 'Esta etapa requiere un despacho cancelado, en espera.'
    elif not equipos and not materiales:
        bloqueo = 'El armado no tiene contenido fisico para recibir.'
    return dict(armado_id=armado.id_armado, centro_id=armado.centro_id,
                centro=armado.centro.nombre, cliente=armado.centro.cliente.nombre if armado.centro.cliente else '',
                version=_version(datos), total_bultos=_total_bultos(datos),
                equipos=equipos, materiales=materiales, bloqueo=bloqueo, devolucion=None)


def _validar_referencias(equipos):
    # Refuse removal of live center rows if any unrelated workflow still depends on them.
    ids = [e.id_equipo for e in equipos]
    if not ids:
        return
    conexion = db.session.connection()
    metadata = MetaData()
    for (_, nombre), claves in inspect(conexion).get_multi_foreign_keys().items():
        if nombre == ReservaEquipoTrabajo.__tablename__:
            continue
        columnas = {c for fk in claves if fk['referred_table'] == 'equipos_ip'
                    and fk['referred_columns'] == ['id_equipo'] for c in fk['constrained_columns']}
        if columnas:
            tabla = Table(nombre, metadata, autoload_with=conexion, resolve_fks=False)
            if db.session.execute(select(func.count()).select_from(tabla).where(
                    or_(*(tabla.c[c].in_(ids) for c in columnas)))).scalar_one():
                raise CambioDestinoError('Hay equipos vinculados a otros movimientos o informes. Revisa su trazabilidad antes de devolver.')


def recibir_completo(armado_id, datos, usuario):
    if not isinstance(datos, dict) or datos.get('recepcion_fisica') is not True:
        raise CambioDestinoError('Confirma que recibiste fisicamente todo el contenido en bodega.', 400)
    motivo = datos.get('motivo')
    if not isinstance(motivo, str) or not motivo.strip() or len(motivo.strip()) > 2000:
        raise CambioDestinoError('Indica el motivo de devolucion (maximo 2000 caracteres).', 400)
    armado = db.session.get(Armado, armado_id)
    if not armado:
        raise CambioDestinoError('Armado no encontrado.', 404)
    Centro.query.options(lazyload('*')).filter_by(id_centro=armado.centro_id).with_for_update(of=Centro).first()
    armado = Armado.query.filter_by(id_armado=armado_id).with_for_update(of=Armado).populate_existing().one()
    anterior = ArmadoDevolucion.query.filter_by(armado_id=armado_id).first()
    if anterior:
        return anterior  # Retry after a lost response must not credit stock twice.
    equipos = EquiposIP.query.filter_by(centro_id=armado.centro_id).order_by(EquiposIP.id_equipo).with_for_update().all()
    materiales = ArmadoMaterial.query.filter_by(armado_id=armado_id).with_for_update().all()
    conexiones = ConexionesEspeciales.query.filter_by(centro_id=armado.centro_id).with_for_update().all()
    vista = preparar_devolucion(armado)
    if vista['bloqueo']:
        raise CambioDestinoError(vista['bloqueo'])
    if datos.get('version') != vista['version'] or str(datos.get('centro_id')) != str(armado.centro_id):
        raise CambioDestinoError('El armado cambio desde que abriste la ventana. Cierra y vuelve a revisar la devolucion.')
    condiciones = datos.get('condiciones')
    ids = {str(e['id_equipo']) for e in vista['equipos']}
    if (not isinstance(condiciones, dict) or set(condiciones) != ids
            or any(c not in CONDICIONES for c in condiciones.values())):
        raise CambioDestinoError('Indica el estado de recepcion de cada equipo.', 400)
    condicion_materiales = datos.get('condicion_materiales')
    if condicion_materiales not in CONDICIONES:
        raise CambioDestinoError('Indica el estado de recepcion de los materiales.', 400)
    snapshot = _snapshot(armado)
    _validar_referencias(equipos)
    for serie in sorted({_serie(e['numero_serie']) for e in vista['equipos']}):
        bloquear_serie_reserva(serie)
    series = [_serie(e['numero_serie']) for e in vista['equipos']]
    if len(series) != len(set(series)):
        raise CambioDestinoError('Hay series repetidas en el armado. Corrigelas antes de devolver.')
    otras = EquiposIP.query.filter(EquiposIP.centro_id != armado.centro_id,
        func.lower(func.trim(EquiposIP.numero_serie)).in_(series)).first() if series else None
    if otras:
        raise CambioDestinoError(f'La serie {otras.numero_serie} tambien esta registrada en otro centro. Revisa la ubicacion real.')
    reservas = ReservaEquipoTrabajo.query.filter(or_(ReservaEquipoTrabajo.armado_id == armado_id,
        ReservaEquipoTrabajo.equipo_aplicado_id.in_([e.id_equipo for e in equipos]))).with_for_update().all()
    if any(r.estado in {'reservado', 'aplicado'} and r.armado_id != armado_id for r in reservas):
        raise CambioDestinoError('Un equipo esta vinculado a la reserva de otro trabajo. Revisala antes de devolver.')
    snapshot['reservas'] = [_fila(r) for r in reservas]
    snapshot['inventario_anterior'] = []
    comprometidos = BodegaInventarioEquipo.query.filter(
        BodegaInventarioEquipo.estado_asignacion == 'asignado_armado',
        BodegaInventarioEquipo.observacion_asignacion.in_([f'Armado {armado_id}', f'Armado {armado_id} - {vista["centro"]}'])
    ).with_for_update().all()
    if any(_serie(item.numero_serie) not in series for item in comprometidos):
        raise CambioDestinoError('Hay stock asignado a este armado que no coincide con sus series. Revisa la planilla antes de devolver todo.')
    ahora = datetime.utcnow()
    registro = ArmadoDevolucion(armado_id=armado_id, centro_id=armado.centro_id,
        centro_nombre=vista['centro'], cliente_nombre=vista['cliente'], motivo=motivo.strip(),
        recibido_por_id=usuario.id, recibido_por_nombre=usuario.name, fecha=ahora, detalle_json='{}')
    db.session.add(registro)
    db.session.flush()
    recibidos = []
    for e in vista['equipos']:
        serie = _serie(e['numero_serie'])
        stock = BodegaInventarioEquipo.query.filter(func.lower(func.trim(BodegaInventarioEquipo.numero_serie)) == serie).with_for_update().all()
        if len(stock) > 1:
            raise CambioDestinoError(f'La serie {e["numero_serie"]} esta duplicada en bodega. No se modifico su inventario.')
        item = stock[0] if stock else None
        if item:
            snapshot['inventario_anterior'].append({k: v for k, v in _fila(item).items() if k != 'imagen_base64'})
        reserva_propia = next((r for r in reservas if r.bodega_equipo_id == getattr(item, 'id_bodega_equipo', None)
                               and r.armado_id == armado_id and r.estado == 'aplicado'), None) if item else None
        if item and item.estado_asignacion not in {'asignado_armado', 'en_bodega'}:
            raise CambioDestinoError(f'La serie {e["numero_serie"]} esta asignada a otro proceso. Revisa antes de recibir.')
        if item and item.estado_asignacion == 'asignado_armado' and not reserva_propia and item.observacion_asignacion not in {
                f'Armado {armado_id}', f'Armado {armado_id} - {vista["centro"]}'}:
            raise CambioDestinoError(f'La serie {e["numero_serie"]} figura asignada a otro armado.')
        reserva_otra = ReservaEquipoTrabajo.query.filter(
            ReservaEquipoTrabajo.estado == 'reservado', ReservaEquipoTrabajo.armado_id.is_distinct_from(armado_id),
            or_(ReservaEquipoTrabajo.serie_normalizada == serie,
                ReservaEquipoTrabajo.bodega_equipo_id == (item.id_bodega_equipo if item else -1))).first()
        if reserva_otra:
            raise CambioDestinoError(f'La serie {e["numero_serie"]} tiene otra reserva activa.')
        if not item:
            codigo = str(e['codigo'] or '').strip()
            if not _serie(codigo):
                codigo = e['numero_serie'].strip()
            if BodegaInventarioEquipo.query.filter(func.lower(func.trim(BodegaInventarioEquipo.codigo)) == codigo.lower()).first():
                raise CambioDestinoError(f'El codigo {codigo} ya pertenece a otro equipo de bodega.')
            item = BodegaInventarioEquipo(numero_serie=e['numero_serie'].strip(), codigo=codigo,
                equipo_nombre=e['nombre'], fecha_ingreso=hoy_chile())
            db.session.add(item)
        item.estado_asignacion, item.ubicacion = 'en_bodega', 'Bodega central'
        item.estado_equipo = condiciones[str(e['id_equipo'])]
        item.tecnico_asignado_id = item.tecnico_asignado_nombre = None
        item.fecha_devolucion = ahora
        item.observacion_devolucion = f'Devolucion completa del armado #{armado_id}: {motivo.strip()}'
        db.session.flush()
        recibidos.append(dict(equipo_id=e['id_equipo'], bodega_equipo_id=item.id_bodega_equipo,
                              nombre=e['nombre'], numero_serie=e['numero_serie'], estado=item.estado_equipo))
    stock_materiales = []
    for m in vista['materiales']:
        stock = BodegaMaterialDevuelto(devolucion_id=registro.id_devolucion, nombre=m['nombre'],
            cantidad=m['cantidad'], estado=condicion_materiales)
        db.session.add(stock)
        db.session.flush()
        stock_materiales.append(dict(**m, id_material_bodega=stock.id_material_bodega, estado=stock.estado))
    for reserva in reservas:
        if reserva.estado in {'reservado', 'aplicado'} and reserva.armado_id == armado_id:
            reserva.estado, reserva.fecha_cancelacion = 'cancelado', ahora
            reserva.motivo_cancelacion = f'Devolucion completa del armado #{armado_id}: {motivo.strip()}'
            reserva.cancelado_por_nombre = usuario.name
        reserva.equipo_aplicado_id = None
    db.session.flush()
    # Preserve complete original rows in the immutable receipt; release only their live center association.
    for e in equipos:
        db.session.delete(e)
    for m in materiales:
        db.session.delete(m)
    for c in conexiones:
        db.session.delete(c)
    registro.detalle_json = _json(dict(original=snapshot, total_bultos=vista['total_bultos'],
                                      equipos_recibidos=recibidos, materiales_recibidos=stock_materiales,
                                      reservas_liberadas=[r.id_reserva for r in reservas if r.armado_id == armado_id]))
    armado.estado = DEVUELTO
    db.session.flush()
    return registro
