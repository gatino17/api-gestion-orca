from flask import Blueprint, request, jsonify, current_app
from ..models import ActaEntrega, Armado, ArmadoParticipacion, ArmadoMaterial, ArmadoGuiaSalida, Centro, Cliente, User, EquiposIP, RetiroTerreno, RetiroTerrenoEquipo
from ..models import ArmadoCajaMovimiento
from ..database import db
from ..socketio_ext import emit_armado_event, emit_actividad_event
from ..asignacion_correo import notificar_asignacion, usuario_para_aviso
from ..armado_destino import CambioDestinoError, cambiar_destino, preparar_cambio, serializar_cambio
from ..armado_devolucion import DEVUELTO, preparar_devolucion, recibir_completo, serializar_devolucion
from ..models import ArmadoDevolucion, BodegaMaterialDevuelto
from datetime import datetime
from collections import defaultdict
from types import SimpleNamespace
import unicodedata
import jwt
import re
import json
from sqlalchemy import and_, or_, func
from sqlalchemy.orm import joinedload, selectinload
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from ..models import ArmadoInstalacionConfirmada, ArmadoActividadInstalacion, Actividad
from ..armado_seguimiento import (hoy_chile, resumen_despacho, puede_confirmar_instalacion, clave_bulto,
                                serializar_instalacion, actividad_instalacion_vigente, serializar_asignacion,
                                instalacion_desde_informe)

armados_blueprint = Blueprint('armados', __name__)


@armados_blueprint.before_request
def proteger_armado_devuelto():
    if request.method not in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        return None
    if request.endpoint == 'armados.cambiar_destino_armado':
        return None  # This operation locks both centers in ascending order itself.
    argumentos = request.view_args or {}
    datos = request.get_json(silent=True)
    armado_id = argumentos.get('id_armado') or (datos.get('armado_id') if isinstance(datos, dict) else None)
    if not armado_id and argumentos.get('id_guia_salida'):
        guia = db.session.get(ArmadoGuiaSalida, argumentos['id_guia_salida'])
        armado_id = guia.armado_id if guia else None
    if armado_id:
        try:
            armado_id = int(armado_id)
        except (TypeError, ValueError):
            return jsonify({'message': 'armado_id invalido.'}), 400
        armado = db.session.get(Armado, armado_id)
        if armado:
            # Same lock order as destination changes and physical receipts.
            Centro.query.filter_by(id_centro=armado.centro_id).with_for_update(of=Centro).first()
            armado = Armado.query.filter_by(id_armado=armado_id).populate_existing().with_for_update(of=Armado).first()
            if armado.estado == DEVUELTO and request.endpoint != 'armados.devolver_armado_completo':
                return jsonify({'message': 'El armado fue devuelto a bodega y es solo historial.'}), 409
    if isinstance(datos, dict) and datos.get('estado') == DEVUELTO:
        return jsonify({'message': 'Usa Devolver a bodega y confirma su recepcion fisica.'}), 400
    return None


SECRET_KEY = "remoto753524"
EQUIPOS_MIGRADOS_A_MATERIALES = {"bandeja rack - tornillos"}
EQUIPOS_POR_CANTIDAD = {
    "mouse",
    "teclado",
    "parlantes",
    "sensor magnetico",
    "sensor magnetico respaldo",
    "sensor magnetico cargador",
    "baliza interior",
    "bocina interior",
    "baliza exterior",
    "bocina exterior",
    "foco led 150w",
    "foco led 50w",
}
SINONIMOS_EQUIPOS = {
    "ip pc": "pc",
    "ip pc nvr": "pc",
    "puerta de enlace": "router",
    "router (puerta de enlace)": "router",
    "mastil": "mastil",
    "switch cisco + adaptador": "switch (cisco)",
    "switch cisco": "switch (cisco)",
    "baliza exterior 1": "baliza exterior",
    "baliza exterior 2": "baliza exterior",
    "bocina exterior 1": "bocina exterior",
    "bocina exterior 2": "bocina exterior",
    "foco led 1 150w": "foco led 150w",
    "foco led 2 150w": "foco led 150w",
    "foco led 1 50w": "foco led 50w",
    "foco led 2 50w": "foco led 50w",
}
EQUIPOS_PREDEF = [
    "PC",
    "Router",
    "Switch",
    "Switch (Cisco)",
    "Switch raqueable",
    "Switch POE",
    "Mass",
    "Netio",
    "Monitor",
    "Rack 9U - tuercas - tornillos",
    "Zapatilla Rack (PDU)",
    "PC cliente",
    "Rack 2",
    "Ubiquiti TX",
    "Ubiquiti RX",
    "Pantalla",
    "Parlantes",
    "Sensor Magnetico",
    "Mouse",
    "Teclado",
    "Tablero 1200x800x300",
    "Tablero 1000x600x300",
    "Tablero 750x500x250",
    "Inversor cargador Victron",
    "Panel Victron",
    "Bateria 1",
    "Bateria 2",
    "Bateria 3",
    "Bateria 4",
    "Bateria 5",
    "Bateria 6",
    "Sensor magnetico respaldo",
    "Sensor magnetico cargador",
    "Cargador 1",
    "Cargador 2",
    "Tablero Cargador 750x500x250",
    "Tablero 500x400x200",
    "Baliza Interior",
    "Bocina Interior",
    "Baliza Exterior",
    "Bocina Exterior",
    "Foco led 150W",
    "Foco led 50W",
    "Fuente poder 12V",
    "Axis P8221",
    "Tablero Derivacion (400x300x200)",
    "Radar 1",
    "Radar 2",
    "Cable rj radar 1",
    "Cable rj radar 2",
    "Soporte radar 1",
    "Soporte radar 2",
    "Camara PTZ Laser",
    "Camara PTZ Laser 2",
    "Camara Modulo",
    "Camara Silo 1",
    "Camara Silo 2",
    "Camara Ensinerador",
    "Ensilaje interior",
    "Ensilaje exterior",
    "Camara Popa",
    "Camara acceso 1",
    "Camara acceso 2",
    "Camara acceso 3",
    "Camara acceso 4",
    "Enlace Ubiquiti",
    "UPS online",
    "Tablero Camara (500x700x250)",
    "Poe Power 1",
    "Poe Power 2",
    "Poe Power 3",
    "Poe Power 4",
    "Poe Power 5",
    "Switch POE 1",
    "Camara Interior",
    "Switch 1",
    "Switch 2",
    "Switch 3",
    "Switch POE 2",
    "Switch 4",
]


def normalizar_texto(valor):
    texto = (valor or "").strip().lower()
    if not texto:
        return ""
    texto = unicodedata.normalize("NFD", texto)
    return "".join(ch for ch in texto if unicodedata.category(ch) != "Mn")


def normalizar_nombre_material(nombre):
    valor = normalizar_texto(nombre).replace("mesa rack", "mesa respaldo")
    return SINONIMOS_EQUIPOS.get(valor, valor)


def canonizar_nombre_material(nombre):
    texto = (nombre or "").strip()
    if not texto:
        return ""
    normalizado = normalizar_nombre_material(texto)
    if normalizado == "mesa respaldo":
        return "Mesa respaldo"
    if normalizado == "baliza exterior":
        return "Baliza Exterior"
    if normalizado == "bocina exterior":
        return "Bocina Exterior"
    if normalizado == "foco led 150w":
        return "Foco led 150W"
    if normalizado == "foco led 50w":
        return "Foco led 50W"
    return texto


def normalizar_modalidad_salida(valor):
    texto = normalizar_texto(valor).replace(" ", "_")
    if "mano" in texto:
        return "por_mano"
    return "transportista_externo"


def parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def derivar_codigo_desde_serie(serie):
    raw = (serie or "").strip()
    if not raw:
        return None
    solo_numeros = re.sub(r"\D+", "", raw)
    return (solo_numeros[:5] if solo_numeros else raw[:5]) or None


def parse_cajas_estado(raw):
    if raw is None:
        return {}
    data = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except Exception:
            return {}
    if not isinstance(data, dict):
        return {}
    resultado = {}
    for key, value in data.items():
        nombre = str(key or "").strip()
        if not nombre:
            continue
        estado = str(value or "").strip().lower()
        resultado[nombre] = "cerrada" if estado == "cerrada" else "abierta"
    return resultado


def nombre_caja_seguro(value):
    nombre = str(value or "").strip()
    return nombre or "Pendiente de caja"


def clave_caja(value):
    nombre = nombre_caja_seguro(value)
    normalizado = normalizar_texto(nombre)
    match = re.match(r"^caja\s*(\d+)", normalizado)
    if match:
        return f"caja_{int(match.group(1))}"
    return normalizado


def normalizar_lista_cajas(valores):
    resultado = []
    vistos = {}
    for value in (valores or []):
        nombre = nombre_caja_seguro(value)
        clave = clave_caja(nombre)
        if not clave:
            continue
        anterior = vistos.get(clave)
        if anterior is None:
            vistos[clave] = nombre
            resultado.append(nombre)
            continue
        preferido = nombre if len(nombre) > len(anterior) else anterior
        if preferido != anterior:
            idx = resultado.index(anterior)
            resultado[idx] = preferido
            vistos[clave] = preferido
    return resultado


def es_caja_real(value):
    return clave_caja(value) != clave_caja("Pendiente de caja")


def contar_cajas_reales(valores):
    unicas = {clave_caja(value) for value in (valores or []) if clave_caja(value)}
    return len([clave for clave in unicas if clave != clave_caja("Pendiente de caja")])


def normalizar_estado_registro_equipo(value):
    estado = str(value or "").strip().lower()
    if estado == "no_aplica":
        return "no_aplica"
    if estado == "pendiente":
        return "pendiente"
    return "normal"


def normalizar_estado_registro_material(value):
    return normalizar_estado_registro_equipo(value)


def normalizar_nombre_equipo(nombre):
    valor = normalizar_texto(nombre)
    return SINONIMOS_EQUIPOS.get(valor, valor)


def equipo_migrado_a_material(nombre):
    return normalizar_nombre_equipo(nombre) in EQUIPOS_MIGRADOS_A_MATERIALES


def equipo_por_cantidad(nombre):
    return normalizar_nombre_equipo(nombre) in EQUIPOS_POR_CANTIDAD


def cantidad_material_valida(material):
    try:
        return int(float(getattr(material, "cantidad", 0) or 0)) > 0
    except (TypeError, ValueError):
        return False


def construir_resumen_armado_equipos_desde_lista(equipos, materiales=None):
    equipos = [
        e for e in (equipos or [])
        if not equipo_migrado_a_material(e.nombre)
        and not equipo_por_cantidad(e.nombre)
    ]
    materiales_por_nombre = {}
    for material in (materiales or []):
        key = normalizar_nombre_equipo(material.nombre)
        if not key:
            continue
        if key not in materiales_por_nombre:
            materiales_por_nombre[key] = SimpleNamespace(
                nombre=canonizar_nombre_material(material.nombre),
                cantidad=float(getattr(material, "cantidad", 0) or 0),
                estado_registro=getattr(material, "estado_registro", None)
            )
            continue
        acumulado = materiales_por_nombre[key]
        acumulado.cantidad = float(acumulado.cantidad or 0) + float(getattr(material, "cantidad", 0) or 0)
        if normalizar_estado_registro_material(getattr(material, "estado_registro", None)) == "pendiente":
            acumulado.estado_registro = "pendiente"
    mapa = {normalizar_nombre_equipo(e.nombre): e for e in equipos}
    predef_norm = {normalizar_nombre_equipo(nombre) for nombre in EQUIPOS_PREDEF}

    base = []
    for nombre in EQUIPOS_PREDEF:
        key = normalizar_nombre_equipo(nombre)
        found = materiales_por_nombre.get(key) if key in EQUIPOS_POR_CANTIDAD else mapa.get(key)
        base.append(found)

    extras = [e for e in equipos if normalizar_nombre_equipo(e.nombre) not in predef_norm]
    resumen = [e for e in [*base, *extras] if e is not None]
    total = len(EQUIPOS_PREDEF) + len(extras)
    con_serie = 0
    con_cantidad = 0
    no_aplica = 0
    pendientes = 0
    for item in resumen:
        nombre = normalizar_nombre_equipo(getattr(item, "nombre", ""))
        es_cantidad = nombre in EQUIPOS_POR_CANTIDAD
        estado = normalizar_estado_registro_material(getattr(item, "estado_registro", None)) if es_cantidad else normalizar_estado_registro_equipo(getattr(item, "estado_registro", None))
        if estado == "no_aplica":
            no_aplica += 1
            continue
        if estado == "pendiente":
            pendientes += 1
            continue
        if es_cantidad:
            if cantidad_material_valida(item):
                con_cantidad += 1
        elif str(getattr(item, "numero_serie", "") or "").strip():
            con_serie += 1
    resueltos = con_serie + con_cantidad + no_aplica
    porcentaje = round((resueltos / total) * 100) if total else 0
    return {
        "total": total,
        "con_serie": con_serie,
        "con_cantidad": con_cantidad,
        "no_aplica": no_aplica,
        "pendientes": pendientes,
        "resueltos": resueltos,
        "porcentaje": porcentaje,
    }


def calcular_resumen_armado_equipos(centro_id):
    equipos = EquiposIP.query.filter_by(centro_id=centro_id).all()
    return construir_resumen_armado_equipos_desde_lista(equipos)


