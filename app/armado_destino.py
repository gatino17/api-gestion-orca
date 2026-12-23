import json

from sqlalchemy import MetaData, Table, func, inspect, or_, select
from sqlalchemy.orm import lazyload

from .database import db
from .models import (Actividad, ActaEntrega, Armado, ArmadoActividadInstalacion,
                     ArmadoCambioDestino, ArmadoGuiaSalida, ArmadoInstalacionConfirmada,
                     ArmadoMaterial, ArmadoObservacionImagen, BodegaInventarioEquipo, Centro, ConexionesEspeciales,
                     EquiposIP, InstalacionNueva, MantencionTerreno, PermisoTrabajo, ReservaEquipoTrabajo, RetiroTerreno)


class CambioDestinoError(ValueError):
    def __init__(self, mensaje, status=409):
        super().__init__(mensaje)
        self.status = status


def serializar_cambio(cambio):
    return dict(id_cambio=cambio.id_cambio, armado_id=cambio.armado_id,
                centro_origen_id=cambio.centro_origen_id, centro_destino_id=cambio.centro_destino_id,
                origen=cambio.origen_nombre, destino=cambio.destino_nombre, cliente=cambio.cliente_nombre,
                motivo=cambio.motivo, responsable=cambio.usuario_nombre,
                fecha=cambio.fecha.isoformat() + 'Z', detalle=json.loads(cambio.detalle_json))


def _tiene_informes_operativos(centro_id):
    return bool(ActaEntrega.query.filter_by(centro_id=centro_id).first()
                or PermisoTrabajo.query.filter_by(centro_id=centro_id).first()
                or MantencionTerreno.query.filter_by(centro_id=centro_id).first()
                or RetiroTerreno.query.filter_by(centro_id=centro_id).first()
                or InstalacionNueva.query.filter(InstalacionNueva.centro_id == centro_id,
                                                 InstalacionNueva.documento_acta.isnot(None),
                                                 InstalacionNueva.documento_acta != '').first())


def bloqueo_cambio(armado):
    if armado.estado == 'devuelto_bodega':
        return 'El armado ya fue devuelto a bodega. Su contenido solo se conserva como historial.'
    guias = ArmadoGuiaSalida.query.filter_by(armado_id=armado.id_armado).all()
    if any(g.fecha_recepcion_centro or str(g.estado or '').strip().lower() != 'cancelado' for g in guias):
        return 'El armado tiene un despacho vigente o recepcionado. No puedes cambiar su destino.'
    if db.session.get(ArmadoInstalacionConfirmada, armado.id_armado):
        return 'La instalacion del armado ya esta confirmada.'
    if ActaEntrega.query.filter_by(armado_id=armado.id_armado).first():
        return 'El armado ya tiene un acta de instalacion. No se trasladan trabajos instalados.'
    if Armado.query.filter(Armado.centro_id == armado.centro_id, Armado.id_armado != armado.id_armado).first():
        return 'El origen tiene mas de un armado. Se requiere revisar a que planilla pertenecen sus equipos.'
    # Equipment belongs to the center, not to a particular assembly. Do not move installed stock.
    if _tiene_informes_operativos(armado.centro_id):
        return 'El centro de origen tiene informes operativos. Se requiere revisar sus equipos antes de trasladar.'
    actividades = db.session.query(Actividad).join(ArmadoActividadInstalacion).filter(
        ArmadoActividadInstalacion.armado_id == armado.id_armado).all()
    if any(str(a.estado or '').strip().lower() not in {'cancelado', 'cancelada', 'anulado', 'anulada'} for a in actividades):
        return 'Primero cancela en Calendario la actividad de instalacion vinculada. Despues programa la del nuevo centro.'
    return None


