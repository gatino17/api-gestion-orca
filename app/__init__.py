import os
from flask import Flask
from flask_cors import CORS
from sqlalchemy import text
from .config import Config
from .database import db
from .ticket_iso_schema import ensure_ticket_iso_schema
from .soporte_schema import ensure_soporte_schema
from .revision_ip_schema import ensure_revision_ip_schema
from .actividades_cancelacion import ensure_actividades_cancelacion_schema
from .permisos_schema import ensure_permisos_conexion_schema, ensure_permisos_pendientes_schema, ensure_mantenciones_campos_schema, ensure_retiros_campos_schema
from .smtp_config import configurar_smtp_desde_archivo
from flask import send_from_directory
from .socketio_ext import socketio

from .routes.status_routes import status_blueprint

from .routes.clientes_routes import clientes_blueprint
from .routes.user_routes import user_blueprint
from .routes.auth_routes import auth_blueprint
from .routes.razones_sociales_routes import razones_sociales_blueprint
from .routes.centros_routes import centros_blueprint

from .routes.equipos_routes import equipos_bp
from .routes.conexiones_especiales_routes import conexiones_bp

from .routes.encargados_routes import encargados_bp
from .routes.actividades_routes import actividades_blueprint

from .routes.retiros_routes import retiros_blueprint
from .routes.ceses_routes import ceses_blueprint
from .routes.inventarios_routes import inventarios_blueprint
from .routes.traslados_routes import traslados_blueprint
from .routes.mantenciones_routes import mantenciones_blueprint
from .routes.mantencion_preventiva_routes import mantencion_preventiva_blueprint
from .routes.levantamientos_routes import levantamientos_blueprint
from .routes.instalaciones_routes import instalaciones_blueprint
from .routes.servicios_adicionales_routes import servicios_blueprint
from .routes.filtro_routes import filtro_blueprint

from .routes.actas_routes import actas_blueprint
from .routes.soporte_routes import soporte_blueprint
from .routes.ticket_iso_routes import ticket_iso_blueprint
from .routes.consultascentro_historial_routes import consultascentro_historial_bp
from .routes.armados_routes import armados_blueprint
from .routes.armado_observacion_routes import armado_observacion_blueprint
from .routes.actas_entrega_routes import actas_entrega_blueprint
from .routes.permisos_trabajo_routes import permisos_trabajo_blueprint
from .routes.mantenciones_terreno_routes import mantenciones_terreno_blueprint
from .routes.mantencion_intervenciones_routes import mantencion_intervenciones_bp
from .routes.retiros_terreno_routes import retiros_terreno_blueprint
from .routes.levantamientos_terreno_routes import levantamientos_terreno_blueprint
from .routes.roles_routes import roles_blueprint
from .routes.tecnico_bloqueos_routes import tecnico_bloqueos_blueprint
from .routes.revision_equipos_routes import revision_equipos_blueprint
from .routes.rendiciones_routes import rendiciones_blueprint
from .routes.diagramas_routes import diagramas_blueprint
from .permissions import seed_default_roles



def create_folders():
    """
    Crear carpetas necesarias para almacenar imágenes o documentos
    """
    folders = ['uploads/retiros_img',
                'uploads/inventarios_docs',
                  'uploads/ceses_docs',
                  'uploads/traslados_docs',
                  'uploads/mantenciones_docs',
                  'uploads/levantamientos_docs',
                  'uploads/instalaciones_docs',
                  'uploads/servicios_docs']

    for folder in folders:
        if not os.path.exists(folder):
            os.makedirs(folder)
            print(f"Carpeta creada: {folder}")

def create_app():

    
    
        
    create_folders()