def construir_detalle_pendientes_armado_desde_lista(equipos, materiales=None):
    equipos = [
        e for e in (equipos or [])
        if not equipo_migrado_a_material(e.nombre)
        and not equipo_por_cantidad(e.nombre)
        and normalizar_estado_registro_equipo(e.estado_registro) == "pendiente"
    ]
    items = [
        {
            "tipo": "equipo",
            "nombre": str(e.nombre or "").strip() or "Equipo",
            "observacion": str(e.observacion_registro or "").strip()
        }
        for e in equipos
    ]
    items.extend(
        {
            "tipo": "material",
            "nombre": str(m.nombre or "").strip() or "Material",
            "observacion": str(m.observacion_registro or "").strip()
        }
        for m in (materiales or [])
        if equipo_por_cantidad(m.nombre)
        and normalizar_estado_registro_material(m.estado_registro) == "pendiente"
    )
    nombres = [item["nombre"] for item in items if item.get("nombre")]
    if not nombres:
        resumen = ""
    elif len(nombres) <= 2:
        resumen = ", ".join(nombres)
    else:
        resumen = f"{', '.join(nombres[:2])} y {len(nombres) - 2} mas"
    return {
        "items": items,
        "resumen": resumen,
    }


def calcular_detalle_pendientes_armado(centro_id):
    equipos = EquiposIP.query.filter_by(centro_id=centro_id).all()
    return construir_detalle_pendientes_armado_desde_lista(equipos)


def emitir_actualizacion_armado(armado_id, tipo="armado"):
    emit_armado_event(
        "armado_updated",
        {"armado_id": armado_id, "tipo": tipo, "ts": datetime.utcnow().isoformat()},
    )


def serializar_guia_salida(guia):
    if not guia:
        return None
    try:
        cajas = json.loads(guia.cajas_json) if guia.cajas_json else []
    except Exception:
        cajas = []
    if not isinstance(cajas, list):
        cajas = []
    cajas = normalizar_lista_cajas(cajas)
    return {
        "id_guia_salida": guia.id_guia_salida,
        "armado_id": guia.armado_id,
        "numero_guia": guia.numero_guia,
        "fecha_salida": guia.fecha_salida.isoformat() if guia.fecha_salida else None,
        "fecha_recepcion_centro": guia.fecha_recepcion_centro.isoformat() if guia.fecha_recepcion_centro else None,
        "observacion": guia.observacion,
        "tipo_despacho": guia.tipo_despacho,
        "modalidad_salida": guia.modalidad_salida,
        "cajas": cajas,
        "total_cajas_despacho": contar_cajas_reales(cajas),
        "estado": guia.estado,
        "motivo_cancelacion": guia.motivo_cancelacion,
        "fecha_cancelacion": guia.fecha_cancelacion.isoformat() + 'Z' if guia.fecha_cancelacion else None,
        "cancelado_por_id": guia.cancelado_por_id,
        "cancelado_por_nombre": guia.cancelado_por_nombre,
        "created_at": guia.created_at.isoformat() if guia.created_at else None,
        "updated_at": guia.updated_at.isoformat() if guia.updated_at else None,
    }


def guia_cancelada(guia):
    return str(guia.estado or '').strip().lower() == 'cancelado'


def validar_edicion_guia(guia, data):
    if guia and guia_cancelada(guia):
        return jsonify({'message': 'El despacho cancelado se conserva como historial y no se puede modificar.'}), 409
    if str(data.get('estado') or '').strip().lower() == 'cancelado':
        return jsonify({'message': 'Usa Cancelar despacho e indica el motivo.'}), 400
    return None


def usuario_actual_desde_token():
    token = request.headers.get('Authorization') or ''
    if not token.startswith("Bearer "):
        return None
    try:
        payload = jwt.decode(token.split("Bearer ")[1], SECRET_KEY, algorithms=['HS256'])
        user_id = payload.get('user_id') or payload.get('id') or payload.get('sub')
        try:
            user_id = int(user_id)
        except Exception:
            return None
        return User.query.get(user_id)
    except Exception:
        return None


def _participaciones_activas_armado(armado_id):
    return (
        ArmadoParticipacion.query.filter_by(armado_id=armado_id, fecha_fin=None)
        .order_by(ArmadoParticipacion.fecha_inicio.asc(), ArmadoParticipacion.id_participacion.asc())
        .all()
    )


def _serializar_tecnicos_activos(armado):
    activos = _participaciones_activas_armado(armado.id_armado)
    vistos = set()
    resultado = []
    for part in activos:
        tecnico = part.tecnico
        tecnico_id = int(part.tecnico_id or 0)
        if tecnico_id <= 0 or tecnico_id in vistos:
            continue
        vistos.add(tecnico_id)
        resultado.append({
            "id": tecnico.id if tecnico else tecnico_id,
            "nombre": tecnico.name if tecnico else f"ID {tecnico_id}",
            "rol": tecnico.rol if tecnico else None,
            "principal": tecnico_id == int(armado.tecnico_id or 0)
        })

    if not resultado and armado.tecnico_id:
        resultado.append({
            "id": armado.tecnico.id if armado.tecnico else armado.tecnico_id,
            "nombre": armado.tecnico.name if armado.tecnico else f"ID {armado.tecnico_id}",
            "rol": armado.tecnico.rol if armado.tecnico else None,
            "principal": True
        })
    return resultado


@armados_blueprint.route('/', methods=['GET'])
def listar_armados():
    estado = request.args.get('estado')
    tecnico_id = request.args.get('tecnico_id', type=int)
    centro_id = request.args.get('centro_id', type=int)

    query = Armado.query.options(
        joinedload(Armado.centro).joinedload(Centro.cliente),
        joinedload(Armado.tecnico),
    )
    if estado:
        query = query.filter(Armado.estado == estado)
    elif request.args.get('incluir_devueltos') != '1':
        query = query.filter(Armado.estado != DEVUELTO)
    if tecnico_id:
        armados_activos_subq = (
            db.session.query(ArmadoParticipacion.armado_id)
            .filter(
                ArmadoParticipacion.tecnico_id == tecnico_id,
                ArmadoParticipacion.fecha_fin.is_(None)
            )
            .subquery()
        )
        query = query.filter(
            or_(
                Armado.tecnico_id == tecnico_id,
                Armado.id_armado.in_(armados_activos_subq)
            )
        )
    if centro_id:
        query = query.filter(Armado.centro_id == centro_id)

    armados = query.order_by(Armado.fecha_asignacion.desc()).distinct().all()
    if not armados:
        return jsonify([]), 200

    armado_ids = [int(a.id_armado) for a in armados]
    centro_ids = sorted({int(a.centro_id) for a in armados if a.centro_id})

    participaciones = (
        ArmadoParticipacion.query.options(joinedload(ArmadoParticipacion.tecnico))
        .filter(ArmadoParticipacion.armado_id.in_(armado_ids))
        .order_by(
            ArmadoParticipacion.armado_id.asc(),
            ArmadoParticipacion.fecha_inicio.asc(),
            ArmadoParticipacion.id_participacion.asc(),
        )
        .all()
    )
    participaciones_por_armado = defaultdict(list)
    tecnicos_activos_por_armado = defaultdict(list)
    for part in participaciones:
        arm_id = int(part.armado_id or 0)
        if not arm_id:
            continue
        participaciones_por_armado[arm_id].append(part)
        if part.fecha_fin is None:
            tecnicos_activos_por_armado[arm_id].append(part)

    equipos = EquiposIP.query.filter(EquiposIP.centro_id.in_(centro_ids)).all() if centro_ids else []
    equipos_por_centro = defaultdict(list)
    for equipo in equipos:
        centro_key = int(equipo.centro_id or 0)
        if centro_key:
            equipos_por_centro[centro_key].append(equipo)

    materiales = (
        ArmadoMaterial.query.filter(ArmadoMaterial.armado_id.in_(armado_ids)).all()
        if armado_ids else []
    )
    materiales_por_armado = defaultdict(list)
    for material in materiales:
        armado_key = int(material.armado_id or 0)
        if armado_key:
            materiales_por_armado[armado_key].append(material)

    primeras_fechas_mov = dict(
        db.session.query(
            ArmadoCajaMovimiento.armado_id,
            func.min(ArmadoCajaMovimiento.fecha),
        )
        .filter(ArmadoCajaMovimiento.armado_id.in_(armado_ids))
        .group_by(ArmadoCajaMovimiento.armado_id)
        .all()
    )

    instalaciones = {item.armado_id: item for item in ArmadoInstalacionConfirmada.query.filter(ArmadoInstalacionConfirmada.armado_id.in_(armado_ids)).all()}
    devoluciones = {d.armado_id: d for d in ArmadoDevolucion.query.filter(ArmadoDevolucion.armado_id.in_(armado_ids)).all()}
    guias_por_armado = defaultdict(list)
    for guia in ArmadoGuiaSalida.query.filter(ArmadoGuiaSalida.armado_id.in_(armado_ids)).all():
        guias_por_armado[guia.armado_id].append(guia)
    actas_por_armado = defaultdict(list)
    informes_por_armado = defaultdict(list)
    for acta in ActaEntrega.query.options(selectinload(ActaEntrega.permisos_trabajo)).filter(
            ActaEntrega.armado_id.in_(armado_ids), ActaEntrega.tipo_instalacion == 'instalacion'
    ).order_by(ActaEntrega.fecha_registro.desc()).all():
        actas_por_armado[acta.armado_id].append({'id_acta_entrega': acta.id_acta_entrega,
            'fecha_registro': acta.fecha_registro.isoformat(), 'firmada': bool(acta.firma_recepciona)})
        informes_por_armado[acta.armado_id].append(acta)
    usuario_seguimiento = usuario_actual_desde_token()
    vinculos_por_armado = defaultdict(list)
    for vinculo in ArmadoActividadInstalacion.query.options(
        joinedload(ArmadoActividadInstalacion.actividad).joinedload(Actividad.encargado_principal),
        joinedload(ArmadoActividadInstalacion.actividad).joinedload(Actividad.encargado_ayudante),
        joinedload(ArmadoActividadInstalacion.actividad).selectinload(Actividad.encargados),
    ).filter(ArmadoActividadInstalacion.armado_id.in_(armado_ids)).all():
        vinculos_por_armado[vinculo.armado_id].append(vinculo)

    resultado = []
    for armado in armados:
        armado_id = int(armado.id_armado or 0)
        instalacion = serializar_instalacion(instalaciones.get(armado_id))
        if not instalacion:
            informes = [registro for acta in informes_por_armado.get(armado_id, [])
                        for permiso in acta.permisos_trabajo
                        for registro in [instalacion_desde_informe(armado, acta, permiso)] if registro]
            instalacion = max(informes, key=lambda item: (item['fecha_instalacion'], item['permiso_trabajo_id'])) if informes else None
        actividad_instalacion = actividad_instalacion_vigente(armado, vinculos_por_armado.get(armado_id, []))
        centro_id_actual = int(armado.centro_id or 0)
        participaciones_armado = participaciones_por_armado.get(armado_id, [])
        historial_tecnicos = [
            p.tecnico.name if p.tecnico else f"ID {p.tecnico_id}"
            for p in participaciones_armado
        ]

        vistos = set()
        tecnicos_activos = []
        for part in tecnicos_activos_por_armado.get(armado_id, []):
            tecnico = part.tecnico
            tecnico_id_actual = int(part.tecnico_id or 0)
            if tecnico_id_actual <= 0 or tecnico_id_actual in vistos:
                continue
            vistos.add(tecnico_id_actual)
            tecnicos_activos.append({
                "id": tecnico.id if tecnico else tecnico_id_actual,
                "nombre": tecnico.name if tecnico else f"ID {tecnico_id_actual}",
                "rol": tecnico.rol if tecnico else None,
                "principal": tecnico_id_actual == int(armado.tecnico_id or 0),
            })
        if not tecnicos_activos and armado.tecnico_id:
            tecnicos_activos.append({
                "id": armado.tecnico.id if armado.tecnico else armado.tecnico_id,
                "nombre": armado.tecnico.name if armado.tecnico else f"ID {armado.tecnico_id}",
                "rol": armado.tecnico.rol if armado.tecnico else None,
                "principal": True,
            })

        equipos_centro = equipos_por_centro.get(centro_id_actual, [])
        materiales_armado = materiales_por_armado.get(armado_id, [])
        if armado_id in devoluciones:
            original = json.loads(devoluciones[armado_id].detalle_json)['original']
            equipos_centro = [SimpleNamespace(**e) for e in original['equipos']]
            materiales_armado = [SimpleNamespace(**m) for m in original['materiales']]
        resumen_armado = construir_resumen_armado_equipos_desde_lista(equipos_centro, materiales_armado)
        detalle_pendientes = construir_detalle_pendientes_armado_desde_lista(equipos_centro, materiales_armado)

        cajas_equipos = [e.caja for e in equipos_centro]
        cajas_materiales = [m.caja for m in materiales_por_armado.get(armado_id, [])]
        cajas_estado_map = parse_cajas_estado(armado.cajas_estado_json)
        cajas_estado = list(cajas_estado_map.keys())
        if cajas_estado:
            total_cajas_calc = contar_cajas_reales(cajas_estado) or 0
        else:
            total_cajas_calc = contar_cajas_reales([*cajas_equipos, *cajas_materiales]) or 0
        total_cajas = total_cajas_calc if total_cajas_calc > 0 else int(armado.total_cajas_manual or 0)

        primera_mov_fecha = primeras_fechas_mov.get(armado_id)
        fecha_inicio_real = (
            armado.fecha_inicio
            or (primera_mov_fecha.date() if primera_mov_fecha else None)
            or armado.fecha_asignacion
        )

        resultado.append({
            "id_armado": armado.id_armado,
            "centro_id": armado.centro_id,
            "centro": {
                "id_centro": armado.centro.id_centro if armado.centro else None,
                "nombre": armado.centro.nombre if armado.centro else None,
                "cliente": armado.centro.cliente.nombre if armado.centro and armado.centro.cliente else None
            },
            "tecnico_id": armado.tecnico_id,
            "tecnico": {
                "id": armado.tecnico.id if armado.tecnico else None,
                "nombre": armado.tecnico.name if armado.tecnico else None,
                "rol": armado.tecnico.rol if armado.tecnico else None
            },
            "estado": armado.estado,
            "fecha_asignacion": armado.fecha_asignacion,
            "fecha_inicio": fecha_inicio_real,
            "fecha_cierre": armado.fecha_cierre,
            "seguimiento": {
                'fecha_asignacion': armado.fecha_asignacion.isoformat() if armado.fecha_asignacion else None,
                'fecha_inicio': (armado.fecha_inicio or (primera_mov_fecha.date() if primera_mov_fecha else None)).isoformat()
                    if armado.fecha_inicio or primera_mov_fecha else None,
                'inicio_registrado': bool(armado.fecha_inicio or primera_mov_fecha) or armado.estado in {'en_proceso', 'prefinalizado', 'finalizado'},
                'fecha_fin_armado': armado.fecha_cierre.isoformat() if armado.fecha_cierre and armado.estado == 'finalizado' else None,
                'despacho': resumen_despacho(guias_por_armado.get(armado_id, []), list(cajas_estado_map) or [*cajas_equipos, *cajas_materiales], armado.total_cajas_manual),
                'instalacion': instalacion,
                'actas': actas_por_armado.get(armado_id, []),
                'asignacion_instalacion': serializar_asignacion(actividad_instalacion),
                'puede_confirmar_instalacion': puede_confirmar_instalacion(usuario_seguimiento, actividad_instalacion),
            },
            "check_tecnico_fecha": armado.check_tecnico_fecha,
            "observacion": armado.observacion,
            "total_cajas": 0 if armado.estado == DEVUELTO else total_cajas,
            "total_cajas_originales": json.loads(devoluciones[armado_id].detalle_json)['total_bultos'] if armado_id in devoluciones else total_cajas,
            "devolucion": {k: v for k, v in serializar_devolucion(devoluciones[armado_id]).items() if k != 'detalle'} if armado_id in devoluciones else None,
            "armado_total_equipos": resumen_armado["total"],
            "armado_equipos_con_serie": resumen_armado["con_serie"],
            "armado_equipos_no_aplica": resumen_armado["no_aplica"],
            "armado_equipos_pendientes": resumen_armado["pendientes"],
            "armado_equipos_resueltos": resumen_armado["resueltos"],
            "porcentaje_armado": resumen_armado["porcentaje"],
            "armado_pendientes_resumen": detalle_pendientes["resumen"],
            "armado_pendientes_detalle": detalle_pendientes["items"],
                "cajas_estado": cajas_estado_map,
                "tecnicos_historial": historial_tecnicos,
                "tecnicos_asignados": tecnicos_activos
            })
    return jsonify(resultado), 200