def preparar_cambio(armado):
    centro = db.session.get(Centro, armado.centro_id)
    destinos = Centro.query.filter(Centro.cliente_id == centro.cliente_id,
                                  Centro.id_centro != centro.id_centro,
                                  func.lower(func.trim(Centro.estado)) == 'activo').order_by(Centro.nombre).all()
    historial = ArmadoCambioDestino.query.filter_by(armado_id=armado.id_armado).order_by(ArmadoCambioDestino.id_cambio.desc()).all()
    return dict(armado_id=armado.id_armado,
                origen=dict(id_centro=centro.id_centro, nombre=centro.nombre,
                            cliente=centro.cliente.nombre if centro.cliente else ''),
                destinos=[dict(id_centro=c.id_centro, nombre=c.nombre, estado=c.estado,
                               cliente=c.cliente.nombre if c.cliente else '') for c in destinos],
                resumen=dict(equipos=EquiposIP.query.filter_by(centro_id=centro.id_centro).count(),
                             materiales=ArmadoMaterial.query.filter_by(armado_id=armado.id_armado).count(),
                             adjuntos=ArmadoObservacionImagen.query.filter_by(armado_id=armado.id_armado).count()),
                bloqueo=bloqueo_cambio(armado), historial=[serializar_cambio(c) for c in historial])


def cambiar_destino(armado_id, datos, usuario):
    if not isinstance(datos, dict):
        raise CambioDestinoError('Indica el centro de destino y el motivo.', 400)
    try:
        origen_id, destino_id = int(datos.get('centro_origen_id')), int(datos.get('centro_destino_id'))
        if isinstance(datos.get('centro_origen_id'), bool) or isinstance(datos.get('centro_destino_id'), bool):
            raise ValueError()
    except (ValueError, TypeError):
        raise CambioDestinoError('Indica los centros de origen y destino validos.', 400)
    motivo = datos.get('motivo')
    if not isinstance(motivo, str) or not motivo.strip() or len(motivo.strip()) > 2000:
        raise CambioDestinoError('Indica el motivo del cambio (maximo 2000 caracteres).', 400)
    if origen_id == destino_id:
        raise CambioDestinoError('El destino debe ser diferente del centro actual.', 400)
    # Lock centers in a stable order; OF avoids locking nullable eager outer joins on PostgreSQL.
    centros = Centro.query.options(lazyload('*')).filter(Centro.id_centro.in_([origen_id, destino_id])).order_by(
        Centro.id_centro).with_for_update(of=Centro).all()
    por_id = {c.id_centro: c for c in centros}
    if len(por_id) != 2:
        raise CambioDestinoError('No se encontraron ambos centros.', 404)
    armado = Armado.query.filter_by(id_armado=armado_id).with_for_update(of=Armado).populate_existing().first()
    if not armado:
        raise CambioDestinoError('Armado no encontrado.', 404)
    if armado.centro_id != origen_id:
        raise CambioDestinoError('El destino del armado cambio. Cierra esta ventana y vuelve a consultar.')
    origen, destino = por_id[origen_id], por_id[destino_id]
    if origen.cliente_id != destino.cliente_id:
        raise CambioDestinoError('Por seguridad, el destino debe pertenecer al mismo cliente.')
    if str(destino.estado or '').strip().lower() != 'activo':
        raise CambioDestinoError('El centro de destino debe estar activo.')
    bloqueo = bloqueo_cambio(armado)
    if bloqueo:
        raise CambioDestinoError(bloqueo)
    if (Armado.query.filter_by(centro_id=destino_id).first()
            or EquiposIP.query.filter_by(centro_id=destino_id).first()
            or ConexionesEspeciales.query.filter_by(centro_id=destino_id).first()
            or _tiene_informes_operativos(destino_id)):
        raise CambioDestinoError('El destino ya tiene armado, equipos, conexiones o informes. No se combinaran planillas.')
    equipos = EquiposIP.query.filter_by(centro_id=origen_id).order_by(EquiposIP.id_equipo).with_for_update().all()
    conexiones = ConexionesEspeciales.query.filter_by(centro_id=origen_id).with_for_update().all()
    reservas = ReservaEquipoTrabajo.query.filter_by(armado_id=armado_id).with_for_update().all()
    bodega = BodegaInventarioEquipo.query.filter(
        BodegaInventarioEquipo.estado_asignacion == 'asignado_armado',
        BodegaInventarioEquipo.observacion_asignacion.in_([f'Armado {armado_id}', f'Armado {armado_id} - {origen.nombre}'])
    ).with_for_update().all()
    detalle = dict(equipos=[e.id_equipo for e in equipos],
                   materiales=[m.id_material for m in ArmadoMaterial.query.filter_by(armado_id=armado_id).all()],
                   adjuntos=[a.id_imagen for a in ArmadoObservacionImagen.query.filter_by(armado_id=armado_id).all()],
                   conexiones=[c.id for c in conexiones], reservas=[r.id_reserva for r in reservas],
                   inventario_bodega=[b.id_bodega_equipo for b in bodega],
                   guias_canceladas=[g.id_guia_salida for g in ArmadoGuiaSalida.query.filter_by(armado_id=armado_id).all()],
                   cajas_estado=armado.cajas_estado_json, total_cajas_manual=armado.total_cajas_manual)
    for equipo in equipos:
        equipo.centro_id = destino_id
    for conexion in conexiones:
        conexion.centro_id = destino_id
    cliente = destino.cliente.nombre if destino.cliente else ''
    for reserva in reservas:
        if reserva.estado in {'reservado', 'aplicado'}:
            reserva.centro_nombre, reserva.cliente_nombre = destino.nombre, cliente
    for equipo_bodega in bodega:
        equipo_bodega.observacion_asignacion = f'Armado {armado_id} - {destino.nombre}'
    armado.centro_id = destino_id
    cambio = ArmadoCambioDestino(armado_id=armado_id, centro_origen_id=origen_id, centro_destino_id=destino_id,
                                origen_nombre=origen.nombre, destino_nombre=destino.nombre, cliente_nombre=cliente,
                                motivo=motivo.strip(), usuario_id=usuario.id, usuario_nombre=usuario.name,
                                detalle_json=json.dumps(detalle, ensure_ascii=True))
    db.session.add(cambio)
    db.session.flush()
    return cambio


