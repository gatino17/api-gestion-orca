from sqlalchemy import inspect, text


def ensure_revision_ip_schema(engine):
    with engine.begin() as connection:
        postgres = connection.dialect.name == 'postgresql'
        if postgres:
            connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            connection.execute(text("SET LOCAL statement_timeout = '30s'"))
            connection.execute(text('SELECT pg_advisory_xact_lock(84573224)'))
        additions = {
            'revision_equipos_detalles': {'ip_configurada': 'VARCHAR(15)'},
            'reservas_equipos_trabajo': {
                'equipo_aplicado_id': 'INTEGER REFERENCES equipos_ip(id_equipo) ON DELETE SET NULL',
                'fecha_aplicacion': 'TIMESTAMP',
            },
        }
        for table, fields in additions.items():
            inspector = inspect(connection)
            if not inspector.has_table(table):
                continue
            columns = {column['name'] for column in inspector.get_columns(table)}
            for name, definition in fields.items():
                if name not in columns:
                    connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {definition}'))
        if postgres and inspect(connection).has_table('reservas_equipos_trabajo'):
            checks = inspect(connection).get_check_constraints('reservas_equipos_trabajo')
            if any(c['name'] == 'ck_reserva_estado' and 'aplicado' not in c['sqltext'] for c in checks):
                connection.execute(text('ALTER TABLE reservas_equipos_trabajo DROP CONSTRAINT ck_reserva_estado'))
                connection.execute(text("ALTER TABLE reservas_equipos_trabajo ADD CONSTRAINT ck_reserva_estado CHECK (estado IN ('reservado', 'cancelado', 'aplicado'))"))