@armados_blueprint.route('/<int:id_armado>/instalacion-confirmada', methods=['POST'])
def confirmar_instalacion_armado(id_armado):
    usuario = usuario_actual_desde_token()
    if not usuario:
        return jsonify({'message': 'Debes iniciar sesion.'}), 401
    armado = Armado.query.filter_by(id_armado=id_armado).with_for_update().first()
    if not armado:
        return jsonify({'message': 'Armado no encontrado.'}), 404
    actividad_instalacion = actividad_instalacion_vigente(armado, armado.actividades_instalacion)
    if not puede_confirmar_instalacion(usuario, actividad_instalacion):
        return jsonify({'message': 'No tienes permiso para confirmar esta instalacion.'}), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'message': 'Los datos de instalacion son requeridos.'}), 400
    fecha_texto = data.get('fecha_instalacion')
    try:
        if not isinstance(fecha_texto, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', fecha_texto):
            raise ValueError()
        fecha = datetime.strptime(fecha_texto, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'message': 'Indica una fecha de instalacion valida.'}), 400
    observacion = data.get('observacion') or ''
    if not isinstance(observacion, str) or len(observacion) > 2000:
        return jsonify({'message': 'La observacion admite hasta 2000 caracteres.'}), 400
    observacion = observacion.strip() or None
    acta_id = data.get('acta_entrega_id')
    if acta_id is not None:
        if isinstance(acta_id, bool) or not isinstance(acta_id, int):
            return jsonify({'message': 'Selecciona un acta valida.'}), 400
        acta = db.session.get(ActaEntrega, acta_id)
        if not acta or acta.armado_id != id_armado or acta.centro_id != armado.centro_id or acta.tipo_instalacion != 'instalacion':
            return jsonify({'message': 'El acta debe corresponder a la instalacion de este armado.'}), 400

    def respuesta_existente(registro):
        if (registro.fecha_instalacion, registro.acta_entrega_id, registro.observacion) == (fecha, acta_id, observacion):
            return jsonify({'instalacion': serializar_instalacion(registro)}), 200
        return jsonify({'message': 'Esta instalacion ya fue confirmada. Actualiza la vista.'}), 409

    existente = db.session.get(ArmadoInstalacionConfirmada, id_armado)
    if existente:
        return respuesta_existente(existente)
    asignacion = serializar_asignacion(actividad_instalacion)
    if not asignacion or not asignacion['asignada']:
        return jsonify({'message': 'Primero asigna los instaladores y la fecha en una actividad de Instalacion del Calendario.'}), 400
    if armado.estado != 'finalizado':
        return jsonify({'message': 'Primero debes finalizar el armado.'}), 400
    cajas = list(parse_cajas_estado(armado.cajas_estado_json)) or [
        equipo.caja for equipo in EquiposIP.query.filter_by(centro_id=armado.centro_id).all()
    ] + [material.caja for material in ArmadoMaterial.query.filter_by(armado_id=id_armado).all()]
    despacho = resumen_despacho(ArmadoGuiaSalida.query.filter_by(armado_id=id_armado).all(), cajas, armado.total_cajas_manual)
    if not despacho['completo']:
        return jsonify({'message': 'Completa el despacho de los bultos antes de confirmar la instalacion.'}), 400
    primer_movimiento = db.session.query(func.min(ArmadoCajaMovimiento.fecha)).filter_by(armado_id=id_armado).scalar()
    fechas_previas = [valor for valor in (armado.fecha_asignacion, armado.fecha_inicio, armado.fecha_cierre, actividad_instalacion.fecha_inicio,
                                        primer_movimiento.date() if primer_movimiento else None) if valor]
    fechas_previas.append(datetime.strptime(despacho['fecha_ultima_salida'], '%Y-%m-%d').date())
    if fecha > hoy_chile() or any(fecha < valor for valor in fechas_previas):
        return jsonify({'message': 'La instalacion no puede ser futura ni anterior al armado o al ultimo despacho.'}), 400
    registro = ArmadoInstalacionConfirmada(
        armado_id=id_armado, fecha_instalacion=fecha, acta_entrega_id=acta_id,
        confirmado_por_id=usuario.id, confirmado_por_nombre=usuario.name,
        observacion=observacion,
    )
    db.session.add(registro)
    actividad_instalacion.estado = 'Finalizado'
    if not actividad_instalacion.fecha_termino:
        actividad_instalacion.fecha_termino = fecha
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existente = db.session.get(ArmadoInstalacionConfirmada, id_armado)
        if existente:
            return respuesta_existente(existente)
        raise
    emitir_actualizacion_armado(id_armado, 'instalacion_confirmada')
    emit_actividad_event('actividad_updated', {'action': 'updated', 'id_actividad': actividad_instalacion.id_actividad,
                                             'armado_id': id_armado, 'centro_id': armado.centro_id, 'estado': 'Finalizado'})
    return jsonify({'instalacion': serializar_instalacion(registro)}), 201


@armados_blueprint.route('/', methods=['POST'])
def crear_armado():
    data = request.json or {}
    usuario_aviso, error_aviso = usuario_para_aviso(data, usuario_actual_desde_token, ('calendario',))
    if error_aviso:
        return jsonify(error_aviso[0]), error_aviso[1]
    centro_id = data.get('centro_id')
    tecnico_id = data.get('tecnico_id')
    tecnico_secundario_id = data.get('tecnico_secundario_id')
    tecnicos_ids_raw = data.get('tecnicos_ids') if isinstance(data.get('tecnicos_ids'), list) else None

    if not centro_id or not tecnico_id:
        return jsonify({"message": "centro_id y tecnico_id son requeridos"}), 400

    tecnicos_ids = []
    if tecnicos_ids_raw:
        for item in tecnicos_ids_raw:
            try:
                tid = int(item or 0)
            except Exception:
                tid = 0
            if tid > 0 and tid not in tecnicos_ids:
                tecnicos_ids.append(tid)
    else:
        try:
            titular = int(tecnico_id or 0)
        except Exception:
            titular = 0
        try:
            secundario = int(tecnico_secundario_id or 0)
        except Exception:
            secundario = 0
        if titular > 0:
            tecnicos_ids.append(titular)
        if secundario > 0 and secundario not in tecnicos_ids:
            tecnicos_ids.append(secundario)

    if not tecnicos_ids:
        return jsonify({"message": "Debes indicar al menos un tecnico valido"}), 400

    nuevo = Armado(
        centro_id=centro_id,
        tecnico_id=tecnicos_ids[0],
        estado=data.get('estado', 'pendiente'),
        fecha_asignacion=parse_date(data.get('fecha_asignacion')) or datetime.utcnow().date(),
        fecha_inicio=parse_date(data.get('fecha_inicio')),
        fecha_cierre=parse_date(data.get('fecha_cierre')),
        observacion=data.get('observacion'),
        total_cajas_manual=data.get('total_cajas_manual'),
        creado_por=data.get('creado_por')
    )
    db.session.add(nuevo)
    for tecnico_asignado_id in tecnicos_ids:
        participacion = ArmadoParticipacion(
            armado=nuevo,
            tecnico_id=tecnico_asignado_id,
            fecha_inicio=nuevo.fecha_asignacion,
            nota=data.get('observacion')
        )
        db.session.add(participacion)
    db.session.commit()
    emitir_actualizacion_armado(nuevo.id_armado, "armado")
    resultado = {"message": "Armado creado", "id_armado": nuevo.id_armado}
    if usuario_aviso:
        resultado['aviso_correo'] = notificar_asignacion(nuevo, 'armado', usuario_aviso)
    return jsonify(resultado), 201


@armados_blueprint.route('/guias-salida', methods=['GET'])
def listar_guias_salida_armado():
    armados_ids = request.args.getlist('armado_id', type=int)
    query = ArmadoGuiaSalida.query
    if armados_ids:
        query = query.filter(ArmadoGuiaSalida.armado_id.in_(armados_ids))
    guias = query.order_by(ArmadoGuiaSalida.updated_at.desc(), ArmadoGuiaSalida.id_guia_salida.desc()).all()
    return jsonify([serializar_guia_salida(g) for g in guias]), 200


@armados_blueprint.route('/guias-salida', methods=['POST'])
def crear_guia_salida_armado():
    try:
        data = request.json or {}
        error = validar_edicion_guia(None, data)
        if error:
            return error
        armado_id = data.get('armado_id')
        try:
            armado_id = int(armado_id or 0)
        except Exception:
            armado_id = 0
        if not armado_id:
            return jsonify({"message": "armado_id es requerido"}), 400
        armado = Armado.query.get_or_404(armado_id)
        cajas = data.get('cajas') if isinstance(data.get('cajas'), list) else []
        cajas = normalizar_lista_cajas(cajas)
        if not cajas:
            return jsonify({"message": "Debes seleccionar al menos una caja"}), 400

        existentes = ArmadoGuiaSalida.query.filter_by(armado_id=armado_id).order_by(ArmadoGuiaSalida.id_guia_salida.asc()).all()
        usadas = set()
        for guia in existentes:
            if guia_cancelada(guia):
                continue
            try:
                cajas_existentes = json.loads(guia.cajas_json) if guia.cajas_json else []
            except Exception:
                cajas_existentes = []
            usadas.update(clave_caja(c) for c in cajas_existentes if clave_caja(c))
        repetidas = sorted({c for c in cajas if clave_caja(c) in usadas})
        if repetidas:
            return jsonify({"message": f"Las cajas ya fueron despachadas: {', '.join(repetidas)}"}), 409

        numero_guia = str(data.get('numero_guia') or '').strip() or f"GS-{str(armado_id).zfill(4)}-{len(existentes) + 1}"
        fecha_salida = parse_date(data.get('fecha_salida')) or datetime.utcnow().date()
        observacion = data.get('observacion')
        estado = str(data.get('estado') or 'en_transito_centro').strip() or 'en_transito_centro'
        tipo_despacho = str(data.get('tipo_despacho') or ('total' if len(cajas) == 1 else 'parcial')).strip().lower() or 'parcial'
        modalidad_salida = normalizar_modalidad_salida(data.get('modalidad_salida') or 'transportista_externo')

        guia = ArmadoGuiaSalida(
            armado_id=armado_id,
            numero_guia=numero_guia,
            fecha_salida=fecha_salida,
            observacion=observacion,
            estado=estado,
            tipo_despacho=tipo_despacho,
            modalidad_salida=modalidad_salida,
            cajas_json=json.dumps(cajas, ensure_ascii=False),
        )
        db.session.add(guia)
        db.session.commit()
        emitir_actualizacion_armado(armado.id_armado, "guia_salida")
        return jsonify(serializar_guia_salida(guia)), 201
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception("Error al crear guia de salida")
        return jsonify({"message": "Error al crear guia de salida", "detail": str(exc)}), 500


