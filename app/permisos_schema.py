from sqlalchemy import inspect, text


COLUMNAS_CONEXION = (
    ('boca_conexion_numero', 'VARCHAR(20)'),
    ('boca_conexion_nombre', 'VARCHAR(150)'),
)


def ensure_permisos_conexion_schema(engine):
    return _ensure_columnas(engine, COLUMNAS_CONEXION)


def ensure_permisos_pendientes_schema(engine):
    return _ensure_columnas(engine, (('trabajo_pendiente', 'TEXT'),))


def ensure_mantenciones_campos_schema(engine):
    return _ensure_columnas(engine, COLUMNAS_CONEXION + (('trabajo_pendiente', 'TEXT'),), 'mantenciones_terreno')


def ensure_retiros_campos_schema(engine):
    return _ensure_columnas(engine, (('fecha_salida', 'DATE'),), 'retiros_terreno')


def _ensure_columnas(engine, columnas, tabla='permisos_trabajo'):
    with engine.begin() as connection:
        postgres = connection.dialect.name == 'postgresql'
        if postgres:
            connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            connection.execute(text("SET LOCAL statement_timeout = '30s'"))
            connection.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': 84573228})
        inspector = inspect(connection)
        if not inspector.has_table(tabla):
            raise RuntimeError(f'No existe la tabla {tabla} para actualizar el esquema.')
        existentes = {column['name'] for column in inspector.get_columns(tabla)}
        agregadas = []
        for nombre, tipo in columnas:
            if nombre not in existentes:
                condicion = 'IF NOT EXISTS ' if postgres else ''
                connection.execute(text(f'ALTER TABLE {tabla} ADD COLUMN {condicion}{nombre} {tipo}'))
                agregadas.append(nombre)
    return agregadas