def referencias_centro(centro_id):
    conexion = db.session.connection()
    inspector = inspect(conexion)
    existentes = set(inspector.get_table_names())
    por_tabla = {}
    for tabla in db.metadata.tables.values():
        if tabla.name not in existentes:
            continue
        columnas = {fk.parent.name for fk in tabla.foreign_keys
                    if fk.column.table.name == 'centros' and fk.column.name == 'id_centro'}
        if columnas:
            por_tabla[tabla.name] = (tabla, columnas)
    # Include legacy tables outside the ORM, including ON DELETE CASCADE references.
    metadata = MetaData()
    for (_, nombre), claves in inspector.get_multi_foreign_keys().items():
        columnas = {columna for fk in claves if fk['referred_table'] == 'centros'
                    and fk['referred_columns'] == ['id_centro'] for columna in fk['constrained_columns']}
        if columnas:
            if nombre not in por_tabla:
                por_tabla[nombre] = (Table(nombre, metadata, autoload_with=conexion, resolve_fks=False), set())
            por_tabla[nombre][1].update(columnas)
    referencias = []
    for nombre, (tabla, columnas) in sorted(por_tabla.items()):
        total = db.session.execute(select(func.count()).select_from(tabla).where(
            or_(*(tabla.c[c] == centro_id for c in columnas)))).scalar_one()
        if total:
            referencias.append(dict(tabla=nombre, total=total))
    return referencias


def validar_contexto_armado(armado_id, centro_id):
    Centro.query.filter_by(id_centro=centro_id).with_for_update(of=Centro).first()
    if not armado_id:
        armados = Armado.query.filter_by(centro_id=centro_id).all()
        if armados and all(a.estado == 'devuelto_bodega' for a in armados):
            return 'Este armado fue devuelto a bodega. Actualiza la aplicacion antes de registrar equipos.'
        return None
    armado = Armado.query.filter_by(id_armado=armado_id).with_for_update(of=Armado).populate_existing().first()
    if armado and armado.estado == 'devuelto_bodega':
        return 'Este armado fue devuelto a bodega y es solo historial. No se pueden registrar equipos.'
    if not armado or str(armado.centro_id) != str(centro_id):
        return 'El armado cambio de destino o ya no existe. Actualiza la planilla antes de guardar.'
    return None