@armados_blueprint.route('/<int:id_armado>/guia-salida', methods=['GET'])
def obtener_guia_salida_armado(id_armado):
    Armado.query.get_or_404(id_armado)
    guia = ArmadoGuiaSalida.query.filter_by(armado_id=id_armado).order_by(ArmadoGuiaSalida.updated_at.desc(), ArmadoGuiaSalida.id_guia_salida.desc()).first()
    if not guia:
        return jsonify({"message": "Guia de salida no encontrada"}), 404
    return jsonify(serializar_guia_salida(guia)), 200


@armados_blueprint.route('/<int:id_armado>/guia-salida', methods=['PUT'])
def guardar_guia_salida_armado(id_armado):
    armado = Armado.query.get_or_404(id_armado)
    data = request.json or {}
    numero_guia = str(data.get('numero_guia') or '').strip() or f"GS-{str(id_armado).zfill(4)}"
    fecha_salida = parse_date(data.get('fecha_salida')) or datetime.utcnow().date()
    observacion = data.get('observacion')
    estado = str(data.get('estado') or 'en_transito_centro').strip() or 'en_transito_centro'
    tipo_despacho = str(data.get('tipo_despacho') or 'total').strip().lower() or 'total'
    modalidad_salida = normalizar_modalidad_salida(data.get('modalidad_salida') or 'transportista_externo')
    cajas = data.get('cajas') if isinstance(data.get('cajas'), list) else []
    cajas = normalizar_lista_cajas(cajas)

    guia = ArmadoGuiaSalida.query.filter_by(armado_id=id_armado).order_by(ArmadoGuiaSalida.updated_at.desc(), ArmadoGuiaSalida.id_guia_salida.desc()).with_for_update().first()
    error = validar_edicion_guia(guia, data)
    if error:
        return error
    if not guia:
        guia = ArmadoGuiaSalida(
            armado_id=id_armado,
            numero_guia=numero_guia,
            fecha_salida=fecha_salida,
            observacion=observacion,
            estado=estado,
            tipo_despacho=tipo_despacho,
            modalidad_salida=modalidad_salida,
            cajas_json=json.dumps(cajas, ensure_ascii=False),
        )
        db.session.add(guia)
    else:
        guia.numero_guia = numero_guia
        guia.fecha_salida = fecha_salida
        guia.observacion = observacion
        guia.estado = estado
        guia.tipo_despacho = tipo_despacho
        guia.modalidad_salida = modalidad_salida
        guia.cajas_json = json.dumps(cajas, ensure_ascii=False)
        guia.updated_at = datetime.utcnow()

    db.session.commit()
    emitir_actualizacion_armado(armado.id_armado, "guia_salida")
    return jsonify(serializar_guia_salida(guia)), 200


@armados_blueprint.route('/guias-salida/<int:id_guia_salida>', methods=['PUT'])
def actualizar_guia_salida(id_guia_salida):
    try:
        guia = ArmadoGuiaSalida.query.filter_by(id_guia_salida=id_guia_salida).with_for_update().first_or_404()
        data = request.json or {}
        error = validar_edicion_guia(guia, data)
        if error:
            return error
        numero_guia = str(data.get('numero_guia') or '').strip() or guia.numero_guia
        fecha_salida = parse_date(data.get('fecha_salida')) or guia.fecha_salida or datetime.utcnow().date()
        observacion = data.get('observacion')
        estado = str(data.get('estado') or guia.estado or 'en_transito_centro').strip() or 'en_transito_centro'
        tipo_despacho = str(data.get('tipo_despacho') or guia.tipo_despacho or 'total').strip().lower() or 'total'
        modalidad_salida = normalizar_modalidad_salida(data.get('modalidad_salida') or guia.modalidad_salida or 'transportista_externo')
        cajas = data.get('cajas') if isinstance(data.get('cajas'), list) else None

        if cajas is not None:
            cajas = normalizar_lista_cajas(cajas)
            if not cajas:
                return jsonify({"message": "Debes seleccionar al menos una caja"}), 400
            otras = ArmadoGuiaSalida.query.filter(
                ArmadoGuiaSalida.armado_id == guia.armado_id,
                ArmadoGuiaSalida.id_guia_salida != guia.id_guia_salida
            ).all()
            usadas = set()
            for item in otras:
                if guia_cancelada(item):
                    continue
                try:
                    cajas_otras = json.loads(item.cajas_json) if item.cajas_json else []
                except Exception:
                    cajas_otras = []
                usadas.update(clave_caja(c) for c in cajas_otras if clave_caja(c))
            repetidas = sorted({c for c in cajas if clave_caja(c) in usadas})
            if repetidas:
                return jsonify({"message": f"Las cajas ya fueron despachadas: {', '.join(repetidas)}"}), 409
            guia.cajas_json = json.dumps(cajas, ensure_ascii=False)

        guia.numero_guia = numero_guia
        guia.fecha_salida = fecha_salida
        guia.observacion = observacion
        guia.estado = estado
        guia.tipo_despacho = tipo_despacho
        guia.modalidad_salida = modalidad_salida
        guia.updated_at = datetime.utcnow()
        db.session.commit()
        emitir_actualizacion_armado(guia.armado_id, "guia_salida")
        return jsonify(serializar_guia_salida(guia)), 200
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception("Error al actualizar guia de salida")
        return jsonify({"message": "Error al actualizar guia de salida", "detail": str(exc)}), 500


@armados_blueprint.route('/guias-salida/<int:id_guia_salida>/cancelar', methods=['POST'])
def cancelar_guia_salida(id_guia_salida):
    usuario = usuario_actual_desde_token()
    if not usuario:
        return jsonify({'message': 'Debes iniciar sesion.'}), 401
    roles = {'admin', 'superadmin', 'bodega', 'operaciones', 'almacen', 'logistica', 'logistico'}
    if normalizar_texto(usuario.rol) not in roles:
        return jsonify({'message': 'No tienes permiso para cancelar despachos.'}), 403
    data = request.get_json(silent=True)
    motivo = data.get('motivo') if isinstance(data, dict) else None
    if not isinstance(motivo, str) or not motivo.strip() or len(motivo.strip()) > 2000:
        return jsonify({'message': 'Indica el motivo de cancelacion (maximo 2000 caracteres).'}), 400
    try:
        guia = ArmadoGuiaSalida.query.filter_by(id_guia_salida=id_guia_salida).with_for_update().first()
        if not guia:
            return jsonify({'message': 'Guia de salida no encontrada.'}), 404
        # Un reintento no debe sobrescribir la autoria, el motivo ni la fecha original.
        if guia_cancelada(guia):
            return jsonify(serializar_guia_salida(guia)), 200
        if guia.fecha_recepcion_centro or normalizar_texto(guia.estado) not in {'en_transito_centro', 'enviado'}:
            return jsonify({'message': 'Solo puedes cancelar un despacho que no haya sido recepcionado en centro.'}), 409
        guia.estado = 'cancelado'
        guia.motivo_cancelacion = motivo.strip()
        guia.fecha_cancelacion = datetime.utcnow()
        guia.cancelado_por_id = usuario.id
        guia.cancelado_por_nombre = usuario.name
        guia.updated_at = guia.fecha_cancelacion
        db.session.commit()
        emitir_actualizacion_armado(guia.armado_id, 'guia_salida')
        return jsonify(serializar_guia_salida(guia)), 200
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception('Error al cancelar despacho')
        return jsonify({'message': 'No se pudo cancelar el despacho. Intenta nuevamente.'}), 500


@armados_blueprint.route('/<int:id_armado>/guia-salida/recepcion-centro', methods=['POST'])
def marcar_recepcion_centro_guia(id_armado):
    Armado.query.get_or_404(id_armado)
    guia = ArmadoGuiaSalida.query.filter_by(armado_id=id_armado).order_by(ArmadoGuiaSalida.updated_at.desc(), ArmadoGuiaSalida.id_guia_salida.desc()).with_for_update().first()
    if not guia:
        return jsonify({"message": "Guia de salida no encontrada"}), 404
    if guia_cancelada(guia):
        return jsonify({'message': 'No se puede recepcionar un despacho cancelado.'}), 409

    data = request.json or {}
    fecha_recepcion = data.get('fecha_recepcion_centro')
    if fecha_recepcion:
        try:
            guia.fecha_recepcion_centro = datetime.fromisoformat(str(fecha_recepcion).replace("Z", "+00:00"))
        except ValueError:
            guia.fecha_recepcion_centro = datetime.utcnow()
    else:
        guia.fecha_recepcion_centro = datetime.utcnow()
    guia.estado = 'recepcionado_en_centro'
    guia.updated_at = datetime.utcnow()
    db.session.commit()
    emitir_actualizacion_armado(id_armado, "guia_salida")
    return jsonify(serializar_guia_salida(guia)), 200


@armados_blueprint.route('/guias-salida/<int:id_guia_salida>/recepcion-centro', methods=['POST'])
def marcar_recepcion_centro_guia_por_id(id_guia_salida):
    guia = ArmadoGuiaSalida.query.filter_by(id_guia_salida=id_guia_salida).with_for_update().first_or_404()
    if guia_cancelada(guia):
        return jsonify({'message': 'No se puede recepcionar un despacho cancelado.'}), 409
    data = request.json or {}
    fecha_recepcion = data.get('fecha_recepcion_centro')
    if fecha_recepcion:
        try:
            guia.fecha_recepcion_centro = datetime.fromisoformat(str(fecha_recepcion).replace("Z", "+00:00"))
        except ValueError:
            guia.fecha_recepcion_centro = datetime.utcnow()
    else:
        guia.fecha_recepcion_centro = datetime.utcnow()
    guia.estado = 'recepcionado_en_centro'
    guia.updated_at = datetime.utcnow()
    db.session.commit()
    emitir_actualizacion_armado(guia.armado_id, "guia_salida")
    return jsonify(serializar_guia_salida(guia)), 200


@armados_blueprint.route('/<int:id_armado>/guia-salida', methods=['DELETE'])
def eliminar_guia_salida_armado(id_armado):
    Armado.query.get_or_404(id_armado)
    guia = ArmadoGuiaSalida.query.filter_by(armado_id=id_armado).order_by(ArmadoGuiaSalida.updated_at.desc(), ArmadoGuiaSalida.id_guia_salida.desc()).with_for_update().first()
    if not guia:
        return jsonify({"message": "Guia de salida no encontrada"}), 404
    if guia_cancelada(guia):
        return jsonify({'message': 'El despacho cancelado debe conservarse en el historial.'}), 409
    db.session.delete(guia)
    db.session.commit()
    emitir_actualizacion_armado(id_armado, "guia_salida")
    return jsonify({"message": "Guia de salida eliminada"}), 200


@armados_blueprint.route('/guias-salida/<int:id_guia_salida>', methods=['DELETE'])
def eliminar_guia_salida_por_id(id_guia_salida):
    guia = ArmadoGuiaSalida.query.filter_by(id_guia_salida=id_guia_salida).with_for_update().first_or_404()
    if guia_cancelada(guia):
        return jsonify({'message': 'El despacho cancelado debe conservarse en el historial.'}), 409
    armado_id = guia.armado_id
    db.session.delete(guia)
    db.session.commit()
    emitir_actualizacion_armado(armado_id, "guia_salida")
    return jsonify({"message": "Guia de salida eliminada"}), 200

def _usuario_cambio_destino():
    usuario = usuario_actual_desde_token()
    if not usuario:
        return None, (jsonify({'message': 'Debes iniciar sesion.'}), 401)
    if normalizar_texto(usuario.rol) not in {'admin', 'superadmin', 'operaciones'}:
        return None, (jsonify({'message': 'Solo administracion y operaciones pueden cambiar el destino.'}), 403)
    return usuario, None


def _usuario_devolucion():
    usuario = usuario_actual_desde_token()
    if not usuario:
        return None, (jsonify({'message': 'Debes iniciar sesion.'}), 401)
    if normalizar_texto(usuario.rol) not in {'admin', 'superadmin', 'inventario', 'bodega', 'operaciones', 'almacen', 'logistica', 'logistico'}:
        return None, (jsonify({'message': 'No tienes permiso para recibir armados en bodega.'}), 403)
    return usuario, None


@armados_blueprint.route('/<int:id_armado>/devolucion-bodega', methods=['GET'])
def consultar_devolucion_armado(id_armado):
    _, error = _usuario_devolucion()
    if error:
        return error
    return jsonify(preparar_devolucion(Armado.query.get_or_404(id_armado))), 200


@armados_blueprint.route('/<int:id_armado>/devolucion-bodega', methods=['POST'])
def devolver_armado_completo(id_armado):
    usuario, error = _usuario_devolucion()
    if error:
        return error
    try:
        devolucion = recibir_completo(id_armado, request.get_json(silent=True), usuario)
        resultado = serializar_devolucion(devolucion)
        db.session.commit()
    except CambioDestinoError as exc:
        db.session.rollback()
        return jsonify({'message': str(exc)}), exc.status
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception('Error en devolucion del armado %s', id_armado)
        return jsonify({'message': 'No se pudo registrar la recepcion. No se guardaron cambios.'}), 500
    emitir_actualizacion_armado(id_armado, 'devolucion_bodega')
    from ..socketio_ext import emit_inventario_event
    evento = {'tipo': 'devolucion_armado', 'armado_id': id_armado,
              'ids_bodega_equipo': [e['bodega_equipo_id'] for e in resultado['detalle']['equipos_recibidos']]}
    emit_inventario_event('inventario_updated', evento)
    emit_inventario_event('revision_updated', evento)
    return jsonify({'message': 'Devolucion completa recibida en bodega.', 'devolucion': resultado}), 200