# Crear carpetas antes de iniciar la app
    app = Flask(__name__)
    app.config.from_object(Config)
    configurar_smtp_desde_archivo(app)

     # Habilitar CORS específicamente para las rutas que empiezan con /api
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    db.init_app(app)
    socketio.init_app(app, cors_allowed_origins="*")

    # Registrar rutas
    app.register_blueprint(user_blueprint, url_prefix='/api/users')
    app.register_blueprint(auth_blueprint, url_prefix='/api/auth')
    app.register_blueprint(clientes_blueprint, url_prefix='/api/clientes')
    app.register_blueprint(razones_sociales_blueprint, url_prefix='/api/razones_sociales')
    app.register_blueprint(centros_blueprint, url_prefix='/api/centros')

    app.register_blueprint(status_blueprint, url_prefix='/api/status') 

        # Nuevas rutas para equipos y conexiones especiales
    app.register_blueprint(equipos_bp, url_prefix='/api/equipos')
    app.register_blueprint(conexiones_bp, url_prefix='/api/conexiones')

    app.register_blueprint(encargados_bp, url_prefix='/api/encargados')
    app.register_blueprint(actividades_blueprint, url_prefix='/api/actividades')

    # Registrar el blueprint de retiros
    app.register_blueprint(retiros_blueprint, url_prefix='/api/retiros')
    app.register_blueprint(ceses_blueprint, url_prefix='/api/ceses')
    app.register_blueprint(inventarios_blueprint, url_prefix='/api/inventarios') 
    app.register_blueprint(traslados_blueprint, url_prefix='/api/traslados')
    app.register_blueprint(mantenciones_blueprint, url_prefix='/api/mantenciones')
    app.register_blueprint(mantencion_preventiva_blueprint, url_prefix='/api/mantencion_preventiva')
    app.register_blueprint(levantamientos_blueprint, url_prefix='/api/levantamientos')
    app.register_blueprint(instalaciones_blueprint, url_prefix='/api/instalaciones')
    app.register_blueprint(servicios_blueprint, url_prefix='/api/servicios_adicionales')

    app.register_blueprint(filtro_blueprint, url_prefix='/api/filtro')
    app.register_blueprint(actas_blueprint, url_prefix='/api/actas')

    app.register_blueprint(soporte_blueprint, url_prefix='/api/soporte')
    app.register_blueprint(ticket_iso_blueprint, url_prefix='/api/ticket-iso')
    app.register_blueprint(consultascentro_historial_bp, url_prefix='/api/consultas_centro')
    app.register_blueprint(armados_blueprint, url_prefix='/api/armados')
    app.register_blueprint(armado_observacion_blueprint, url_prefix='/api/armados')
    app.register_blueprint(actas_entrega_blueprint, url_prefix='/api/actas_entrega')
    app.register_blueprint(permisos_trabajo_blueprint, url_prefix='/api/permisos_trabajo')
    app.register_blueprint(mantenciones_terreno_blueprint, url_prefix='/api/mantenciones_terreno')
    app.register_blueprint(mantencion_intervenciones_bp, url_prefix='/api/intervenciones-mantencion')
    app.register_blueprint(retiros_terreno_blueprint, url_prefix='/api/retiros_terreno')
    app.register_blueprint(levantamientos_terreno_blueprint, url_prefix='/api/levantamientos_terreno')
    app.register_blueprint(roles_blueprint, url_prefix='/api/roles')
    app.register_blueprint(tecnico_bloqueos_blueprint, url_prefix='/api/tecnico_bloqueos')
    app.register_blueprint(revision_equipos_blueprint, url_prefix='/api/revision_equipos')
    app.register_blueprint(rendiciones_blueprint, url_prefix='/api/rendiciones')
    app.register_blueprint(diagramas_blueprint, url_prefix='/api/diagramas')
      
    
  # Ruta para servir archivos desde la carpeta `uploads`
    @app.route('/api/uploads/<path:filename>')
    def serve_uploads(filename):
        """
        Servir archivos estáticos desde la carpeta uploads.
        """
        uploads_dir = os.path.join(app.root_path, 'uploads')  # Asegura la ruta completa
        return send_from_directory(uploads_dir, filename)

    with app.app_context():
        db.create_all()
        ensure_revision_ip_schema(db.engine)
        ensure_permisos_conexion_schema(db.engine)
        ensure_permisos_pendientes_schema(db.engine)
        ensure_mantenciones_campos_schema(db.engine)
        ensure_retiros_campos_schema(db.engine)
        ensure_actividades_cancelacion_schema(db.engine)
        ensure_soporte_schema(db.engine)
        columnas_ticket_iso = ensure_ticket_iso_schema(db.engine)
        if columnas_ticket_iso:
            print('[schema] Ticket ISO actualizado: ' + ', '.join(columnas_ticket_iso))
        _db_execute = db.session.execute
        migration_lock_key = 84573219
        try:
            migration_lock_ok = bool(
                _db_execute(
                    text("SELECT pg_try_advisory_lock(:key)"),
                    {"key": migration_lock_key}
                ).scalar()
            )
        except Exception:
            migration_lock_ok = True

        def _schema_exec(statement, params=None):
            if not migration_lock_ok:
                return None
            try:
                _db_execute(text("SET LOCAL lock_timeout = '1200ms'"))
                if params is None:
                    return _db_execute(statement)
                return _db_execute(statement, params)
            except Exception as exc:
                db.session.rollback()
                msg = str(exc).lower()
                if "deadlock detected" in msg or "lock timeout" in msg or "canceling statement due to lock timeout" in msg:
                    print(f"[schema] migracion omitida por lock: {str(statement).strip()[:120]}")
                    return None
                raise

        if not migration_lock_ok:
            print("[schema] migraciones automaticas omitidas: otro proceso mantiene el lock de esquema")
        # Compat de esquema: snapshot de numero_serie por movimiento de caja.
        _schema_exec(
            text(
                """
                ALTER TABLE armado_caja_movimientos
                ADD COLUMN IF NOT EXISTS numero_serie VARCHAR(60)
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE armados
                ADD COLUMN IF NOT EXISTS total_cajas_manual INTEGER
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE armados
                ADD COLUMN IF NOT EXISTS cajas_estado_json TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE armados
                ADD COLUMN IF NOT EXISTS check_tecnico_fecha DATE
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE actividades
                ADD COLUMN IF NOT EXISTS soporte_id INTEGER REFERENCES soporte(id_soporte) ON DELETE SET NULL
                """
            )
        )
        _schema_exec(text("CREATE INDEX IF NOT EXISTS ix_actividades_soporte_id ON actividades (soporte_id)"))
        _schema_exec(
            text(
                """
                ALTER TABLE centros
                ADD COLUMN IF NOT EXISTS es_central BOOLEAN DEFAULT FALSE
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE equipos_ip
                ADD COLUMN IF NOT EXISTS estado_registro VARCHAR(20)
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE equipos_ip
                ADD COLUMN IF NOT EXISTS observacion_registro TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE armados_materiales
                ADD COLUMN IF NOT EXISTS estado_registro VARCHAR(20)
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE armados_materiales
                ADD COLUMN IF NOT EXISTS observacion_registro TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                UPDATE centros
                SET es_central = FALSE
                WHERE es_central IS NULL
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE actas_entrega
                ADD COLUMN IF NOT EXISTS firma_tecnico_1 VARCHAR(255)
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE actas_entrega
                ADD COLUMN IF NOT EXISTS firma_tecnico_2 VARCHAR(255)
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE actas_entrega
                ADD COLUMN IF NOT EXISTS firma_recepciona VARCHAR(255)
                """
            )
        )
        # Firmas en base64 pueden superar 255 caracteres; asegurar columnas tipo TEXT.
        _schema_exec(
            text(
                """
                ALTER TABLE actas_entrega
                ALTER COLUMN firma_tecnico_1 TYPE TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE actas_entrega
                ALTER COLUMN firma_tecnico_2 TYPE TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE actas_entrega
                ALTER COLUMN firma_recepciona TYPE TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE actas_entrega
                ADD COLUMN IF NOT EXISTS tipo_instalacion VARCHAR(30) DEFAULT 'instalacion'
                """
            )
        )
        _schema_exec(
            text(
                """
                UPDATE actas_entrega
                SET tipo_instalacion = 'instalacion'
                WHERE tipo_instalacion IS NULL OR TRIM(tipo_instalacion) = ''
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE permisos_trabajo
                ADD COLUMN IF NOT EXISTS firma_tecnico_1 TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE permisos_trabajo
                ADD COLUMN IF NOT EXISTS firma_tecnico_2 TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE mantenciones_terreno
                ADD COLUMN IF NOT EXISTS actividad_id INTEGER
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE mantenciones_terreno
                ADD COLUMN IF NOT EXISTS responsabilidad VARCHAR(20)
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE mantenciones_terreno
                ADD COLUMN IF NOT EXISTS evidencia_foto TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE mantenciones_terreno
                ADD COLUMN IF NOT EXISTS checklist_equipos TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE soporte
                ADD COLUMN IF NOT EXISTS case_code VARCHAR(120)
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE soporte
                ADD COLUMN IF NOT EXISTS ismael_id_origen VARCHAR(80)
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE soporte
                ADD COLUMN IF NOT EXISTS external_case_key VARCHAR(160)
                """
            )
        )
        _schema_exec(text("ALTER TABLE soporte ADD COLUMN IF NOT EXISTS creado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL"))
        _schema_exec(text("ALTER TABLE soporte ADD COLUMN IF NOT EXISTS creado_por_nombre VARCHAR(120)"))
        _schema_exec(
            text(
                """
                ALTER TABLE soporte
                ADD COLUMN IF NOT EXISTS subcategoria_falla VARCHAR(80)
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE soporte
                ADD COLUMN IF NOT EXISTS permiso_trabajo BOOLEAN DEFAULT FALSE
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE soporte
                ADD COLUMN IF NOT EXISTS prioridad VARCHAR(20) DEFAULT 'media'
                """
            )
        )
        _schema_exec(
            text(
                """
                DO $$
                DECLARE tipo_check TEXT;
                BEGIN
                    SELECT pg_get_constraintdef(oid)
                    INTO tipo_check
                    FROM pg_constraint
                    WHERE conrelid = 'soporte'::regclass
                      AND conname = 'soporte_tipo_check';

                    IF tipo_check IS NULL OR POSITION('terceros' IN LOWER(tipo_check)) > 0 THEN
                        ALTER TABLE soporte DROP CONSTRAINT IF EXISTS soporte_tipo_check;
                        ALTER TABLE soporte
                        ADD CONSTRAINT soporte_tipo_check
                        CHECK (tipo IN ('terreno', 'remoto'));
                    END IF;
                END $$;
                """
            )
        )
        # Sin DEFAULT para no convertir soportes historicos en correos pendientes.
        _schema_exec(text("ALTER TABLE soporte ADD COLUMN IF NOT EXISTS correo_enviado BOOLEAN"))
        _schema_exec(text("ALTER TABLE soporte ADD COLUMN IF NOT EXISTS fecha_envio_correo TIMESTAMP WITH TIME ZONE"))
        _schema_exec(text("ALTER TABLE soporte ADD COLUMN IF NOT EXISTS correo_enviado_por VARCHAR(120)"))
        _schema_exec(
            text(
                """
                ALTER TABLE users
                ADD COLUMN IF NOT EXISTS supervisor_areas TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE encargados
                ADD COLUMN IF NOT EXISTS user_id INTEGER
                """
            )
        )
        _schema_exec(
            text(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS uq_encargados_user_id
                ON encargados(user_id)
                """
            )
        )
        _schema_exec(
            text(
                """
                CREATE TABLE IF NOT EXISTS roles (
                    id_role SERIAL PRIMARY KEY,
                    nombre VARCHAR(60) UNIQUE NOT NULL,
                    descripcion VARCHAR(255)
                )
                """
            )
        )
        _schema_exec(
            text(
                """
                CREATE TABLE IF NOT EXISTS role_pages (
                    id_role_page SERIAL PRIMARY KEY,
                    role_id INTEGER NOT NULL REFERENCES roles(id_role) ON DELETE CASCADE,
                    page_key VARCHAR(80) NOT NULL
                )
                """
            )
        )
        _schema_exec(
            text(
                """
                CREATE TABLE IF NOT EXISTS soporte_case_tomados (
                    id_case_tomado SERIAL PRIMARY KEY,
                    case_code VARCHAR(120) UNIQUE,
                    ismael_id VARCHAR(80),
                    origen VARCHAR(40) NOT NULL DEFAULT 'ismael',
                    created_at TIMESTAMP NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE soporte_case_tomados
                ADD COLUMN IF NOT EXISTS ismael_id VARCHAR(80)
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE soporte_case_tomados
                ALTER COLUMN case_code DROP NOT NULL
                """
            )
        )
        _schema_exec(
            text(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS uq_soporte_case_tomados_ismael_id
                ON soporte_case_tomados(ismael_id)
                WHERE ismael_id IS NOT NULL
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE retiros_terreno
                ADD COLUMN IF NOT EXISTS observacion_bodega TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE retiros_terreno
                ADD COLUMN IF NOT EXISTS recepcion_bodega_por VARCHAR(120)
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE retiros_terreno
                ADD COLUMN IF NOT EXISTS recepcion_bodega_user_id INTEGER
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE retiros_terreno
                ADD COLUMN IF NOT EXISTS fecha_recepcion_bodega TIMESTAMP
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE retiros_terreno_equipos
                ADD COLUMN IF NOT EXISTS recibido_bodega BOOLEAN DEFAULT FALSE
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE retiros_terreno_equipos
                ADD COLUMN IF NOT EXISTS modalidad_retorno VARCHAR(30) DEFAULT 'despacho_orca'
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE retiros_terreno_equipos
                ADD COLUMN IF NOT EXISTS estado_logistico VARCHAR(30) DEFAULT 'en_transito_bodega'
                """
            )
        )
        _schema_exec(
            text(
                """
                UPDATE retiros_terreno_equipos
                SET estado_logistico = CASE
                    WHEN COALESCE(recibido_bodega, FALSE) = TRUE THEN 'recepcionado_bodega'
                    WHEN COALESCE(retirado, FALSE) = TRUE THEN 'en_transito_bodega'
                    ELSE 'sin_movimiento'
                END
                WHERE estado_logistico IS NULL OR estado_logistico = ''
                """
            )
        )
        _schema_exec(
            text(
                """
                CREATE TABLE IF NOT EXISTS tecnico_bloqueos (
                    id_bloqueo SERIAL PRIMARY KEY,
                    tecnico_id INTEGER NOT NULL REFERENCES encargados(id_encargado) ON DELETE CASCADE,
                    tipo VARCHAR(30) NOT NULL,
                    fecha_inicio DATE NOT NULL,
                    fecha_fin DATE NOT NULL,
                    motivo TEXT,
                    estado VARCHAR(20) NOT NULL DEFAULT 'activo',
                    created_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE revision_equipos_detalles
                ADD COLUMN IF NOT EXISTS disponible_bodega BOOLEAN DEFAULT FALSE
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE revision_equipos_detalles
                ADD COLUMN IF NOT EXISTS fecha_disponible_bodega TIMESTAMP
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE revision_equipos_detalles
                ADD COLUMN IF NOT EXISTS bodega_equipo_id INTEGER REFERENCES bodega_inventario_equipos(id_bodega_equipo) ON DELETE SET NULL
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE revision_equipos_ordenes
                ADD COLUMN IF NOT EXISTS checklist_json TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                CREATE TABLE IF NOT EXISTS revision_equipos_eventos (
                    id_evento SERIAL PRIMARY KEY,
                    revision_orden_id INTEGER NOT NULL REFERENCES revision_equipos_ordenes(id_revision_orden) ON DELETE CASCADE,
                    revision_detalle_id INTEGER REFERENCES revision_equipos_detalles(id_revision_detalle) ON DELETE SET NULL,
                    evento VARCHAR(60) NOT NULL,
                    resultado VARCHAR(30),
                    observacion TEXT,
                    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                    user_nombre VARCHAR(120),
                    created_at TIMESTAMP NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE rendiciones_gastos
                ADD COLUMN IF NOT EXISTS edicion_solicitada BOOLEAN DEFAULT FALSE
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE rendiciones_gastos
                ADD COLUMN IF NOT EXISTS edicion_motivo TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE rendiciones_gastos
                ADD COLUMN IF NOT EXISTS edicion_respuesta TEXT
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE rendiciones_gastos
                ADD COLUMN IF NOT EXISTS edicion_solicitada_at TIMESTAMP
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE rendiciones_gastos
                ADD COLUMN IF NOT EXISTS edicion_resuelta_at TIMESTAMP
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE rendiciones_gastos
                ADD COLUMN IF NOT EXISTS editable_hasta TIMESTAMP
                """
            )
        )
        _schema_exec(
            text(
                """
                ALTER TABLE retiros_terreno
                ADD COLUMN IF NOT EXISTS estado_edicion VARCHAR(30) DEFAULT 'finalizado'
                """
            )
        )
        _schema_exec(
            text(
                """
                UPDATE retiros_terreno
                SET estado_edicion = 'finalizado'
                WHERE estado_edicion IS NULL OR TRIM(estado_edicion) = ''
                """
            )
        )
        _schema_exec(text("ALTER TABLE bodega_inventario_equipos ADD COLUMN IF NOT EXISTS estado_asignacion VARCHAR(30) DEFAULT 'en_bodega'"))
        _schema_exec(text("ALTER TABLE bodega_inventario_equipos ADD COLUMN IF NOT EXISTS tecnico_asignado_id INTEGER REFERENCES users(id) ON DELETE SET NULL"))
        _schema_exec(text("ALTER TABLE bodega_inventario_equipos ADD COLUMN IF NOT EXISTS tecnico_asignado_nombre VARCHAR(120)"))
        _schema_exec(text("ALTER TABLE bodega_inventario_equipos ADD COLUMN IF NOT EXISTS asignado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL"))
        _schema_exec(text("ALTER TABLE bodega_inventario_equipos ADD COLUMN IF NOT EXISTS asignado_por_nombre VARCHAR(120)"))
        _schema_exec(text("ALTER TABLE bodega_inventario_equipos ADD COLUMN IF NOT EXISTS fecha_asignacion TIMESTAMP"))
        _schema_exec(text("ALTER TABLE bodega_inventario_equipos ADD COLUMN IF NOT EXISTS fecha_devolucion TIMESTAMP"))
        _schema_exec(text("ALTER TABLE bodega_inventario_equipos ADD COLUMN IF NOT EXISTS observacion_asignacion TEXT"))
        _schema_exec(text("ALTER TABLE bodega_inventario_equipos ADD COLUMN IF NOT EXISTS observacion_devolucion TEXT"))
        _schema_exec(text("ALTER TABLE bodega_inventario_escaneos ADD COLUMN IF NOT EXISTS categoria_seleccionada VARCHAR(120)"))
        _schema_exec(text("ALTER TABLE bodega_inventario_escaneos ADD COLUMN IF NOT EXISTS tipo_seleccionado VARCHAR(160)"))
        _schema_exec(text("ALTER TABLE bodega_inventario_escaneos ADD COLUMN IF NOT EXISTS revision_area VARCHAR(30)"))
        _schema_exec(text("ALTER TABLE cambios_equipo_mantencion ADD COLUMN IF NOT EXISTS estado_logistico VARCHAR(30) DEFAULT 'en_transito_bodega'"))
        _schema_exec(text("ALTER TABLE cambios_equipo_mantencion ADD COLUMN IF NOT EXISTS recepcion_bodega_por VARCHAR(120)"))
        _schema_exec(text("ALTER TABLE cambios_equipo_mantencion ADD COLUMN IF NOT EXISTS fecha_recepcion_bodega TIMESTAMP"))
        _schema_exec(text("ALTER TABLE cambios_equipo_mantencion ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"))
        _schema_exec(
            text(
                """
                UPDATE cambios_equipo_mantencion
                SET estado_logistico = 'en_transito_bodega'
                WHERE estado_logistico IS NULL OR TRIM(estado_logistico) = ''
                """
            )
        )
        _schema_exec(text("ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS fecha_recepcion_centro TIMESTAMP"))
        _schema_exec(text("ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS tipo_despacho VARCHAR(20) DEFAULT 'total'"))
        _schema_exec(text("ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS modalidad_salida VARCHAR(30) DEFAULT 'guia'"))
        _schema_exec(text("ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS cajas_json TEXT"))
        _schema_exec(text("ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS estado VARCHAR(40) DEFAULT 'en_transito_centro'"))
        _schema_exec(text("ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS motivo_cancelacion TEXT"))
        _schema_exec(text("ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS fecha_cancelacion TIMESTAMP"))
        _schema_exec(text("ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS cancelado_por_id INTEGER"))
        _schema_exec(text("ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS cancelado_por_nombre VARCHAR(100)"))
        _schema_exec(text("ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"))
        _schema_exec(text("ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"))
        _schema_exec(
            text(
                """
                DO $$
                BEGIN
                    IF EXISTS (
                        SELECT 1
                        FROM pg_indexes
                        WHERE schemaname = current_schema()
                          AND tablename = 'armados_guias_salida'
                          AND indexname = 'ix_armados_guias_salida_armado_id'
                          AND indexdef ILIKE '%%UNIQUE INDEX%%'
                    ) THEN
                        EXECUTE 'DROP INDEX IF EXISTS ix_armados_guias_salida_armado_id';
                    END IF;
                END
                $$;
                """
            )
        )
        _schema_exec(
            text(
                """
                CREATE INDEX IF NOT EXISTS ix_armados_guias_salida_armado_id
                ON armados_guias_salida (armado_id)
                """
            )
        )
        _schema_exec(text("ALTER TABLE armado_caja_movimientos ADD COLUMN IF NOT EXISTS accion VARCHAR(20)"))
        _schema_exec(text("ALTER TABLE armado_caja_movimientos ADD COLUMN IF NOT EXISTS cantidad_anterior NUMERIC(10, 2)"))
        _schema_exec(text("ALTER TABLE armado_caja_movimientos ADD COLUMN IF NOT EXISTS cantidad_nueva NUMERIC(10, 2)"))
        _schema_exec(text("ALTER TABLE actas_entrega ADD COLUMN IF NOT EXISTS armado_equipos_json TEXT"))
        _schema_exec(
            text(
                """
                DO $$
                DECLARE constraint_name text;
                BEGIN
                    SELECT tc.constraint_name
                    INTO constraint_name
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.constraint_column_usage ccu
                      ON tc.constraint_name = ccu.constraint_name
                     AND tc.table_schema = ccu.table_schema
                    WHERE tc.table_name = 'armados_guias_salida'
                      AND tc.constraint_type = 'UNIQUE'
                      AND ccu.column_name = 'armado_id'
                    LIMIT 1;
                    IF constraint_name IS NOT NULL THEN
                        EXECUTE format('ALTER TABLE armados_guias_salida DROP CONSTRAINT %I', constraint_name);
                    END IF;
                END $$;
                """
            )
        )
        _schema_exec(
            text(
                """
                UPDATE bodega_inventario_equipos
                SET estado_asignacion = 'en_bodega'
                WHERE estado_asignacion IS NULL OR TRIM(estado_asignacion) = ''
                """
            )
        )
        seed_default_roles(db)
        db.session.commit()
        if migration_lock_ok:
            try:
                _db_execute(text("SELECT pg_advisory_unlock(:key)"), {"key": migration_lock_key})
                db.session.commit()
            except Exception:
                db.session.rollback()

    return app

