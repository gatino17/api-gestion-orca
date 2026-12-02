"""Audit or repair a complete assembly assignment without starting Flask."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import sys

from sqlalchemy import MetaData, Table, create_engine, inspect, select, text, update


ROOT = Path(__file__).resolve().parents[1]


def _json(datos):
    return json.dumps(datos, default=str, sort_keys=True, ensure_ascii=True, indent=2)


def _filas(conn, tabla, condicion, bloquear=True):
    consulta = select(tabla).where(condicion).order_by(*tabla.primary_key.columns)
    if bloquear:
        consulta = consulta.with_for_update()
    return [dict(fila) for fila in conn.execute(consulta).mappings()]


def planificar(conn, armado_id, origen, destino, equipos_esperados=None, adjuntos_esperados=None, bloquear=True):
    if origen == destino:
        raise ValueError('El centro de origen y destino deben ser distintos.')
    metadata = MetaData()
    tablas = {}

    def tabla(nombre):
        if nombre not in tablas:
            tablas[nombre] = Table(nombre, metadata, autoload_with=conn, resolve_fks=False)
        return tablas[nombre]

    centros, armados, equipos = (tabla(n) for n in ('centros', 'armados', 'equipos_ip'))
    centros_antes = _filas(conn, centros, centros.c.id_centro.in_([origen, destino]), bloquear)
    por_id = {c['id_centro']: c for c in centros_antes}
    if set(por_id) != {origen, destino}:
        raise ValueError('No existen ambos centros.')
    if por_id[origen]['cliente_id'] != por_id[destino]['cliente_id']:
        raise ValueError('No se permite trasladar entre clientes distintos.')
    if str(por_id[destino]['estado']).strip().lower() != 'activo':
        raise ValueError('El centro de destino debe estar activo.')
    asignaciones = _filas(conn, armados, armados.c.centro_id.in_([origen, destino]), bloquear)
    if len(asignaciones) != 1 or asignaciones[0]['id_armado'] != armado_id or asignaciones[0]['centro_id'] != origen:
        raise ValueError('Debe existir solo el armado indicado en origen y ninguno en destino.')
    equipos_antes = _filas(conn, equipos, equipos.c.centro_id.in_([origen, destino]), bloquear)
    if any(e['centro_id'] != origen for e in equipos_antes):
        raise ValueError('El destino ya tiene equipos: se requiere revisar antes de combinar planillas.')
    if equipos_esperados is not None and len(equipos_antes) != equipos_esperados:
        raise ValueError('La cantidad de equipos cambio respecto de la auditoria.')

    relacionados = {}
    inspector = inspect(conn)
    nombres = inspector.get_table_names()
    for nombre in sorted(nombres):
        columnas = {c['name'] for c in inspector.get_columns(nombre)}
        if 'armado_id' not in columnas:
            continue
        hija = tabla(nombre)
        filas = _filas(conn, hija, hija.c.armado_id == armado_id, bloquear)
        if not filas:
            continue
        if 'centro_id' in columnas or nombre == 'armados_actividades_instalacion':
            raise ValueError('Hay documentos o actividades con centro propio; requieren revisar su traslado.')
        relacionados[nombre] = filas
    adjuntos = relacionados.get('armados_observacion_imagenes', [])
    if adjuntos_esperados is not None and len(adjuntos) != adjuntos_esperados:
        raise ValueError('La cantidad de adjuntos cambio respecto de la auditoria.')

    # Estos registros pertenecen al centro historico, no al armado que se corrige.
    historicos = {}
    for nombre in ('soporte', 'mantenciones', 'instalaciones_nuevas', 'levantamientos', 'actas_entrega', 'ceses', 'retiros', 'traslados'):
        if nombre not in nombres:
            continue
        t = tabla(nombre)
        if 'centro_id' in t.c:
            historicos[nombre] = _filas(conn, t, t.c.centro_id.in_([origen, destino]), bloquear)
    antes = {'centros': centros_antes, 'armados': asignaciones, 'equipos_ip': equipos_antes,
             'relacionados': relacionados, 'historicos': historicos}
    return {'armado_id': armado_id, 'origen': origen, 'destino': destino, 'antes': antes,
            'tablas': tablas, 'equipos': len(equipos_antes), 'adjuntos': len(adjuntos)}


def guardar_respaldo(plan, ruta):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    contenido = {'creado_utc': datetime.now(timezone.utc).isoformat(), 'armado_id': plan['armado_id'],
                 'origen': plan['origen'], 'destino': plan['destino'], 'antes': plan['antes']}
    with ruta.open('x', encoding='utf-8') as archivo:
        archivo.write(_json(contenido))
        archivo.flush()
        os.fsync(archivo.fileno())


def aplicar(conn, plan):
    tablas = plan['tablas']
    armados, equipos = tablas['armados'], tablas['equipos_ip']
    cambiado = conn.execute(update(armados).where(
        armados.c.id_armado == plan['armado_id'], armados.c.centro_id == plan['origen']
    ).values(centro_id=plan['destino']))
    if cambiado.rowcount != 1:
        raise ValueError('El armado cambio durante la correccion.')
    ids = [e['id_equipo'] for e in plan['antes']['equipos_ip']]
    if ids:
        cambiados = conn.execute(update(equipos).where(
            equipos.c.id_equipo.in_(ids), equipos.c.centro_id == plan['origen']
        ).values(centro_id=plan['destino']))
        if cambiados.rowcount != plan['equipos']:
            raise ValueError('Los equipos cambiaron durante la correccion.')

    esperado = dict(plan['antes']['armados'][0], centro_id=plan['destino'])
    if _filas(conn, armados, armados.c.id_armado == plan['armado_id']) != [esperado]:
        raise ValueError('La verificacion del armado no coincide.')
    esperados = [dict(e, centro_id=plan['destino']) for e in plan['antes']['equipos_ip']]
    if _filas(conn, equipos, equipos.c.centro_id.in_([plan['origen'], plan['destino']])) != esperados:
        raise ValueError('La verificacion de la planilla no coincide.')
    centros = tablas['centros']
    if _filas(conn, centros, centros.c.id_centro.in_([plan['origen'], plan['destino']])) != plan['antes']['centros']:
        raise ValueError('Los datos de los centros cambiaron durante la correccion.')
    for nombre, filas in plan['antes']['relacionados'].items():
        t = tablas[nombre]
        if _filas(conn, t, t.c.armado_id == plan['armado_id']) != filas:
            raise ValueError('Cambio inesperado en los registros vinculados al armado.')
    for nombre, filas in plan['antes']['historicos'].items():
        t = tablas[nombre]
        if _filas(conn, t, t.c.centro_id.in_([plan['origen'], plan['destino']])) != filas:
            raise ValueError('Cambio inesperado en el historial de los centros.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--armado', type=int, required=True)
    parser.add_argument('--origen', type=int, required=True)
    parser.add_argument('--destino', type=int, required=True)
    parser.add_argument('--equipos-esperados', type=int)
    parser.add_argument('--adjuntos-esperados', type=int)
    parser.add_argument('--aplicar', action='store_true')
    parser.add_argument('--respaldo', type=Path)
    args = parser.parse_args()
    if args.aplicar and (args.respaldo is None or args.equipos_esperados is None or args.adjuntos_esperados is None):
        parser.error('--aplicar requiere --respaldo, --equipos-esperados y --adjuntos-esperados.')
    engine = None
    try:
        # Carga solo la configuracion; nunca create_app, migraciones ni servicios SMTP.
        spec = importlib.util.spec_from_file_location('_orca_config_reasignacion', ROOT / 'app' / 'config.py')
        config = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(config)
        engine = create_engine(config.Config.SQLALCHEMY_DATABASE_URI, connect_args={'connect_timeout': 10})
        with engine.begin() as conn:
            if conn.dialect.name == 'postgresql':
                if not args.aplicar:
                    conn.execute(text('SET TRANSACTION READ ONLY'))
                conn.execute(text("SET LOCAL lock_timeout = '10s'"))
                conn.execute(text("SET LOCAL statement_timeout = '30s'"))
            plan = planificar(conn, args.armado, args.origen, args.destino,
                              args.equipos_esperados, args.adjuntos_esperados, bloquear=args.aplicar)
            if args.aplicar:
                guardar_respaldo(plan, args.respaldo)
                aplicar(conn, plan)
        resumen = {k: plan[k] for k in ('armado_id', 'origen', 'destino', 'equipos', 'adjuntos')}
        resumen.update(aplicado=args.aplicar,
                       registros_conservados={n: len(f) for n, f in plan['antes']['relacionados'].items()},
                       historial_conservado={n: len(f) for n, f in plan['antes']['historicos'].items()})
        print(json.dumps(resumen, sort_keys=True))
        return 0
    except ValueError as exc:
        print('Correccion cancelada: ' + str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        # No mostrar credenciales ni datos de conexion en errores de SQLAlchemy.
        print('Correccion cancelada sin confirmar cambios: ' + type(exc).__name__, file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == '__main__':
    raise SystemExit(main())