@armados_blueprint.route('/materiales-devueltos', methods=['GET'])
def listar_materiales_devueltos():
    _, error = _usuario_devolucion()
    if error:
        return error
    filas = db.session.query(BodegaMaterialDevuelto, ArmadoDevolucion).join(
        ArmadoDevolucion, BodegaMaterialDevuelto.devolucion_id == ArmadoDevolucion.id_devolucion
    ).order_by(ArmadoDevolucion.fecha.desc(), BodegaMaterialDevuelto.nombre).all()
    return jsonify([dict(id_material_bodega=m.id_material_bodega, nombre=m.nombre, cantidad=float(m.cantidad),
                         estado=m.estado, ubicacion=m.ubicacion, armado_id=d.armado_id, centro=d.centro_nombre,
                         fecha=d.fecha.isoformat() + 'Z', recibido_por=d.recibido_por_nombre) for m, d in filas]), 200


@armados_blueprint.route('/<int:id_armado>/destino', methods=['GET'])
def consultar_destino_armado(id_armado):
    _, error = _usuario_cambio_destino()
    if error:
        return error
    armado = Armado.query.get_or_404(id_armado)
    return jsonify(preparar_cambio(armado)), 200


@armados_blueprint.route('/<int:id_armado>/cambiar-destino', methods=['POST'])
def cambiar_destino_armado(id_armado):
    usuario, error = _usuario_cambio_destino()
    if error:
        return error
    try:
        cambio = cambiar_destino(id_armado, request.get_json(silent=True), usuario)
        resultado = serializar_cambio(cambio)
        db.session.commit()
    except CambioDestinoError as exc:
        db.session.rollback()
        return jsonify({'message': str(exc)}), exc.status
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception('No se pudo cambiar el destino del armado %s', id_armado)
        return jsonify({'message': 'No se pudo completar el traslado. No se guardaron cambios.'}), 500
    emitir_actualizacion_armado(id_armado, 'cambio_destino')
    from ..socketio_ext import emit_inventario_event
    emit_inventario_event('revision_updated', {'tipo': 'cambio_destino_armado', 'armado_id': id_armado})
    emit_inventario_event('inventario_updated', {'tipo': 'cambio_destino_armado', 'armado_id': id_armado})
    return jsonify({'message': 'Armado trasladado completo al nuevo centro.', 'cambio': resultado}), 200


@armados_blueprint.route('/<int:id_armado>', methods=['PUT'])
def actualizar_armado(id_armado):
    data = request.json or {}
    armado = Armado.query.get_or_404(id_armado)
    estado_anterior = armado.estado

    if 'centro_id' in data and str(data['centro_id']) != str(armado.centro_id):
        return jsonify({'message': 'Usa Cambiar destino para trasladar el armado completo con sus equipos.'}), 409

    armado.tecnico_id = data.get('tecnico_id', armado.tecnico_id)
    armado.estado = data.get('estado', armado.estado)

    # Solo actualizar fechas cuando el campo viene explÃ­citamente en payload.
    # Evita borrar/modificar fechas por requests parciales (ej: solo estado).
    if 'fecha_asignacion' in data:
        parsed = parse_date(data.get('fecha_asignacion'))
        if parsed is not None:
            armado.fecha_asignacion = parsed

    if 'fecha_inicio' in data:
        parsed = parse_date(data.get('fecha_inicio'))
        armado.fecha_inicio = parsed if parsed is not None else armado.fecha_inicio

    if 'fecha_cierre' in data:
        parsed = parse_date(data.get('fecha_cierre'))
        armado.fecha_cierre = parsed if parsed is not None else armado.fecha_cierre
    if 'check_tecnico_fecha' in data:
        parsed = parse_date(data.get('check_tecnico_fecha'))
        armado.check_tecnico_fecha = parsed if parsed is not None else armado.check_tecnico_fecha

    # Record new milestones only; do not invent dates when editing legacy records.
    if armado.estado != estado_anterior:
        if armado.estado == 'en_proceso' and not armado.fecha_inicio:
            primer_movimiento = db.session.query(func.min(ArmadoCajaMovimiento.fecha)).filter_by(armado_id=id_armado).scalar()
            armado.fecha_inicio = primer_movimiento.date() if primer_movimiento else hoy_chile()
        if armado.estado == 'finalizado' and not armado.fecha_cierre:
            armado.fecha_cierre = hoy_chile()

    armado.observacion = data.get('observacion', armado.observacion)
    if 'total_cajas_manual' in data:
        try:
            armado.total_cajas_manual = int(data.get('total_cajas_manual') or 0)
        except (TypeError, ValueError):
            armado.total_cajas_manual = armado.total_cajas_manual
    if 'cajas_estado' in data:
        armado.cajas_estado_json = json.dumps(parse_cajas_estado(data.get('cajas_estado')), ensure_ascii=False)

    db.session.commit()
    emitir_actualizacion_armado(armado.id_armado, "armado")
    return jsonify({"message": "Armado actualizado"}), 200


def _cajas_con_contenido_armado(armado):
    movimientos = ArmadoCajaMovimiento.query.filter_by(armado_id=armado.id_armado).order_by(
        ArmadoCajaMovimiento.fecha.desc(), ArmadoCajaMovimiento.id_movimiento.desc()).all()
    vistos, cajas = set(), []
    for mov in movimientos:
        tipo = str(mov.tipo or '').lower()
        item = str(mov.nombre_item or '').strip().lower() if tipo == 'material' else str(mov.item_id or mov.numero_serie or mov.nombre_item or '')
        key = (tipo, item)
        if not item or key in vistos:
            continue
        vistos.add(key)
        if tipo == 'material' and float(mov.cantidad or 0) <= 0:
            continue
        cajas.append(mov.caja)
    cajas.extend(item.caja for item in EquiposIP.query.filter_by(centro_id=armado.centro_id).all())
    cajas.extend(item.caja for item in ArmadoMaterial.query.filter_by(armado_id=armado.id_armado).all())
    return cajas


def _gestionar_caja_admin(id_armado, accion):
    usuario = usuario_actual_desde_token()
    if not usuario:
        return jsonify({'message': 'Debes iniciar sesion.'}), 401
    if str(usuario.rol or '').strip().lower() != 'admin':
        return jsonify({'message': 'Solo un administrador puede gestionar bultos desde este detalle.'}), 403
    data = request.get_json(silent=True)
    caja = data.get('caja') if isinstance(data, dict) else None
    if not isinstance(caja, str) or not caja.strip() or not clave_bulto(caja):
        return jsonify({'message': 'Selecciona un bulto real.'}), 400
    armado = Armado.query.filter_by(id_armado=id_armado).with_for_update().first()
    if not armado:
        return jsonify({'message': 'Armado no encontrado.'}), 404
    estados = parse_cajas_estado(armado.cajas_estado_json)
    if not estados:
        # Preserve every legacy box when initializing the explicit state map.
        cajas = _cajas_con_contenido_armado(armado)
        estados = {nombre: 'abierta' for nombre in normalizar_lista_cajas(cajas) if clave_bulto(nombre)}
    nombre = next((nombre for nombre in estados if clave_bulto(nombre) == clave_bulto(caja)), None)
    if nombre is None:
        return jsonify({'message': 'Ese bulto no pertenece a este armado.'}), 404
    aliases = [key for key in estados if clave_bulto(key) == clave_bulto(nombre)]
    if accion == 'eliminar':
        for guia in ArmadoGuiaSalida.query.filter_by(armado_id=id_armado).all():
            try:
                cajas_guia = json.loads(guia.cajas_json or '[]')
            except (ValueError, TypeError):
                return jsonify({'message': 'No se pudieron validar las guias de despacho. Revisa sus bultos antes de eliminar.'}), 409
            if not isinstance(cajas_guia, list) or any(not isinstance(item, str) for item in cajas_guia):
                return jsonify({'message': 'Revisa los bultos de las guias de despacho antes de eliminar.'}), 409
            if any(clave_bulto(item) == clave_bulto(nombre) for item in cajas_guia):
                return jsonify({'message': 'Este bulto figura en una guia de despacho y no se puede eliminar.'}), 409
        if any(clave_bulto(item) == clave_bulto(nombre) for item in _cajas_con_contenido_armado(armado)):
            return jsonify({'message': 'El bulto tiene equipos o materiales asignados. Reasigna su contenido antes de eliminarlo.'}), 409
        for key in aliases:
            del estados[key]
        # An explicit virtual-only map prevents old movement history recreating the last deleted box.
        if not any(clave_bulto(key) for key in estados):
            estados['Pendiente de caja'] = 'abierta'
        armado.total_cajas_manual = len({clave_bulto(key) for key in estados if clave_bulto(key)})
        cambiado = True
    else:
        nuevo_estado = 'cerrada' if accion == 'cerrar' else 'abierta'
        cambiado = any(estados[key] != nuevo_estado for key in aliases)
        for key in aliases:
            estados[key] = nuevo_estado
    if cambiado:
        armado.cajas_estado_json = json.dumps(estados, ensure_ascii=False)
        db.session.commit()
        current_app.logger.info('Gestion administrativa de bulto: accion=%s armado=%s caja=%s usuario=%s', accion, id_armado, nombre, usuario.id)
        emitir_actualizacion_armado(id_armado, 'caja_' + accion + '_admin')
    return jsonify({'id_armado': id_armado, 'caja': nombre, 'estado': estados.get(nombre),
                    'eliminada': accion == 'eliminar', 'cajas_estado': estados,
                    'total_cajas': len({clave_bulto(key) for key in estados if clave_bulto(key)})}), 200


@armados_blueprint.route('/<int:id_armado>/cajas/cerrar', methods=['POST'])
def cerrar_caja_admin(id_armado):
    return _gestionar_caja_admin(id_armado, 'cerrar')


@armados_blueprint.route('/<int:id_armado>/cajas/abrir', methods=['POST'])
def abrir_caja_admin(id_armado):
    return _gestionar_caja_admin(id_armado, 'abrir')


@armados_blueprint.route('/<int:id_armado>/cajas', methods=['DELETE'])
def eliminar_caja_admin(id_armado):
    return _gestionar_caja_admin(id_armado, 'eliminar')


@armados_blueprint.route('/<int:id_armado>', methods=['DELETE'])
def eliminar_armado(id_armado):
    armado = Armado.query.get_or_404(id_armado)
    imagenes = [imagen.archivo for imagen in armado.imagenes_observacion]
    db.session.delete(armado)
    db.session.commit()
    if imagenes:
        from .armado_observacion_routes import limpiar_archivos_observacion
        limpiar_archivos_observacion(imagenes)
    return jsonify({"message": "Armado eliminado"}), 200


@armados_blueprint.route('/<int:id_armado>/asignar-bulto', methods=['PATCH'])
def asignar_bulto_multiple(id_armado):
    usuario = usuario_actual_desde_token()
    if not usuario:
        return jsonify({'message': 'Debes iniciar sesion.'}), 401
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) - {'caja', 'equipos', 'materiales'}:
        return jsonify({'message': 'Indica el bulto y los elementos seleccionados.'}), 400
    ids = {}
    for tipo in ('equipos', 'materiales'):
        valores = data.get(tipo, [])
        if not isinstance(valores, list) or any(type(valor) is not int or valor <= 0 for valor in valores):
            return jsonify({'message': 'Los identificadores seleccionados no son validos.'}), 400
        ids[tipo] = sorted(set(valores))
    total = len(ids['equipos']) + len(ids['materiales'])
    if total == 0 or total > 500:
        return jsonify({'message': 'Selecciona entre 1 y 500 elementos.'}), 400
    caja = data.get('caja')
    if not isinstance(caja, str) or not clave_bulto(caja):
        return jsonify({'message': 'Selecciona un bulto real.'}), 400
    armado = Armado.query.filter_by(id_armado=id_armado).with_for_update().first()
    if not armado:
        return jsonify({'message': 'Armado no encontrado.'}), 404
    asignado = usuario.id == armado.tecnico_id or ArmadoParticipacion.query.filter_by(
        armado_id=id_armado, tecnico_id=usuario.id, fecha_fin=None).first() is not None
    if str(usuario.rol or '').strip().lower() != 'admin' and not asignado:
        return jsonify({'message': 'No estas asignado a este armado.'}), 403
    if str(armado.estado or '').strip().lower() in {'prefinalizado', 'finalizado'}:
        return jsonify({'message': 'Este armado es de solo lectura.'}), 409
    estados = parse_cajas_estado(armado.cajas_estado_json)
    if not estados:
        estados = {nombre: 'abierta' for nombre in normalizar_lista_cajas(_cajas_con_contenido_armado(armado)) if clave_bulto(nombre)}
    aliases = [nombre for nombre in estados if clave_bulto(nombre) == clave_bulto(caja)]
    if not aliases:
        return jsonify({'message': 'Ese bulto ya no pertenece a este armado.'}), 409
    if any(estados[nombre] == 'cerrada' for nombre in aliases):
        return jsonify({'message': 'El bulto esta cerrado. Selecciona uno abierto.'}), 409
    caja = aliases[0]
    if len(caja) > 50:
        return jsonify({'message': 'El nombre del bulto supera los 50 caracteres.'}), 400
    equipos = EquiposIP.query.filter(EquiposIP.id_equipo.in_(ids['equipos']), EquiposIP.centro_id == armado.centro_id).order_by(EquiposIP.id_equipo).with_for_update().all()
    materiales = ArmadoMaterial.query.filter(ArmadoMaterial.id_material.in_(ids['materiales']), ArmadoMaterial.armado_id == id_armado).order_by(ArmadoMaterial.id_material).with_for_update().all()
    if len(equipos) != len(ids['equipos']) or len(materiales) != len(ids['materiales']):
        return jsonify({'message': 'Un elemento ya no existe o no pertenece a este armado. Actualiza la lista.'}), 409
    for item in [*equipos, *materiales]:
        if str(item.estado_registro or 'normal').strip().lower() != 'normal':
            return jsonify({'message': 'No se pueden asignar elementos pendientes o que no aplican.'}), 409
    if any(not (str(item.numero_serie or '').strip() or str(item.codigo or '').strip()) for item in equipos) or any((item.cantidad or 0) <= 0 for item in materiales):
        return jsonify({'message': 'Los elementos seleccionados deben tener datos o cantidad mayor a cero.'}), 409
    cambios = 0
    try:
        for tipo, items in (('equipo', equipos), ('material', materiales)):
            for item in items:
                if item.caja == caja:
                    continue
                item.caja = caja
                item.caja_tecnico_id = usuario.id
                cantidad = item.cantidad if tipo == 'material' else 1
                db.session.add(ArmadoCajaMovimiento(armado_id=id_armado, tipo=tipo,
                    item_id=item.id_material if tipo == 'material' else item.id_equipo,
                    nombre_item=item.nombre, caja=caja, cantidad=cantidad, accion='asignacion_caja',
                    numero_serie=item.numero_serie if tipo == 'equipo' else None,
                    cantidad_anterior=cantidad, cantidad_nueva=cantidad, tecnico_id=usuario.id))
                cambios += 1
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception('No se pudo asignar el bulto del armado %s', id_armado)
        return jsonify({'message': 'No se pudo guardar la asignacion. Intenta nuevamente.'}), 500
    if cambios:
        emitir_actualizacion_armado(id_armado, 'asignacion_caja')
    return jsonify({'caja': caja, 'count': cambios, **ids}), 200


@armados_blueprint.route('/<int:id_armado>/materiales', methods=['GET'])
def listar_materiales(id_armado):
    materiales = ArmadoMaterial.query.filter_by(armado_id=id_armado).order_by(ArmadoMaterial.id_material.asc()).all()
    data = [{"id_material": m.id_material, "nombre": canonizar_nombre_material(m.nombre), "cantidad": float(m.cantidad or 0), "caja": m.caja,
             "caja_tecnico_id": m.caja_tecnico_id,
             "caja_tecnico_nombre": m.caja_tecnico.name if m.caja_tecnico else None,
             "estado_registro": m.estado_registro or "normal",
             "observacion_registro": m.observacion_registro} for m in materiales]
    return jsonify(data), 200


@armados_blueprint.route('/<int:id_armado>/materiales', methods=['PUT'])
def guardar_materiales(id_armado):
    payload = request.json or []
    if not isinstance(payload, list):
        return jsonify({"message": "Se espera una lista de materiales"}), 400

    Armado.query.get_or_404(id_armado)
    existentes = ArmadoMaterial.query.filter_by(armado_id=id_armado).all()
    por_nombre = defaultdict(list)
    for material in existentes:
        key_existente = normalizar_nombre_material(material.nombre)
        if key_existente:
            por_nombre[key_existente].append(material)
    cambios = 0

    for item in payload:
        nombre = canonizar_nombre_material(item.get("nombre"))
        if not nombre:
            continue

        id_material = item.get("id_material")
        cantidad = float(item.get("cantidad") or 0)
        cantidad_delta = float(item.get("cantidad_delta") or 0)
        caja = item.get("caja") or 'Caja 1'
        caja_tecnico_id = item.get("caja_tecnico_id")
        estado_registro = normalizar_estado_registro_material(item.get("estado_registro"))
        observacion_registro = item.get("observacion_registro")
        accion_material = normalizar_texto(item.get("accion_material") or item.get("accion") or "")
        key = normalizar_nombre_material(nombre)
        actual = None

        # Prioridad: actualizar por ID cuando venga en payload (evita cruces por nombre/acentos).
        if id_material is not None:
            try:
                id_num = int(id_material)
                actual = next((m for m in existentes if m.id_material == id_num), None)
            except (TypeError, ValueError):
                actual = None

        if actual is None:
            coincidencias = por_nombre.get(key) or []
            actual = coincidencias[0] if coincidencias else None

        if actual:
            duplicados = [
                material for material in (por_nombre.get(key) or [])
                if material.id_material != actual.id_material
            ]
            cant_actual = float(actual.cantidad or 0) + sum(float(material.cantidad or 0) for material in duplicados)
            caja_actual = actual.caja or 'Caja 1'
            if actual.nombre != nombre:
                actual.nombre = nombre
            if accion_material == "incremento":
                if cantidad_delta == 0:
                    continue
                actual.cantidad = cant_actual + cantidad_delta
                for duplicado in duplicados:
                    db.session.delete(duplicado)
                if caja_tecnico_id is not None:
                    actual.caja_tecnico_id = caja_tecnico_id
                actual.estado_registro = estado_registro
                actual.observacion_registro = observacion_registro if estado_registro == "pendiente" else None
                db.session.add(ArmadoCajaMovimiento(
                    armado_id=id_armado,
                    tipo="material",
                    item_id=actual.id_material,
                    nombre_item=actual.nombre,
                    caja=actual.caja or "Caja 1",
                    cantidad=cantidad_delta,
                    accion="incremento",
                    cantidad_anterior=cant_actual,
                    cantidad_nueva=actual.cantidad or 0,
                    tecnico_id=actual.caja_tecnico_id
                ))
                cambios += 1
                continue

            cambio = (
                (cant_actual != cantidad) or
                (caja_actual != caja) or
                (normalizar_estado_registro_material(actual.estado_registro) != estado_registro) or
                ((actual.observacion_registro or None) != (observacion_registro if estado_registro == "pendiente" else None)) or
                bool(duplicados)
            )
            if not cambio:
                continue

            actual.cantidad = cantidad
            actual.caja = caja
            actual.estado_registro = estado_registro
            actual.observacion_registro = observacion_registro if estado_registro == "pendiente" else None
            for duplicado in duplicados:
                db.session.delete(duplicado)
            if caja_tecnico_id is not None:
                actual.caja_tecnico_id = caja_tecnico_id

            db.session.add(ArmadoCajaMovimiento(
                armado_id=id_armado,
                tipo="material",
                item_id=actual.id_material,
                nombre_item=actual.nombre,
                caja=actual.caja or "Caja 1",
                cantidad=actual.cantidad or 0,
                accion="ajuste",
                cantidad_anterior=cant_actual,
                cantidad_nueva=actual.cantidad or 0,
                tecnico_id=actual.caja_tecnico_id
            ))
            cambios += 1
            continue

        nuevo = ArmadoMaterial(
            armado_id=id_armado,
            nombre=nombre,
            cantidad=cantidad,
            caja=caja,
            caja_tecnico_id=caja_tecnico_id,
            estado_registro=estado_registro,
            observacion_registro=observacion_registro if estado_registro == "pendiente" else None
        )
        db.session.add(nuevo)
        db.session.flush()

        db.session.add(ArmadoCajaMovimiento(
            armado_id=id_armado,
            tipo="material",
            item_id=nuevo.id_material,
            nombre_item=nuevo.nombre,
            caja=nuevo.caja or "Caja 1",
            cantidad=nuevo.cantidad or 0,
            accion="creacion",
            cantidad_anterior=0,
            cantidad_nueva=nuevo.cantidad or 0,
            tecnico_id=nuevo.caja_tecnico_id
        ))
        por_nombre[key] = nuevo
        cambios += 1

    db.session.commit()
    if cambios:
        emitir_actualizacion_armado(id_armado, "material")
    return jsonify({"message": "Materiales actualizados", "count": cambios}), 200


@armados_blueprint.route('/<int:id_armado>/movimientos', methods=['GET'])
def listar_movimientos(id_armado):
    movs = ArmadoCajaMovimiento.query.filter_by(armado_id=id_armado).order_by(ArmadoCajaMovimiento.fecha.desc()).all()
    data = []
    for m in movs:
        data.append({
            "id_movimiento": m.id_movimiento,
            "tipo": m.tipo,
            "item_id": m.item_id,
            "nombre_item": m.nombre_item,
            "numero_serie": m.numero_serie,
            "caja": m.caja,
            "cantidad": float(m.cantidad or 0),
            "accion": m.accion,
            "cantidad_anterior": float(m.cantidad_anterior or 0) if m.cantidad_anterior is not None else None,
            "cantidad_nueva": float(m.cantidad_nueva or 0) if m.cantidad_nueva is not None else None,
            "tecnico_id": m.tecnico_id,
            "tecnico_nombre": m.tecnico.name if m.tecnico else None,
            "fecha": m.fecha.isoformat()
        })
    return jsonify(data), 200


@armados_blueprint.route('/movimientos', methods=['GET'])
def listar_movimientos_recientes():
    """Historial global de movimientos (equipos y materiales) mÃ¡s recientes."""
    try:
        limite = int(request.args.get('limit', 20))
    except ValueError:
        limite = 20
    try:
        page = max(int(request.args.get('page', 1)), 1)
    except ValueError:
        page = 1

    armado_id = request.args.get('armado_id', type=int)
    centro_id = request.args.get('centro_id', type=int)
    cliente = (request.args.get('cliente') or '').strip()
    numero_serie = (request.args.get('numero_serie') or '').strip()

    base_query = ArmadoCajaMovimiento.query.filter(ArmadoCajaMovimiento.cantidad != 0)  # solo cambios reales
    joined_armado = False
    if armado_id:
        base_query = base_query.filter(ArmadoCajaMovimiento.armado_id == armado_id)
    if centro_id:
        if not joined_armado:
            base_query = base_query.join(Armado, Armado.id_armado == ArmadoCajaMovimiento.armado_id)
            joined_armado = True
        base_query = base_query.filter(Armado.centro_id == centro_id)
    if cliente:
        if not joined_armado:
            base_query = base_query.join(Armado, Armado.id_armado == ArmadoCajaMovimiento.armado_id)
            joined_armado = True
        base_query = (
            base_query
            .join(Centro, Centro.id_centro == Armado.centro_id)
            .join(Cliente, Cliente.id_cliente == Centro.cliente_id)
            .filter(Cliente.nombre.ilike(cliente))
        )
    if numero_serie:
        base_query = base_query.filter(
            ArmadoCajaMovimiento.numero_serie.ilike(f"%{numero_serie}%")
        )
    total = base_query.count()
    movs = (
        base_query
        .options(joinedload(ArmadoCajaMovimiento.tecnico))
        .order_by(
            ArmadoCajaMovimiento.fecha.desc(),
            ArmadoCajaMovimiento.id_movimiento.desc()
        )
        .offset((page - 1) * limite)
        .limit(limite)
        .all()
    )
    data = []
    armados_map = {}
    armado_ids = list({m.armado_id for m in movs if m.armado_id})
    if armado_ids:
        armados_map = {
            a.id_armado: a
            for a in (
                Armado.query
                .options(joinedload(Armado.centro))
                .filter(Armado.id_armado.in_(armado_ids))
                .all()
            )
        }
    for m in movs:
        armado = armados_map.get(m.armado_id)
        data.append({
            "id_movimiento": m.id_movimiento,
            "armado_id": m.armado_id,
            "tipo": m.tipo,
            "item_id": m.item_id,
            "nombre_item": m.nombre_item,
            "numero_serie": m.numero_serie,
            "caja": m.caja,
            "cantidad": float(m.cantidad or 0),
            "accion": m.accion,
            "cantidad_anterior": float(m.cantidad_anterior or 0) if m.cantidad_anterior is not None else None,
            "cantidad_nueva": float(m.cantidad_nueva or 0) if m.cantidad_nueva is not None else None,
            "tecnico_id": m.tecnico_id,
            "tecnico_nombre": m.tecnico.name if m.tecnico else None,
            "fecha": m.fecha.isoformat(),
            "centro_nombre": armado.centro.nombre if armado and armado.centro else None
        })
    return jsonify({"items": data, "total": total, "page": page, "limit": limite}), 200


@armados_blueprint.route('/<int:id_armado>/historial-equipos', methods=['GET'])
def historial_equipos_armado(id_armado):
    armado = Armado.query.get_or_404(id_armado)

    def _clave_equipo_referencia(item):
        try:
            equipo_id = int(item.get("equipo_id")) if item.get("equipo_id") not in (None, "", 0, "0") else None
        except Exception:
            equipo_id = None
        if equipo_id:
            return f"id:{equipo_id}"
        nombre = normalizar_texto(item.get("nombre") or item.get("nombre_item") or "")
        numero_serie = normalizar_texto(item.get("numero_serie") or item.get("serie_actual") or "")
        codigo = normalizar_texto(item.get("codigo") or "")
        return f"raw:{nombre}|{numero_serie}|{codigo}"

    acta_referencia = (
        ActaEntrega.query
        .filter(
            ActaEntrega.armado_id == id_armado,
            ActaEntrega.armado_equipos_json.isnot(None),
        )
        .order_by(ActaEntrega.updated_at.desc(), ActaEntrega.id_acta_entrega.desc())
        .first()
    )
    acta_equipos_referencia = []
    if acta_referencia and acta_referencia.armado_equipos_json:
        try:
            parsed_acta = json.loads(acta_referencia.armado_equipos_json) if isinstance(acta_referencia.armado_equipos_json, str) else acta_referencia.armado_equipos_json
            if isinstance(parsed_acta, list):
                acta_equipos_referencia = [item for item in parsed_acta if isinstance(item, dict)]
        except Exception:
            acta_equipos_referencia = []
    claves_referencia_acta = {
        _clave_equipo_referencia(item)
        for item in acta_equipos_referencia
    } if acta_equipos_referencia else set()

    movimientos = (
        ArmadoCajaMovimiento.query
        .filter(
            ArmadoCajaMovimiento.armado_id == id_armado,
            ArmadoCajaMovimiento.tipo == 'equipo',
            ArmadoCajaMovimiento.cantidad != 0
        )
        .order_by(ArmadoCajaMovimiento.fecha.asc(), ArmadoCajaMovimiento.id_movimiento.asc())
        .all()
    )

    equipos_actuales = {
        int(e.id_equipo): e
        for e in EquiposIP.query.filter_by(centro_id=armado.centro_id).all()
    }

    retiros_equipos = (
        RetiroTerrenoEquipo.query
        .join(RetiroTerreno, RetiroTerreno.id_retiro_terreno == RetiroTerrenoEquipo.retiro_terreno_id)
        .filter(
            RetiroTerreno.centro_id == armado.centro_id,
            RetiroTerrenoEquipo.retirado.is_(True)
        )
        .order_by(
            RetiroTerreno.fecha_retiro.desc(),
            RetiroTerreno.id_retiro_terreno.desc(),
            RetiroTerrenoEquipo.id_retiro_equipo.desc()
        )
        .all()
    )

    retiro_por_item_id = {}
    retiro_por_nombre = {}
    retiro_por_serie = {}

    def _fecha_iso_a_ts(valor):
        if not valor:
            return 0
        try:
            return datetime.fromisoformat(str(valor).replace("Z", "+00:00")).timestamp()
        except Exception:
            return 0

    for retiro_eq in retiros_equipos:
        retiro = retiro_eq.retiro
        if not retiro:
            continue
        estado_logistico_retiro = normalizar_texto(
            getattr(retiro_eq, "estado_logistico", None)
            or getattr(retiro, "estado_logistico", None)
            or ""
        )
        dato_retiro = {
            "serie_retirada": (retiro_eq.numero_serie or "").strip() or "-",
            "serie_retirada_fecha": retiro.fecha_retiro.isoformat() if retiro.fecha_retiro else None,
            "correlativo_retiro": str(retiro.id_retiro_terreno),
            "ts_retiro": datetime.combine(retiro.fecha_retiro, datetime.min.time()).timestamp() if retiro.fecha_retiro else 0,
            "estado_logistico": estado_logistico_retiro,
        }
        equipo_id = int(retiro_eq.equipo_id or 0) if retiro_eq.equipo_id else 0
        if equipo_id and equipo_id not in retiro_por_item_id:
            retiro_por_item_id[equipo_id] = dato_retiro
        nombre_key = normalizar_texto(retiro_eq.equipo_nombre or "")
        if nombre_key and nombre_key not in retiro_por_nombre:
            retiro_por_nombre[nombre_key] = dato_retiro
        serie_key = normalizar_texto(retiro_eq.numero_serie or "")
        if serie_key and serie_key not in retiro_por_serie:
            retiro_por_serie[serie_key] = dato_retiro

    def _resolver_retiro_actual(equipo_id=None, nombre="", series=None):
        try:
            equipo_id_int = int(equipo_id) if equipo_id not in (None, "", 0, "0") else 0
        except Exception:
            equipo_id_int = 0
        if equipo_id_int:
            retiro = retiro_por_item_id.get(equipo_id_int)
            if retiro:
                return retiro
        for serie in (series or []):
            serie_key = normalizar_texto(serie or "")
            if not serie_key:
                continue
            retiro = retiro_por_serie.get(serie_key)
            if retiro:
                return retiro
        nombre_key = normalizar_texto(nombre or "")
        if nombre_key:
            return retiro_por_nombre.get(nombre_key)
        return None

    def _retiro_fuera_de_centro(dato_retiro):
        estado = normalizar_texto((dato_retiro or {}).get("estado_logistico") or "")
        return estado in {"recepcionado_bodega", "revision_bodega", "baja_bodega", "eliminado", "en_bodega"}

    resumen_map = {}
    ultima_serie_por_item = {}
    eventos = []

    def _agregar_historial_serie(item, serie, fecha, correlativo=None):
        serie_limpia = (serie or "").strip()
        if not serie_limpia or serie_limpia == "-":
            return
        historial = item.setdefault("series_historial", [])
        if historial and (historial[-1].get("serie") or "").strip() == serie_limpia:
            if fecha and not historial[-1].get("fecha"):
                historial[-1]["fecha"] = fecha
            if correlativo and not historial[-1].get("correlativo"):
                historial[-1]["correlativo"] = correlativo
            return
        historial.append({
            "serie": serie_limpia,
            "fecha": fecha,
            "correlativo": correlativo,
        })

    for m in movimientos:
        item_key = int(m.item_id or 0)
        item = resumen_map.get(item_key)
        serie_mov = (m.numero_serie or "").strip()
        fecha_mov = m.fecha.isoformat() if m.fecha else None
        accion_mov = normalizar_texto(m.accion or "")
        es_devuelto_bodega = accion_mov == "devuelto_bodega"
        correlativo_match = re.search(r"reemplazo_mantencion_N(\d+)", str(m.nombre_item or ""), flags=re.IGNORECASE)
        correlativo_mov = correlativo_match.group(1) if correlativo_match else None

        serie_anterior = ultima_serie_por_item.get(item_key, "")

        if item is None:
            equipo_actual = equipos_actuales.get(item_key)
            nombre_base = (
                (equipo_actual.nombre if equipo_actual else None)
                or (m.nombre_item or "")
            )
            retiro_actual = _resolver_retiro_actual(
                equipo_id=item_key,
                nombre=nombre_base,
                series=[serie_mov]
            )
            item = {
                "item_id": item_key,
                "nombre_item": nombre_base,
                "serie_inicial": serie_mov or "-",
                "serie_inicial_fecha": fecha_mov,
                "serie_anterior_actual": "-",
                "serie_anterior_actual_fecha": None,
                "serie_actual": serie_mov or "-",
                "serie_actual_fecha": fecha_mov,
                "correlativo_ultimo": correlativo_mov,
                "serie_retirada": (retiro_actual or {}).get("serie_retirada", "-"),
                "serie_retirada_fecha": (retiro_actual or {}).get("serie_retirada_fecha"),
                "correlativo_retiro": (retiro_actual or {}).get("correlativo_retiro"),
                "devuelto_bodega": False,
                "fecha_devuelto_bodega": None,
                "serie_devuelta_bodega": "-",
                "ultimo_evento": accion_mov or "movimiento",
                "cambios": 0,
                "ultima_actualizacion": m.fecha.isoformat() if m.fecha else None,
                "series_historial": []
            }
            resumen_map[item_key] = item
            _agregar_historial_serie(item, serie_mov, fecha_mov, correlativo_mov)
        else:
            item["ultimo_evento"] = accion_mov or item.get("ultimo_evento") or "movimiento"
            item["ultima_actualizacion"] = m.fecha.isoformat() if m.fecha else item["ultima_actualizacion"]

        if es_devuelto_bodega:
            serie_base_devuelta = serie_mov or item.get("serie_actual") or item.get("serie_inicial") or "-"
            serie_actual_anterior = item.get("serie_actual") or "-"
            if serie_actual_anterior not in ("", "-"):
                item["serie_anterior_actual"] = serie_actual_anterior
                item["serie_anterior_actual_fecha"] = item.get("serie_actual_fecha")
                _agregar_historial_serie(item, serie_actual_anterior, item.get("serie_actual_fecha"), item.get("correlativo_ultimo"))
            item["devuelto_bodega"] = True
            item["fecha_devuelto_bodega"] = fecha_mov
            item["serie_devuelta_bodega"] = serie_base_devuelta or "-"
            item["serie_actual"] = "-"
            item["serie_actual_fecha"] = fecha_mov
            if serie_mov:
                ultima_serie_por_item[item_key] = serie_mov
        else:
            if item.get("devuelto_bodega"):
                item["devuelto_bodega"] = False
                item["fecha_devuelto_bodega"] = None
                item["serie_devuelta_bodega"] = "-"
            if serie_mov and serie_mov != item["serie_actual"]:
                item["cambios"] += 1
                item["serie_anterior_actual"] = item["serie_actual"] or "-"
                item["serie_anterior_actual_fecha"] = item.get("serie_actual_fecha")
                item["serie_actual"] = serie_mov
                item["serie_actual_fecha"] = fecha_mov
                _agregar_historial_serie(item, serie_mov, fecha_mov, correlativo_mov)
                if correlativo_mov:
                    item["correlativo_ultimo"] = correlativo_mov
            if serie_mov:
                ultima_serie_por_item[item_key] = serie_mov

        eventos.append({
            "id_movimiento": m.id_movimiento,
            "item_id": item_key,
            "nombre_item": m.nombre_item,
            "serie_anterior": serie_anterior or "-",
            "serie_nueva": serie_mov or "-",
            "fecha_serie_anterior": item.get("serie_anterior_actual_fecha") if item else None,
            "fecha_serie_nueva": fecha_mov,
            "correlativo": correlativo_mov,
            "numero_serie": serie_mov or "-",
            "accion": accion_mov or "-",
            "devuelto_bodega": es_devuelto_bodega,
            "tecnico_id": m.tecnico_id,
            "tecnico_nombre": m.tecnico.name if m.tecnico else None,
            "fecha": m.fecha.isoformat() if m.fecha else None
        })

    for item in resumen_map.values():
        item_key = int(item.get("item_id") or 0)
        eq_actual = equipos_actuales.get(item_key)
        serie_eq_actual = (eq_actual.numero_serie or "").strip() if eq_actual else ""
        if item.get("devuelto_bodega"):
            item["serie_actual"] = "-"
            item["serie_actual_fecha"] = item.get("fecha_devuelto_bodega") or item.get("serie_actual_fecha")
        elif serie_eq_actual:
            if (item.get("serie_actual") or "-") in ("", "-"):
                item["serie_actual"] = serie_eq_actual
            if (item.get("serie_inicial") or "-") in ("", "-"):
                item["serie_inicial"] = serie_eq_actual
            _agregar_historial_serie(item, serie_eq_actual, item.get("serie_actual_fecha"), item.get("correlativo_ultimo"))
        retiro_actual = _resolver_retiro_actual(
            equipo_id=item_key,
            nombre=item.get("nombre_item") or "",
            series=[
                item.get("serie_actual"),
                item.get("serie_anterior_actual"),
                item.get("serie_inicial"),
                item.get("serie_devuelta_bodega"),
            ],
        )
        if retiro_actual:
            item["serie_retirada"] = retiro_actual.get("serie_retirada") or "-"
            item["serie_retirada_fecha"] = retiro_actual.get("serie_retirada_fecha")
            item["correlativo_retiro"] = retiro_actual.get("correlativo_retiro")
            ts_retiro = float(retiro_actual.get("ts_retiro") or 0)
            ts_actual = _fecha_iso_a_ts(item.get("serie_actual_fecha")) or _fecha_iso_a_ts(item.get("ultima_actualizacion"))
            retiro_serie = (retiro_actual.get("serie_retirada") or "").strip()
            serie_actual_item = (item.get("serie_actual") or "").strip()
            retiro_actual_en_bodega = _retiro_fuera_de_centro(retiro_actual)
            debe_marcar_devuelto = bool(ts_retiro and ts_retiro >= ts_actual)
            if retiro_actual_en_bodega and retiro_serie and serie_actual_item and retiro_serie == serie_actual_item:
                debe_marcar_devuelto = True
            if debe_marcar_devuelto:
                if (item.get("serie_actual") or "-") not in ("", "-"):
                    item["serie_anterior_actual"] = item.get("serie_actual") or "-"
                    item["serie_anterior_actual_fecha"] = item.get("serie_actual_fecha")
                item["devuelto_bodega"] = True
                item["fecha_devuelto_bodega"] = item.get("serie_retirada_fecha")
                item["serie_devuelta_bodega"] = item.get("serie_retirada") or "-"
                item["serie_actual"] = "-"
                item["serie_actual_fecha"] = item.get("serie_retirada_fecha")
        else:
            item["serie_retirada"] = item.get("serie_retirada") or "-"
            item["serie_retirada_fecha"] = item.get("serie_retirada_fecha")
            item["correlativo_retiro"] = item.get("correlativo_retiro")

    # Fallback: si no hay movimientos historicos para un equipo, usar estado actual de planilla
    # para que "Detalle tecnico" no quede vacio.
    for equipo_id, eq in equipos_actuales.items():
        if equipo_id in resumen_map:
            continue
        nombre_eq = (eq.nombre or "").strip() or "-"
        serie_eq = (eq.numero_serie or "").strip() or "-"
        retiro_actual = _resolver_retiro_actual(
            equipo_id=equipo_id,
            nombre=nombre_eq,
            series=[serie_eq]
        )
        resumen_map[equipo_id] = {
            "item_id": equipo_id,
            "nombre_item": nombre_eq,
            "serie_inicial": serie_eq,
            "serie_inicial_fecha": None,
            "serie_anterior_actual": "-",
            "serie_anterior_actual_fecha": None,
            "serie_actual": serie_eq,
            "serie_actual_fecha": None,
            "correlativo_ultimo": None,
            "serie_retirada": (retiro_actual or {}).get("serie_retirada", "-"),
            "serie_retirada_fecha": (retiro_actual or {}).get("serie_retirada_fecha"),
            "correlativo_retiro": (retiro_actual or {}).get("correlativo_retiro"),
            "devuelto_bodega": False,
            "fecha_devuelto_bodega": None,
            "serie_devuelta_bodega": "-",
            "ultimo_evento": "estado_actual",
            "cambios": 0,
            "ultima_actualizacion": None,
            "series_historial": [],
        }
        _agregar_historial_serie(resumen_map[equipo_id], serie_eq, None, None)
        if retiro_actual:
            resumen_map[equipo_id]["devuelto_bodega"] = True
            resumen_map[equipo_id]["fecha_devuelto_bodega"] = retiro_actual.get("serie_retirada_fecha")
            resumen_map[equipo_id]["serie_devuelta_bodega"] = retiro_actual.get("serie_retirada") or "-"
            resumen_map[equipo_id]["serie_actual"] = "-"
            resumen_map[equipo_id]["serie_actual_fecha"] = retiro_actual.get("serie_retirada_fecha")

    resumen_lista = list(resumen_map.values())
    for item in resumen_lista:
        historial_series = [
            h for h in (item.get("series_historial") or [])
            if (h.get("serie") or "").strip() not in ("", "-")
        ]
        serie_inicial_entry = historial_series[0] if historial_series else {
            "serie": item.get("serie_inicial") or "-",
            "fecha": item.get("serie_inicial_fecha"),
            "correlativo": None,
        }
        item["serie_inicial"] = serie_inicial_entry.get("serie") or item.get("serie_inicial") or "-"
        item["serie_inicial_fecha"] = serie_inicial_entry.get("fecha") or item.get("serie_inicial_fecha")

        series_anteriores = historial_series[1:-1] if len(historial_series) > 2 else []

        item["series_anteriores"] = [
            {
                "serie": (h.get("serie") or "-"),
                "fecha": h.get("fecha"),
                "correlativo": h.get("correlativo"),
            }
            for h in series_anteriores
        ]
        if len(historial_series) >= 2:
            ultima_anterior = historial_series[-2]
            item["serie_anterior_actual"] = ultima_anterior.get("serie") or "-"
            item["serie_anterior_actual_fecha"] = ultima_anterior.get("fecha")
        elif not item.get("serie_anterior_actual"):
            item["serie_anterior_actual"] = "-"
            item["serie_anterior_actual_fecha"] = None

    if claves_referencia_acta:
        resumen_lista = [
            item for item in resumen_lista
            if (
                f"id:{int(item.get('item_id') or 0)}" in claves_referencia_acta
                or _clave_equipo_referencia({
                    "nombre_item": item.get("nombre_item"),
                    "serie_actual": item.get("serie_actual"),
                    "numero_serie": item.get("serie_actual"),
                    "codigo": "",
                }) in claves_referencia_acta
                or _clave_equipo_referencia({
                    "nombre_item": item.get("nombre_item"),
                    "serie_actual": item.get("serie_anterior_actual"),
                    "numero_serie": item.get("serie_anterior_actual"),
                    "codigo": "",
                }) in claves_referencia_acta
                or _clave_equipo_referencia({
                    "nombre_item": item.get("nombre_item"),
                    "serie_actual": item.get("serie_inicial"),
                    "numero_serie": item.get("serie_inicial"),
                    "codigo": "",
                }) in claves_referencia_acta
                or _clave_equipo_referencia({
                    "nombre_item": item.get("nombre_item"),
                    "serie_actual": item.get("serie_retirada"),
                    "numero_serie": item.get("serie_retirada"),
                    "codigo": "",
                }) in claves_referencia_acta
                or any(
                    _clave_equipo_referencia({
                        "nombre_item": item.get("nombre_item"),
                        "serie_actual": hist.get("serie"),
                        "numero_serie": hist.get("serie"),
                        "codigo": "",
                    }) in claves_referencia_acta
                    for hist in (item.get("series_anteriores") or [])
                )
            )
        ]

    resumen = sorted(
        resumen_lista,
        key=lambda x: (-int(x.get("cambios", 0)), str(x.get("nombre_item", "")))
    )

    total_equipos_referencia = len(acta_equipos_referencia) if acta_equipos_referencia else len(resumen)
    equipos_instalados_referencia = len([
        item
        for item in resumen
        if str(item.get("serie_actual") or "").strip() not in ("", "-") and not item.get("devuelto_bodega")
    ])
    equipos_devueltos_referencia = len([item for item in resumen if item.get("devuelto_bodega")])

    return jsonify({
        "armado": {
            "id_armado": armado.id_armado,
            "centro_id": armado.centro_id,
            "centro_nombre": armado.centro.nombre if armado.centro else None,
            "cliente_nombre": (
                armado.centro.cliente.nombre
                if armado.centro and armado.centro.cliente
                else None
            ),
            "total_equipos_referencia": total_equipos_referencia,
            "equipos_instalados_referencia": equipos_instalados_referencia,
            "equipos_devueltos_referencia": equipos_devueltos_referencia,
        },
        "resumen": resumen,
        "eventos": list(reversed(eventos))
    }), 200


@armados_blueprint.route('/movimientos/<int:id_movimiento>', methods=['DELETE'])
def eliminar_movimiento_global(id_movimiento):
    usuario = usuario_actual_desde_token()
    if not usuario or (usuario.rol or "").lower() != "admin":
        return jsonify({"message": "No autorizado"}), 403

    movimiento = ArmadoCajaMovimiento.query.get(id_movimiento)
    if not movimiento:
        return jsonify({"message": "Movimiento no encontrado"}), 404

    armado_id = movimiento.armado_id
    restauracion = None

    try:
        if movimiento.tipo == "equipo" and movimiento.item_id:
            armado = Armado.query.get(armado_id)
            equipo = EquiposIP.query.get(movimiento.item_id)
            if equipo and armado and int(equipo.centro_id or 0) == int(armado.centro_id or 0):
                base_query = ArmadoCajaMovimiento.query.filter(
                    ArmadoCajaMovimiento.armado_id == armado_id,
                    ArmadoCajaMovimiento.tipo == "equipo",
                    ArmadoCajaMovimiento.item_id == movimiento.item_id,
                    ArmadoCajaMovimiento.cantidad != 0,
                )
                ultimo_mov = base_query.order_by(
                    ArmadoCajaMovimiento.fecha.desc(),
                    ArmadoCajaMovimiento.id_movimiento.desc(),
                ).first()
                # Solo se restaura planilla si se borra el ultimo movimiento del equipo.
                if ultimo_mov and int(ultimo_mov.id_movimiento) == int(movimiento.id_movimiento):
                    mov_anterior = (
                        base_query.filter(
                            ArmadoCajaMovimiento.id_movimiento != movimiento.id_movimiento,
                            or_(
                                ArmadoCajaMovimiento.fecha < movimiento.fecha,
                                and_(
                                    ArmadoCajaMovimiento.fecha == movimiento.fecha,
                                    ArmadoCajaMovimiento.id_movimiento < movimiento.id_movimiento,
                                ),
                            ),
                        )
                        .order_by(
                            ArmadoCajaMovimiento.fecha.desc(),
                            ArmadoCajaMovimiento.id_movimiento.desc(),
                        )
                        .first()
                    )
                    serie_restaurada = (mov_anterior.numero_serie or "").strip() if mov_anterior else None
                    equipo.numero_serie = serie_restaurada or None
                    equipo.codigo = derivar_codigo_desde_serie(serie_restaurada)
                    restauracion = {
                        "equipo_id": equipo.id_equipo,
                        "serie_restaurada": equipo.numero_serie,
                        "codigo_restaurado": equipo.codigo,
                    }
    except Exception:
        # Nunca bloquear eliminacion por un error de restauracion.
        restauracion = None

    db.session.delete(movimiento)
    db.session.commit()
    emitir_actualizacion_armado(armado_id, "movimiento_deleted")
    return jsonify({
        "message": "Movimiento eliminado",
        "id_movimiento": id_movimiento,
        "restauracion": restauracion,
    }), 200


@armados_blueprint.route('/<int:id_armado>/participaciones', methods=['GET'])
def listar_participaciones(id_armado):
    participaciones = ArmadoParticipacion.query.filter_by(armado_id=id_armado).order_by(
        ArmadoParticipacion.fecha_inicio.asc(), ArmadoParticipacion.id_participacion.asc()
    ).all()
    resultado = []
    for p in participaciones:
        resultado.append({
            "id_participacion": p.id_participacion,
            "armado_id": p.armado_id,
            "tecnico_id": p.tecnico_id,
            "tecnico_nombre": p.tecnico.name if p.tecnico else None,
            "fecha_inicio": p.fecha_inicio,
            "fecha_fin": p.fecha_fin,
            "nota": p.nota
        })
    return jsonify(resultado), 200


@armados_blueprint.route('/<int:id_armado>/participaciones', methods=['POST'])
def crear_participacion(id_armado):
    data = request.json or {}
    tecnico_id = data.get('tecnico_id')
    reemplaza_tecnico_id = data.get('reemplaza_tecnico_id')
    nota = data.get('nota')
    if not tecnico_id:
        return jsonify({"message": "tecnico_id es requerido"}), 400

    armado = Armado.query.get_or_404(id_armado)

    try:
        tecnico_id = int(tecnico_id)
    except (TypeError, ValueError):
        return jsonify({"message": "tecnico_id invalido"}), 400

    try:
        reemplaza_tecnico_id = int(reemplaza_tecnico_id) if reemplaza_tecnico_id is not None else None
    except (TypeError, ValueError):
        return jsonify({"message": "reemplaza_tecnico_id invalido"}), 400

    vigentes = ArmadoParticipacion.query.filter_by(armado_id=id_armado, fecha_fin=None).all()
    hoy = datetime.utcnow().date()
    reemplaza_principal = True
    vigentes_ids = {int(v.tecnico_id or 0) for v in vigentes}

    if reemplaza_tecnico_id is not None:
        objetivos = [v for v in vigentes if int(v.tecnico_id or 0) == reemplaza_tecnico_id]
        if not objetivos:
            return jsonify({"message": "No se encontro el tecnico actual a reemplazar"}), 404
        if tecnico_id in vigentes_ids and tecnico_id != reemplaza_tecnico_id:
            return jsonify({"message": "El tecnico seleccionado ya esta asignado al armado"}), 409
        for vigente in objetivos:
            vigente.fecha_fin = hoy
        reemplaza_principal = any(int(v.tecnico_id or 0) == int(armado.tecnico_id or 0) for v in objetivos)
    else:
        for vigente in vigentes:
            vigente.fecha_fin = hoy

    nueva = None
    if tecnico_id != reemplaza_tecnico_id:
        nueva = ArmadoParticipacion(
            armado_id=id_armado,
            tecnico_id=tecnico_id,
            fecha_inicio=hoy,
            nota=nota
        )
        db.session.add(nueva)

    if reemplaza_principal:
        armado.tecnico_id = tecnico_id

    db.session.commit()

    emitir_actualizacion_armado(id_armado, "armado")
    return jsonify({"message": "Participacion creada", "id_participacion": nueva.id_participacion if nueva else None}), 201


@armados_blueprint.route('/participaciones/<int:id_participacion>', methods=['PUT'])
def actualizar_participacion(id_participacion):
    data = request.json or {}
    participacion = ArmadoParticipacion.query.get_or_404(id_participacion)
    participacion.fecha_inicio = parse_date(data.get('fecha_inicio')) or participacion.fecha_inicio
    participacion.fecha_fin = parse_date(data.get('fecha_fin'))
    participacion.nota = data.get('nota', participacion.nota)
    db.session.commit()
    emitir_actualizacion_armado(participacion.armado_id, "armado")
    return jsonify({"message": "ParticipaciÃ³n actualizada"}), 200


@armados_blueprint.route('/participaciones/<int:id_participacion>', methods=['DELETE'])
def eliminar_participacion(id_participacion):
    participacion = ArmadoParticipacion.query.get_or_404(id_participacion)
    armado = participacion.armado
    force = str(request.args.get("force", "")).lower() in ("1", "true", "si", "yes")

    # Regla de seguridad: solo permitir borrar participaciÃ³n si ese tÃ©cnico
    # no registrÃ³ movimientos en la planilla.
    if not force:
        tiene_movimientos = (
            ArmadoCajaMovimiento.query.filter(
                ArmadoCajaMovimiento.armado_id == participacion.armado_id,
                ArmadoCajaMovimiento.tecnico_id == participacion.tecnico_id
            ).first()
            is not None
        )
        if tiene_movimientos:
            return jsonify({
                "message": "No se puede eliminar: este tÃ©cnico ya registrÃ³ cambios en la planilla."
            }), 409

    db.session.delete(participacion)

    # Si era la Ãºltima participaciÃ³n, eliminar el armado completo.
    restantes = (
        ArmadoParticipacion.query.filter(
            ArmadoParticipacion.armado_id == participacion.armado_id,
            ArmadoParticipacion.id_participacion != participacion.id_participacion
        ).count()
    )
    if restantes == 0 and armado:
        db.session.delete(armado)
        db.session.commit()
        emitir_actualizacion_armado(participacion.armado_id, "armado")
        return jsonify({"message": "ParticipaciÃ³n y armado eliminados"}), 200

    # Si el tÃ©cnico activo coincide y hay otro historial, usar el mÃ¡s reciente.
    # Si no hay otro historial, conservar el tÃ©cnico actual para no violar NOT NULL.
    if armado and armado.tecnico_id == participacion.tecnico_id:
        ultimo = (
            ArmadoParticipacion.query.filter(
                ArmadoParticipacion.armado_id == armado.id_armado,
                ArmadoParticipacion.id_participacion != participacion.id_participacion
            )
            .order_by(ArmadoParticipacion.fecha_inicio.desc(), ArmadoParticipacion.id_participacion.desc())
            .first()
        )
        if ultimo:
            armado.tecnico_id = ultimo.tecnico_id

    db.session.commit()
    emitir_actualizacion_armado(participacion.armado_id, "armado")
    return jsonify({"message": "ParticipaciÃ³n eliminada"}), 200


