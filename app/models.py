from .database import db
from datetime import datetime, timezone
from sqlalchemy import Enum
from sqlalchemy import LargeBinary
from werkzeug.security import generate_password_hash, check_password_hash



class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    rol = db.Column(db.String(50), nullable=False)
    supervisor_areas = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Método para hashear la contraseña
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    # Método para verificar la contraseña
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Role(db.Model):
    __tablename__ = 'roles'

    id_role = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(60), unique=True, nullable=False, index=True)
    descripcion = db.Column(db.String(255), nullable=True)


class RolePage(db.Model):
    __tablename__ = 'role_pages'

    id_role_page = db.Column(db.Integer, primary_key=True)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id_role', ondelete='CASCADE'), nullable=False, index=True)
    page_key = db.Column(db.String(80), nullable=False, index=True)

    role = db.relationship('Role', backref=db.backref('pages', cascade='all, delete-orphan'))


class Cliente(db.Model):
    __tablename__ = 'clientes'
    
    id_cliente = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    telefono = db.Column(db.String(20))
    correo = db.Column(db.String(100))
    contacto = db.Column(db.String(100))
    ubicacion = db.Column(db.String(200))
    imagen = db.Column(db.LargeBinary, nullable=True)
    # Relación con las razones sociales
    razones_sociales = db.relationship('RazonSocial', backref='cliente', lazy=True)

class RazonSocial(db.Model):
    __tablename__ = 'razones_sociales'
    
    id_razon_social = db.Column(db.Integer, primary_key=True)
    cliente_id = db.Column(db.Integer, db.ForeignKey('clientes.id_cliente'), nullable=False)
    razon_social = db.Column(db.String(100), nullable=False)

    def __init__(self, cliente_id, razon_social):
        self.cliente_id = cliente_id
        self.razon_social = razon_social

# Obtener centros
class Centro(db.Model):
    __tablename__ = 'centros'

    id_centro = db.Column(db.BigInteger, primary_key=True)  # Identificador único de cada centro
    nombre = db.Column(db.String(100), nullable=False)  # Nombre del centro
    nombre_ponton = db.Column(db.String(100), nullable=True)  # Nombre del pontón del centro
    ubicacion = db.Column(db.String(255), nullable=True)  # Ubicación del centro
    correo_centro = db.Column(db.String(100), nullable=True)  # Correo electrónico del centro
    area = db.Column(db.String(50), nullable=True)  # Área del centro
    telefono = db.Column(db.String(20), nullable=True)  # Teléfono de contacto del centro
    cliente_id = db.Column(db.BigInteger, db.ForeignKey('clientes.id_cliente'), nullable=False)  # ID del cliente asociado
    razon_social_id = db.Column(db.BigInteger, db.ForeignKey('razones_sociales.id_razon_social'), nullable=False)  # ID de la razón social asociada
    created_at = db.Column(db.DateTime, default=db.func.now())  # Fecha y hora de creación automática al momento de insertar
    fecha_instalacion = db.Column(db.Date, nullable=True)
    fecha_activacion = db.Column(db.Date, nullable=True)  # Fecha en que se activa el centro
    fecha_termino = db.Column(db.Date, nullable=True)  # Fecha en que se termina el contrato
    cantidad_radares = db.Column(db.Integer, nullable=True)  # Cantidad de radares en el centro
    cantidad_camaras = db.Column(db.Integer, nullable=True)  # Cantidad de cámaras en el centro
    base_tierra = db.Column(db.Boolean, nullable=True)  # Indica si el centro tiene una base en tierra
    respaldo_adicional = db.Column(db.Boolean, nullable=True)  # Indica si el centro tiene respaldo adicional
    valor_contrato = db.Column(db.Numeric(10, 2), nullable=True)  # Valor del contrato, almacenado con dos decimales
    estado = db.Column(db.String(10), default='activo')  # Estado del centro ('activo', 'traslado', 'cese', 'retirado')
    es_central = db.Column(db.Boolean, nullable=False, default=False)  # Marca centros tipo central

    # Relación con otras tablas (opcional, para facilitar consultas)
    cliente = db.relationship('Cliente', backref='centros', lazy='joined')
    razon_social = db.relationship('RazonSocial', backref='centros', lazy='joined')

    def __repr__(self):
        return f"<Centro {self.nombre}>"


class DiagramaPlantilla(db.Model):
    __tablename__ = 'diagrama_plantillas'

    id_plantilla = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(120), nullable=False)
    descripcion = db.Column(db.Text, nullable=True)
    alcance = db.Column(db.String(20), nullable=False, default='general')
    cliente_id = db.Column(db.Integer, db.ForeignKey('clientes.id_cliente', ondelete='SET NULL'), nullable=True, index=True)
    centro_id = db.Column(db.BigInteger, db.ForeignKey('centros.id_centro', ondelete='SET NULL'), nullable=True, index=True)
    imagen_general = db.Column(db.String(255), nullable=True)
    vista_general_json = db.Column(db.Text, nullable=True, default='{}')
    diagrama_logico_json = db.Column(db.Text, nullable=True, default='{}')
    estado = db.Column(db.String(20), nullable=False, default='activo')
    creado_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    cliente = db.relationship('Cliente', foreign_keys=[cliente_id])
    centro = db.relationship('Centro', foreign_keys=[centro_id])
    creado_por = db.relationship('User', foreign_keys=[creado_por_id])
    

#tabla equipos y conecxion especiales
class EquiposIP(db.Model):
    __tablename__ = 'equipos_ip'

    id_equipo = db.Column(db.Integer, primary_key=True)
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro', ondelete="CASCADE"), nullable=False)
    nombre = db.Column(db.String(50), nullable=False)
    ip = db.Column(db.String(15), nullable=True)
    observacion = db.Column(db.Text, nullable=True)
    codigo = db.Column(db.String(20), nullable=True)
    numero_serie = db.Column(db.String(30), nullable=True)
    estado = db.Column(db.String(20), nullable=True)
    caja = db.Column(db.String(50), nullable=True)
    caja_tecnico_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    estado_registro = db.Column(db.String(20), nullable=True)
    observacion_registro = db.Column(db.Text, nullable=True)

    # Relación con Centro
    centro = db.relationship('Centro', backref=db.backref('equipos_ip', cascade="all, delete-orphan"))
    caja_tecnico = db.relationship('User', foreign_keys=[caja_tecnico_id], backref='equipos_caja_asignados')

    def __repr__(self):
        return f"<EquiposIP {self.nombre} en centro {self.centro_id}>"


class ConexionesEspeciales(db.Model):
    __tablename__ = 'conexiones_especiales'

    id = db.Column(db.Integer, primary_key=True)
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro', ondelete="CASCADE"), nullable=False)
    nombre = db.Column(db.String(50), nullable=False)
    numero_conexion = db.Column(db.String(20), nullable=False)

    # Relación con Centro
    centro = db.relationship('Centro', backref=db.backref('conexiones_especiales', cascade="all, delete-orphan"))

    def __repr__(self):
        return f"<ConexionesEspeciales {self.nombre} en centro {self.centro_id}>"


# Modelo de Encargados
class Encargado(db.Model):
    __tablename__ = 'encargados'
    
    id_encargado = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), unique=True, nullable=True, index=True)
    nombre_encargado = db.Column(db.String(100), nullable=False)
    telefono = db.Column(db.String(15), nullable=True)
    direccion = db.Column(db.String(255), nullable=True)
    especialidad = db.Column(db.String(100), nullable=True)
    licencia_conducir = db.Column(db.Boolean, nullable=True)
    user = db.relationship('User', backref=db.backref('perfil_tecnico', uselist=False))


class TecnicoBloqueo(db.Model):
    __tablename__ = 'tecnico_bloqueos'

    id_bloqueo = db.Column(db.Integer, primary_key=True, autoincrement=True)
    tecnico_id = db.Column(db.Integer, db.ForeignKey('encargados.id_encargado', ondelete='CASCADE'), nullable=False, index=True)
    tipo = db.Column(db.String(30), nullable=False)  # vacaciones | licencia | permiso
    fecha_inicio = db.Column(db.Date, nullable=False)
    fecha_fin = db.Column(db.Date, nullable=False)
    motivo = db.Column(db.Text, nullable=True)
    estado = db.Column(db.String(20), nullable=False, default='activo')  # activo | anulado
    created_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=db.func.now())
    updated_at = db.Column(db.DateTime, nullable=False, default=db.func.now(), onupdate=db.func.now())

    tecnico = db.relationship('Encargado', backref=db.backref('bloqueos', cascade='all, delete-orphan'))
    created_by = db.relationship('User', foreign_keys=[created_by_user_id], backref='bloqueos_tecnicos_creados')
    
 # Tabla de asociación para la relación muchos a muchos
actividades_encargados = db.Table('actividades_encargados',
    db.Column('actividad_id', db.Integer, db.ForeignKey('actividades.id_actividad'), primary_key=True),
    db.Column('encargado_id', db.Integer, db.ForeignKey('encargados.id_encargado'), primary_key=True)
)

class Actividad(db.Model):
    __tablename__ = 'actividades'

    id_actividad = db.Column(db.Integer, primary_key=True)
    nombre_actividad = db.Column(db.String(100), nullable=False)
    fecha_reclamo = db.Column(db.Date)
    fecha_inicio = db.Column(db.Date)
    fecha_termino = db.Column(db.Date)
    area = db.Column(db.String(100))
    prioridad = db.Column(db.String(50))
    tecnico_encargado = db.Column(db.Integer, db.ForeignKey('encargados.id_encargado'))
    tecnico_ayudante = db.Column(db.Integer, db.ForeignKey('encargados.id_encargado'))
    tiempo_en_dar_solucion = db.Column(db.Integer)
    estado = db.Column(db.String(50))
    fecha_cancelacion = db.Column(db.DateTime, nullable=True)
    
    # Referencias a centros
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro'))
    soporte_id = db.Column(db.Integer, db.ForeignKey('soporte.id_soporte', ondelete='SET NULL'), nullable=True, index=True)
    cliente = db.Column(db.String(100))
    estado_del_centro = db.Column(db.String(50))
    
    # Relaciones con Encargado
    encargado_principal = db.relationship('Encargado', foreign_keys=[tecnico_encargado], backref='actividades_asignadas_principal')
    encargado_ayudante = db.relationship('Encargado', foreign_keys=[tecnico_ayudante], backref='actividades_asignadas_ayudante')
    
    # Relación muchos a muchos con encargados mediante actividades_encargados
    encargados = db.relationship('Encargado', secondary=actividades_encargados, backref='actividades')

    # Relación con Centro
    centro = db.relationship('Centro', backref='actividades')
    soporte = db.relationship('Soporte', backref='actividades')

    def __repr__(self):
        return f"<Actividad {self.nombre_actividad} en centro {self.centro_id}>"



#tabla retiros
class Retiro(db.Model):
    __tablename__ = 'retiros'

    id_retiro = db.Column(db.Integer, primary_key=True)
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro'), nullable=False)
    fecha_de_retiro = db.Column(db.Date, nullable=False)
    observacion = db.Column(db.Text, nullable=True)
    precio = db.Column(db.Numeric(10, 2), nullable=True)
    documento = db.Column(db.String(255), nullable=True)  # Ruta del archivo en el sistema de archivos

    centro = db.relationship('Centro', backref=db.backref('retiros', lazy=True))

    def __repr__(self):
        return f"<Retiro {self.id_retiro} del Centro {self.centro_id}>"

#tabla ceses
class Cese(db.Model):
    __tablename__ = 'ceses'

    id_cese = db.Column(db.Integer, primary_key=True)
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro'), nullable=False)
    fecha_cese = db.Column(db.Date, nullable=False)
    documento_cese = db.Column(db.String(255), nullable=True)

    # Relación con la tabla centros
    centro = db.relationship('Centro', backref=db.backref('ceses', cascade="all, delete-orphan"))

    def __repr__(self):
        return f"<Cese(id_cese={self.id_cese}, centro_id={self.centro_id}, fecha_cese={self.fecha_cese}, documento_cese={self.documento_cese})>"
    

#tabla inventarios

class Inventario(db.Model):
    __tablename__ = 'inventarios'

    id_inventario = db.Column(db.Integer, primary_key=True)
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro'), nullable=False)
    documento = db.Column(db.String(255), nullable=True)

    # Relación con la tabla centros
    centro = db.relationship('Centro', backref=db.backref('inventarios', cascade="all, delete-orphan"))

    def __repr__(self):
        return f"<Inventario(id_inventario={self.id_inventario}, centro_id={self.centro_id}, documento={self.documento})>"


class BodegaInventarioEquipo(db.Model):
    __tablename__ = 'bodega_inventario_equipos'

    id_bodega_equipo = db.Column(db.Integer, primary_key=True)
    numero_serie = db.Column(db.String(120), nullable=False, index=True)
    codigo = db.Column(db.String(120), nullable=False, index=True)
    equipo_nombre = db.Column(db.String(160), nullable=False)
    descripcion_producto = db.Column(db.Text, nullable=True)
    fecha_ingreso = db.Column(db.Date, nullable=True)
    orden_compra = db.Column(db.String(120), nullable=True)
    valor = db.Column(db.Numeric(12, 2), nullable=True)
    modelo = db.Column(db.String(120), nullable=True)
    estado_equipo = db.Column(db.String(60), nullable=False, default='Operativo')
    ubicacion = db.Column(db.String(120), nullable=False, default='Bodega central')
    imagen_base64 = db.Column(db.Text, nullable=True)
    imagen_nombre = db.Column(db.String(255), nullable=True)
    estado_asignacion = db.Column(db.String(30), nullable=False, default='en_bodega')  # en_bodega | asignado_tecnico
    tecnico_asignado_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    tecnico_asignado_nombre = db.Column(db.String(120), nullable=True)
    asignado_por_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    asignado_por_nombre = db.Column(db.String(120), nullable=True)
    fecha_asignacion = db.Column(db.DateTime, nullable=True)
    fecha_devolucion = db.Column(db.DateTime, nullable=True)
    observacion_asignacion = db.Column(db.Text, nullable=True)
    observacion_devolucion = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=db.func.now())
    updated_at = db.Column(db.DateTime, nullable=False, default=db.func.now(), onupdate=db.func.now())

    tecnico_asignado = db.relationship('User', foreign_keys=[tecnico_asignado_id], backref='bodega_equipos_asignados')
    asignado_por = db.relationship('User', foreign_keys=[asignado_por_id], backref='bodega_asignaciones_realizadas')

    def __repr__(self):
        return f"<BodegaInventarioEquipo(id={self.id_bodega_equipo}, codigo={self.codigo}, serie={self.numero_serie})>"


class BodegaInventarioToma(db.Model):
    __tablename__ = 'bodega_inventario_tomas'

    id_toma = db.Column(db.Integer, primary_key=True, autoincrement=True)
    nombre = db.Column(db.String(160), nullable=False)
    ubicacion = db.Column(db.String(120), nullable=False, default='Bodega central')
    estado = db.Column(db.String(30), nullable=False, default='abierto', index=True)  # abierto | cerrado
    responsable_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    responsable_nombre = db.Column(db.String(120), nullable=True)
    fecha_inicio = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    fecha_cierre = db.Column(db.DateTime, nullable=True)
    observacion = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    responsable = db.relationship('User', backref='bodega_inventario_tomas')

    def __repr__(self):
        return f"<BodegaInventarioToma(id={self.id_toma}, estado='{self.estado}', nombre='{self.nombre}')>"


class BodegaInventarioEscaneo(db.Model):
    __tablename__ = 'bodega_inventario_escaneos'

    id_escaneo = db.Column(db.Integer, primary_key=True, autoincrement=True)
    toma_id = db.Column(
        db.Integer,
        db.ForeignKey('bodega_inventario_tomas.id_toma', ondelete='CASCADE'),
        nullable=False,
        index=True
    )
    bodega_equipo_id = db.Column(
        db.Integer,
        db.ForeignKey('bodega_inventario_equipos.id_bodega_equipo', ondelete='SET NULL'),
        nullable=True,
        index=True
    )
    codigo = db.Column(db.String(120), nullable=True, index=True)
    numero_serie = db.Column(db.String(120), nullable=True, index=True)
    equipo_nombre = db.Column(db.String(160), nullable=True)
    categoria_seleccionada = db.Column(db.String(120), nullable=True, index=True)
    tipo_seleccionado = db.Column(db.String(160), nullable=True, index=True)
    ubicacion_sistema = db.Column(db.String(120), nullable=True)
    estado_sistema = db.Column(db.String(60), nullable=True)
    revision_area = db.Column(db.String(30), nullable=True)
    resultado = db.Column(db.String(30), nullable=False, default='encontrado', index=True)  # encontrado | manual | no_esperado | duplicado | no_corresponde
    escaneado_por_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    escaneado_por_nombre = db.Column(db.String(120), nullable=True)
    observacion = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)

    toma = db.relationship('BodegaInventarioToma', backref=db.backref('escaneos', cascade='all, delete-orphan'))
    bodega_equipo = db.relationship('BodegaInventarioEquipo', backref='inventario_escaneos')
    escaneado_por = db.relationship('User', backref='bodega_inventario_escaneos')

    def __repr__(self):
        return f"<BodegaInventarioEscaneo(id={self.id_escaneo}, toma={self.toma_id}, resultado='{self.resultado}')>"


#tabla traslado
class Traslado(db.Model):
    __tablename__ = 'traslados'

    id_traslado = db.Column(db.Integer, primary_key=True)
    centro_origen_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro'), nullable=False)
    centro_destino_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro'), nullable=False)
    fecha_traslado = db.Column(db.Date, nullable=False)
    fecha_monitoreo = db.Column(db.Date, nullable=True)
    documento_asociado = db.Column(db.String(255), nullable=True)
    tipo_traslado = db.Column(db.String(100), nullable=True)
    observacion = db.Column(db.Text, nullable=True)

    # Relación con la tabla centros
    centro_origen = db.relationship(
        'Centro',
        foreign_keys=[centro_origen_id],
        backref=db.backref('traslados_origen', cascade="all, delete-orphan")
    )
    centro_destino = db.relationship(
        'Centro',
        foreign_keys=[centro_destino_id],
        backref=db.backref('traslados_destino', cascade="all, delete-orphan")
    )

    def __repr__(self):
        return (f"<Traslado(id_traslado={self.id_traslado}, centro_origen_id={self.centro_origen_id}, "
                f"centro_destino_id={self.centro_destino_id}, fecha_traslado={self.fecha_traslado}, "
                f"fecha_monitoreo={self.fecha_monitoreo}, documento_asociado={self.documento_asociado}, "
                f"tipo_traslado={self.tipo_traslado}, observacion={self.observacion})>")


# Tabla levantamientos
class Levantamiento(db.Model):
    __tablename__ = 'levantamientos'

    id_levantamiento = db.Column(db.Integer, primary_key=True)
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro'), nullable=False)
    fecha_levantamiento = db.Column(db.Date, nullable=False)
    documento_asociado = db.Column(db.String(255), nullable=True)

    # Relación con la tabla centros
    centro = db.relationship('Centro', backref=db.backref('levantamientos', cascade="all, delete-orphan"))

    def __repr__(self):
        return f"<Levantamiento(id_levantamiento={self.id_levantamiento}, centro_id={self.centro_id}, fecha_levantamiento={self.fecha_levantamiento}, documento_asociado={self.documento_asociado})>"


# Tabla mantenciones
class Mantencion(db.Model):
    __tablename__ = 'mantenciones'

    id_mantencion = db.Column(db.Integer, primary_key=True)
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro'), nullable=False)
    fecha_mantencion = db.Column(db.Date, nullable=False)
    responsable = db.Column(db.String(255), nullable=False)
    documento_mantencion = db.Column(db.String(255), nullable=True)
    observacion = db.Column(db.Text, nullable=True)

    # Relación con la tabla centros
    centro = db.relationship('Centro', backref=db.backref('mantenciones', cascade="all, delete-orphan"))

    def __repr__(self):
        return (
            f"<Mantencion(id_mantencion={self.id_mantencion}, centro_id={self.centro_id}, "
            f"fecha_mantencion={self.fecha_mantencion}, responsable='{self.responsable}', "
            f"documento_mantencion='{self.documento_mantencion}', observacion='{self.observacion}')>"
        )

# Referencias visuales de la instalacion, independientes de las actas manuales.
class CentroImagenGeorreferencial(db.Model):
    __tablename__ = 'centros_imagenes_georreferenciales'
    __table_args__ = (
        db.UniqueConstraint('centro_id', 'posicion', name='uq_centro_imagen_georreferencial_posicion'),
        db.CheckConstraint('posicion IN (1, 2)', name='ck_centro_dos_imagenes_georreferenciales'),
    )
    id_imagen = db.Column(db.Integer, primary_key=True)
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro', ondelete='CASCADE'), nullable=False, index=True)
    posicion = db.Column(db.Integer, nullable=False)
    archivo = db.Column(db.String(40), nullable=False)
    nombre = db.Column(db.String(200), nullable=False)
    actualizado_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'))
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    centro = db.relationship('Centro', backref=db.backref('imagenes_georreferenciales', cascade='all, delete-orphan'))


# Tabla instalaciones nuevas
class InstalacionNueva(db.Model):
    __tablename__ = 'instalaciones_nuevas'

    id_instalacion = db.Column(db.Integer, primary_key=True)
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro'), nullable=False)
    fecha_instalacion = db.Column(db.Date, nullable=False)
    inicio_monitoreo = db.Column(db.Date, nullable=False)
    documento_acta = db.Column(db.String(255), nullable=True)
    observacion = db.Column(db.Text, nullable=True)

    # Relación con la tabla centros
    centro = db.relationship('Centro', backref=db.backref('instalaciones_nuevas', cascade="all, delete-orphan"))

    def __repr__(self):
        return (
            f"<InstalacionNueva(id_instalacion={self.id_instalacion}, centro_id={self.centro_id}, "
            f"fecha_instalacion={self.fecha_instalacion}, inicio_monitoreo={self.inicio_monitoreo}, "
            f"documento_acta='{self.documento_acta}', observacion='{self.observacion}')>"
        )


# Tabla Servicios Adicionales
class ServiciosAdicionales(db.Model):
    __tablename__ = 'servicios_adicionales'

    id_servicio = db.Column(db.Integer, primary_key=True)
    id_razon_social = db.Column(db.Integer, db.ForeignKey('razones_sociales.id_razon_social'), nullable=False)
    fecha_instalacion = db.Column(db.Date, nullable=False)
    inicio_monitoreo = db.Column(db.Date, nullable=False)
    documento_asociado = db.Column(db.String(255), nullable=True)
    observaciones = db.Column(db.Text, nullable=True)

    # Relación con la tabla razones_sociales
    razon_social = db.relationship('RazonSocial', backref=db.backref('servicios_adicionales', cascade="all, delete-orphan"))

    def __repr__(self):
        return (
            f"<ServiciosAdicionales(id_servicio={self.id_servicio}, id_razon_social={self.id_razon_social}, "
            f"fecha_instalacion={self.fecha_instalacion}, inicio_monitoreo={self.inicio_monitoreo}, "
            f"documento_asociado='{self.documento_asociado}', observaciones='{self.observaciones}')>"
        )


# Tabla Soporte
class Soporte(db.Model):
    __tablename__ = 'soporte'

    id_soporte = db.Column(db.Integer, primary_key=True, autoincrement=True)
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro'), nullable=False)
    problema = db.Column(db.Text, nullable=False)
    tipo = db.Column(db.String(10), nullable=False)  # 'terreno' o 'remoto'
    fecha_soporte = db.Column(db.Date, nullable=False)
    solucion = db.Column(db.Text, nullable=True)
    sugerencia = db.Column(db.Text, nullable=True)
    categoria_falla = db.Column(db.String(50), nullable=True)
    subcategoria_falla = db.Column(db.String(80), nullable=True)
    permiso_trabajo = db.Column(db.Boolean, default=False)
    responsabilidad_falla = db.Column(db.String(20), nullable=False, default='por_determinar', server_default='por_determinar')
    cambio_equipo = db.Column(db.Boolean, default=False)
    equipo_cambiado = db.Column(db.String(100), nullable=True)
    origen = db.Column(db.String(20), nullable=False, default='cliente')  # 'cliente' | 'orca'
    prioridad = db.Column(db.String(20), nullable=False, default='media')  # 'alta' | 'media' | 'baja'
    estado = db.Column(db.String(20), default='pendiente')  # <---
    fecha_cierre = db.Column(db.Date, nullable=True)  
    correo_enviado = db.Column(db.Boolean, nullable=True, default=False)
    fecha_envio_correo = db.Column(db.DateTime(timezone=True), nullable=True)
    correo_enviado_por = db.Column(db.String(120), nullable=True)
    case_code = db.Column(db.String(120), nullable=True)
    ismael_id_origen = db.Column(db.String(80), nullable=True)
    external_case_key = db.Column(db.String(160), nullable=True)
    creado_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    creado_por_nombre = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=True, default=lambda: datetime.now(timezone.utc))

    # Relación con la tabla centros
    centro = db.relationship('Centro', backref=db.backref('soportes', cascade="all, delete-orphan"))

    def __repr__(self):
        return (
            f"<Soporte(id_soporte={self.id_soporte}, centro_id={self.centro_id}, problema='{self.problema}', "
            f"tipo='{self.tipo}', fecha_soporte={self.fecha_soporte}, solucion='{self.solucion}', "
            f"categoria_falla='{self.categoria_falla}', subcategoria_falla='{self.subcategoria_falla}', permiso_trabajo={self.permiso_trabajo}, cambio_equipo={self.cambio_equipo}, "
            f"equipo_cambiado='{self.equipo_cambiado}', origen='{self.origen}', prioridad='{self.prioridad}', estado='{self.estado}', fecha_cierre={self.fecha_cierre})>"
        )


class SoporteDocumentoMantencion(db.Model):
    __tablename__ = 'soporte_documentos_mantencion'
    __table_args__ = (
        db.CheckConstraint('(mantencion_id IS NOT NULL AND mantencion_terreno_id IS NULL) OR '
                           '(mantencion_id IS NULL AND mantencion_terreno_id IS NOT NULL)',
                           name='ck_soporte_documento_un_origen'),
    )

    id = db.Column(db.Integer, primary_key=True)
    soporte_id = db.Column(db.Integer, db.ForeignKey('soporte.id_soporte', ondelete='CASCADE'), nullable=False, index=True)
    mantencion_id = db.Column(db.Integer, db.ForeignKey('mantenciones.id_mantencion', ondelete='CASCADE'), unique=True)
    mantencion_terreno_id = db.Column(db.Integer, db.ForeignKey('mantenciones_terreno.id_mantencion_terreno', ondelete='CASCADE'), unique=True)
    creado_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    soporte = db.relationship('Soporte', backref=db.backref('documentos_mantencion', cascade='all, delete-orphan'))
    manual = db.relationship('Mantencion', backref=db.backref('vinculos_soporte', cascade='all, delete-orphan'))
    sistema = db.relationship('MantencionTerreno', backref=db.backref('vinculos_soporte', cascade='all, delete-orphan'))


class TicketISO(db.Model):
    __tablename__ = 'tickets_iso'

    id_ticket = db.Column(db.Integer, primary_key=True)
    numero_ticket = db.Column(db.String(120), nullable=False, unique=True)
    fecha_recepcion = db.Column(db.DateTime(timezone=True), nullable=False)
    cliente_id = db.Column(db.Integer, db.ForeignKey('clientes.id_cliente', ondelete='SET NULL'), nullable=True)
    centro_id = db.Column(db.BigInteger, db.ForeignKey('centros.id_centro', ondelete='SET NULL'), nullable=True)
    cliente_nombre = db.Column(db.String(100), nullable=False)
    centro_nombre = db.Column(db.String(100), nullable=False)
    area = db.Column(db.String(50), nullable=True)
    equipo_afectado = db.Column(db.String(160), nullable=True)
    asunto_procedimiento = db.Column(db.String(250), nullable=True)
    origen = db.Column(db.String(50), nullable=True)
    categoria_procedimiento = db.Column(db.String(60), nullable=True)
    observaciones = db.Column(db.Text, nullable=True)
    resultado_plan_accion = db.Column(db.Text, nullable=True)
    fecha_control = db.Column(db.Date, nullable=True)
    problema = db.Column(db.Text, nullable=False)
    accion_inmediata = db.Column(db.Text, nullable=True)
    amerita_seguimiento = db.Column(db.Boolean, nullable=True)
    seguimiento_preguntas = db.Column(db.JSON, nullable=True)
    causa_raiz = db.Column(db.Text, nullable=True)
    responsable_causa_raiz = db.Column(db.String(100), nullable=True)
    fecha_causa_raiz = db.Column(db.Date, nullable=True)
    fecha_registro_descripcion = db.Column(db.Date, nullable=True)
    responsable_accion_inmediata = db.Column(db.String(100), nullable=True)
    fecha_accion_inmediata = db.Column(db.Date, nullable=True)
    responsable_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    responsable_nombre = db.Column(db.String(100), nullable=True)
    prioridad = db.Column(db.String(20), nullable=False, default='media')
    estado = db.Column(db.String(30), nullable=False, default='pendiente')
    solucion = db.Column(db.Text, nullable=True)
    fecha_cierre = db.Column(db.DateTime(timezone=True), nullable=True)
    creado_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    creado_por_nombre = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


    planes_accion = db.relationship('TicketISOPlanAccion', back_populates='ticket', cascade='all, delete-orphan',
        order_by='TicketISOPlanAccion.id_plan.desc()', lazy='selectin')


class TicketISOPlanAccion(db.Model):
    __tablename__ = 'ticket_iso_planes_accion'
    __table_args__ = (db.Index('uq_ticket_iso_plan_legado', 'ticket_id', unique=True,
        postgresql_where=db.text('es_legado = TRUE'), sqlite_where=db.text('es_legado = TRUE')),)

    id_plan = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey('tickets_iso.id_ticket', ondelete='CASCADE'), nullable=False, index=True)
    resultado_plan_accion = db.Column(db.Text, nullable=True)
    fecha_control = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    creado_por_nombre = db.Column(db.String(120), nullable=True)
    es_legado = db.Column(db.Boolean, nullable=False, default=False)
    ticket = db.relationship('TicketISO', back_populates='planes_accion')


class TicketISOContador(db.Model):
    __tablename__ = 'tickets_iso_contador'

    id = db.Column(db.Integer, primary_key=True)
    valor = db.Column(db.BigInteger, nullable=False, default=0)


class Ismael(db.Model):
    __tablename__ = 'ismael'

    id = db.Column(db.String(64), primary_key=True)
    case_code = db.Column(db.Text, nullable=True)
    centro = db.Column(db.Text, nullable=True)
    hora_llegada = db.Column(db.DateTime(timezone=True), nullable=True)
    hora_envio_correo = db.Column(db.DateTime(timezone=True), nullable=True)
    correo = db.Column(db.Text, nullable=True)
    analisis = db.Column(db.Text, nullable=True)
    sugerencias = db.Column(db.Text, nullable=True)
    respuesta_final = db.Column(db.Text, nullable=True)
    respuesta_enviada = db.Column(db.Boolean, nullable=False, default=False)
    correo_remitente = db.Column(db.Text, nullable=True)
    correos_destinatarios = db.Column(db.Text, nullable=True)
    correos_copia = db.Column(db.Text, nullable=True)
    asunto = db.Column(db.Text, nullable=True)
    falla_especifica = db.Column(db.Text, nullable=True)
    estado = db.Column(db.Text, nullable=True)
    accion_pendiente = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class SoporteAvisoTerreno(db.Model):
    __tablename__ = 'soporte_avisos_terreno'
    id_aviso = db.Column(db.Integer, primary_key=True)
    soporte_id = db.Column(db.Integer, db.ForeignKey('soporte.id_soporte', ondelete='CASCADE'), nullable=False, index=True)
    clave = db.Column(db.String(64), nullable=False, unique=True)
    contenido = db.Column(db.Text, nullable=False)
    destinatarios = db.Column(db.Text, nullable=False)
    mensaje_id = db.Column(db.String(200), nullable=False)
    estado = db.Column(db.String(20), nullable=False, default='pendiente')
    error = db.Column(db.Text, nullable=True)
    enviado_por = db.Column(db.String(120), nullable=False)
    fecha_intento = db.Column(db.DateTime(timezone=True), nullable=True)
    fecha_envio = db.Column(db.DateTime(timezone=True), nullable=True)
    soporte = db.relationship('Soporte', backref=db.backref('avisos_terreno', cascade='all, delete-orphan'))


class AsignacionAvisoCorreo(db.Model):
    __tablename__ = 'asignacion_avisos_correo'
    __table_args__ = (
        db.CheckConstraint('(actividad_id IS NOT NULL AND armado_id IS NULL) OR '
                           '(actividad_id IS NULL AND armado_id IS NOT NULL)',
                           name='ck_aviso_asignacion_un_origen'),
    )
    id_aviso = db.Column(db.Integer, primary_key=True)
    actividad_id = db.Column(db.Integer, db.ForeignKey('actividades.id_actividad', ondelete='CASCADE'), index=True)
    armado_id = db.Column(db.Integer, db.ForeignKey('armados.id_armado', ondelete='CASCADE'), index=True)
    clave = db.Column(db.String(64), unique=True, nullable=False)
    contenido = db.Column(db.Text, nullable=False)
    destinatarios = db.Column(db.Text, nullable=False)
    mensaje_id = db.Column(db.String(200), nullable=False)
    estado = db.Column(db.String(20), nullable=False, default='pendiente')
    error = db.Column(db.Text)
    enviado_por = db.Column(db.String(120), nullable=False)
    fecha_intento = db.Column(db.DateTime(timezone=True))
    fecha_envio = db.Column(db.DateTime(timezone=True))
    actividad = db.relationship('Actividad', backref=db.backref('avisos_asignacion', cascade='all, delete-orphan'))
    armado = db.relationship('Armado', backref=db.backref('avisos_asignacion', cascade='all, delete-orphan'))


class SoporteCaseTomado(db.Model):
    __tablename__ = 'soporte_case_tomados'

    id_case_tomado = db.Column(db.Integer, primary_key=True, autoincrement=True)
    case_code = db.Column(db.String(120), nullable=True, unique=True, index=True)
    ismael_id = db.Column(db.String(80), nullable=True)
    origen = db.Column(db.String(40), nullable=False, default='ismael')
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=datetime.utcnow)


class RendicionGasto(db.Model):
    __tablename__ = 'rendiciones_gastos'

    id_rendicion = db.Column(db.Integer, primary_key=True, autoincrement=True)
    tecnico_user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)
    tecnico_nombre = db.Column(db.String(120), nullable=True)
    cliente_id = db.Column(db.Integer, db.ForeignKey('clientes.id_cliente', ondelete='SET NULL'), nullable=True, index=True)
    centro_id = db.Column(db.BigInteger, db.ForeignKey('centros.id_centro', ondelete='SET NULL'), nullable=True, index=True)
    actividad_tipo = db.Column(db.String(30), nullable=True, index=True)  # instalacion | mantencion | retiro | soporte | otro
    actividad_id = db.Column(db.Integer, nullable=True, index=True)
    categoria = db.Column(db.String(60), nullable=True)
    descripcion = db.Column(db.Text, nullable=False)
    monto = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    medio_pago = db.Column(db.String(30), nullable=True)  # efectivo | transferencia | tarjeta | otro
    fecha_gasto = db.Column(db.Date, nullable=False, index=True)
    estado = db.Column(db.String(20), nullable=False, default='borrador', index=True)  # borrador | enviado
    edicion_solicitada = db.Column(db.Boolean, nullable=False, default=False)
    edicion_motivo = db.Column(db.Text, nullable=True)
    edicion_respuesta = db.Column(db.Text, nullable=True)
    edicion_solicitada_at = db.Column(db.DateTime, nullable=True)
    edicion_resuelta_at = db.Column(db.DateTime, nullable=True)
    editable_hasta = db.Column(db.DateTime, nullable=True)
    adjuntos_json = db.Column(db.Text, nullable=True)  # json array data-url/base64
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    tecnico = db.relationship('User', backref='rendiciones_gastos')
    cliente = db.relationship('Cliente', backref='rendiciones_gastos')
    centro = db.relationship('Centro', backref='rendiciones_gastos')


class RendicionAbono(db.Model):
    __tablename__ = 'rendiciones_abonos'

    id_abono = db.Column(db.Integer, primary_key=True, autoincrement=True)
    tecnico_user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)
    tecnico_nombre = db.Column(db.String(120), nullable=True, index=True)
    fecha_abono = db.Column(db.Date, nullable=False, index=True)
    monto = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    transferido_por = db.Column(db.String(120), nullable=False)
    referencia = db.Column(db.String(120), nullable=True)
    observacion = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    tecnico = db.relationship('User', backref='rendiciones_abonos')


class MantencionPreventivaRevision(db.Model):
    __tablename__ = 'mantencion_preventiva_revisiones'

    id_revision = db.Column(db.Integer, primary_key=True, autoincrement=True)
    centro_id = db.Column(db.BigInteger, db.ForeignKey('centros.id_centro'), nullable=False, index=True)
    anio = db.Column(db.Integer, nullable=False, index=True)
    mes = db.Column(db.Integer, nullable=False, index=True)
    datos_base_json = db.Column(db.Text, nullable=False, default='{}')
    estados_json = db.Column(db.Text, nullable=False, default='{}')
    observacion = db.Column(db.Text, nullable=True)
    fecha_revision = db.Column(db.Date, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    centro = db.relationship(
        'Centro',
        backref=db.backref('mantenciones_preventivas', cascade="all, delete-orphan")
    )

    __table_args__ = (
        db.UniqueConstraint('centro_id', 'anio', 'mes', name='uq_preventiva_centro_periodo'),
    )


class ActaEntrega(db.Model):
    __tablename__ = 'actas_entrega'

    id_acta_entrega = db.Column(db.Integer, primary_key=True, autoincrement=True)
    centro_id = db.Column(db.BigInteger, db.ForeignKey('centros.id_centro', ondelete="CASCADE"), nullable=False, index=True)
    armado_id = db.Column(db.Integer, db.ForeignKey('armados.id_armado', ondelete="SET NULL"), nullable=True, index=True)
    actividad_id = db.Column(db.Integer, nullable=True, index=True)
    fecha_registro = db.Column(db.Date, nullable=False, index=True)
    codigo_ponton = db.Column(db.String(180), nullable=True)
    region = db.Column(db.String(120), nullable=True)
    localidad = db.Column(db.String(120), nullable=True)
    tecnico_1 = db.Column(db.String(120), nullable=True)
    firma_tecnico_1 = db.Column(db.Text, nullable=True)
    tecnico_2 = db.Column(db.String(120), nullable=True)
    firma_tecnico_2 = db.Column(db.Text, nullable=True)
    firmas_tecnicos_adicionales = db.Column(db.Text, nullable=True)
    recepciona_nombre = db.Column(db.String(120), nullable=True)
    firma_recepciona = db.Column(db.Text, nullable=True)
    equipos_considerados = db.Column(db.Text, nullable=True)
    armado_equipos_json = db.Column(db.Text, nullable=True)
    centro_origen_traslado = db.Column(db.String(180), nullable=True)
    tipo_instalacion = db.Column(db.String(30), nullable=False, default='instalacion')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    centro = db.relationship('Centro', backref=db.backref('actas_entrega', cascade="all, delete-orphan"))
    armado = db.relationship('Armado', backref='actas_entrega')

    def __repr__(self):
        return f"<ActaEntrega(id_acta_entrega={self.id_acta_entrega}, centro_id={self.centro_id}, fecha_registro={self.fecha_registro})>"


class PermisoTrabajo(db.Model):
    __tablename__ = 'permisos_trabajo'

    id_permiso_trabajo = db.Column(db.Integer, primary_key=True, autoincrement=True)
    centro_id = db.Column(db.BigInteger, db.ForeignKey('centros.id_centro', ondelete="CASCADE"), nullable=False, index=True)
    acta_entrega_id = db.Column(db.Integer, db.ForeignKey('actas_entrega.id_acta_entrega', ondelete="SET NULL"), nullable=True, index=True)
    fecha_ingreso = db.Column(db.Date, nullable=False, index=True)
    fecha_salida = db.Column(db.Date, nullable=True, index=True)
    correo_centro = db.Column(db.String(180), nullable=True)
    telefono_centro = db.Column(db.String(40), nullable=True)
    region = db.Column(db.String(120), nullable=True)
    localidad = db.Column(db.String(120), nullable=True)
    tecnico_1 = db.Column(db.String(120), nullable=True)
    firma_tecnico_1 = db.Column(db.Text, nullable=True)
    tecnico_2 = db.Column(db.String(120), nullable=True)
    firma_tecnico_2 = db.Column(db.Text, nullable=True)
    firmas_tecnicos_adicionales = db.Column(db.Text, nullable=True)
    recepciona_nombre = db.Column(db.String(120), nullable=True)
    recepciona_rut = db.Column(db.String(20), nullable=True)
    firma_recepciona = db.Column(db.Text, nullable=True)
    puntos_gps = db.Column(db.Text, nullable=True)
    sellos = db.Column(db.Text, nullable=True)
    medicion_fase_neutro = db.Column(db.String(50), nullable=True)
    medicion_neutro_tierra = db.Column(db.String(50), nullable=True)
    hertz = db.Column(db.String(30), nullable=True)
    boca_conexion_numero = db.Column(db.String(20), nullable=True)
    boca_conexion_nombre = db.Column(db.String(150), nullable=True)
    descripcion_trabajo = db.Column(db.Text, nullable=True)
    trabajo_pendiente = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    centro = db.relationship('Centro', backref=db.backref('permisos_trabajo', cascade="all, delete-orphan"))
    acta_entrega = db.relationship('ActaEntrega', backref=db.backref('permisos_trabajo', cascade="all, delete-orphan"))

    def __repr__(self):
        return (
            f"<PermisoTrabajo(id_permiso_trabajo={self.id_permiso_trabajo}, centro_id={self.centro_id}, "
            f"fecha_ingreso={self.fecha_ingreso}, fecha_salida={self.fecha_salida})>"
        )


class MantencionTerreno(db.Model):
    __tablename__ = 'mantenciones_terreno'

    id_mantencion_terreno = db.Column(db.Integer, primary_key=True, autoincrement=True)
    actividad_id = db.Column(db.Integer, nullable=True, index=True)
    centro_id = db.Column(db.BigInteger, db.ForeignKey('centros.id_centro', ondelete="CASCADE"), nullable=False, index=True)
    fecha_ingreso = db.Column(db.Date, nullable=False, index=True)
    fecha_salida = db.Column(db.Date, nullable=True, index=True)
    correo_centro = db.Column(db.String(180), nullable=True)
    telefono_centro = db.Column(db.String(40), nullable=True)
    region = db.Column(db.String(120), nullable=True)
    localidad = db.Column(db.String(120), nullable=True)
    responsabilidad = db.Column(db.String(20), nullable=True)
    tecnico_1 = db.Column(db.String(120), nullable=True)
    firma_tecnico_1 = db.Column(db.Text, nullable=True)
    tecnico_2 = db.Column(db.String(120), nullable=True)
    firma_tecnico_2 = db.Column(db.Text, nullable=True)
    firmas_tecnicos_adicionales = db.Column(db.Text, nullable=True)
    recepciona_nombre = db.Column(db.String(120), nullable=True)
    recepciona_rut = db.Column(db.String(20), nullable=True)
    firma_recepciona = db.Column(db.Text, nullable=True)
    puntos_gps = db.Column(db.Text, nullable=True)
    sellos = db.Column(db.Text, nullable=True)
    medicion_fase_neutro = db.Column(db.String(50), nullable=True)
    medicion_neutro_tierra = db.Column(db.String(50), nullable=True)
    hertz = db.Column(db.String(30), nullable=True)
    boca_conexion_numero = db.Column(db.String(20), nullable=True)
    boca_conexion_nombre = db.Column(db.String(150), nullable=True)
    trabajo_pendiente = db.Column(db.Text, nullable=True)
    descripcion_trabajo = db.Column(db.Text, nullable=True)
    evidencia_foto = db.Column(db.Text, nullable=True)
    checklist_equipos = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    centro = db.relationship('Centro', backref=db.backref('mantenciones_terreno', cascade="all, delete-orphan"))

    def __repr__(self):
        return (
            f"<MantencionTerreno(id_mantencion_terreno={self.id_mantencion_terreno}, centro_id={self.centro_id}, "
            f"fecha_ingreso={self.fecha_ingreso}, fecha_salida={self.fecha_salida})>"
        )


class CambioEquipoMantencion(db.Model):
    __tablename__ = 'cambios_equipo_mantencion'

    id_cambio_equipo_mantencion = db.Column(db.Integer, primary_key=True, autoincrement=True)
    mantencion_id = db.Column(
        db.Integer,
        db.ForeignKey('mantenciones_terreno.id_mantencion_terreno', ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    centro_id = db.Column(
        db.BigInteger,
        db.ForeignKey('centros.id_centro', ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    armado_id = db.Column(db.Integer, db.ForeignKey('armados.id_armado', ondelete="SET NULL"), nullable=True, index=True)
    equipo_id = db.Column(db.Integer, db.ForeignKey('equipos_ip.id_equipo', ondelete="SET NULL"), nullable=True, index=True)
    equipo = db.Column(db.String(120), nullable=False)
    serie_anterior = db.Column(db.String(60), nullable=True)
    codigo_anterior = db.Column(db.String(60), nullable=True)
    serie_nueva = db.Column(db.String(60), nullable=True)
    codigo_nuevo = db.Column(db.String(60), nullable=True)
    tecnico = db.Column(db.String(120), nullable=True)
    observacion = db.Column(db.Text, nullable=True)
    estado_logistico = db.Column(db.String(30), nullable=False, default='en_transito_bodega', index=True)
    recepcion_bodega_por = db.Column(db.String(120), nullable=True)
    fecha_recepcion_bodega = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    mantencion = db.relationship(
        'MantencionTerreno',
        backref=db.backref('cambios_equipo', cascade="all, delete-orphan")
    )
    centro = db.relationship('Centro', backref='cambios_equipo_mantencion')
    armado = db.relationship('Armado', backref='cambios_equipo_mantencion')
    equipo_ref = db.relationship('EquiposIP', backref='cambios_equipo_mantencion')

    def __repr__(self):
        return (
            f"<CambioEquipoMantencion(id={self.id_cambio_equipo_mantencion}, mantencion_id={self.mantencion_id}, "
            f"centro_id={self.centro_id}, equipo='{self.equipo}')>"
        )


class RetiroTerreno(db.Model):
    __tablename__ = 'retiros_terreno'

    id_retiro_terreno = db.Column(db.Integer, primary_key=True, autoincrement=True)
    centro_id = db.Column(db.BigInteger, db.ForeignKey('centros.id_centro', ondelete="CASCADE"), nullable=False, index=True)
    fecha_retiro = db.Column(db.Date, nullable=False, index=True)
    fecha_salida = db.Column(db.Date, nullable=True)
    tipo_retiro = db.Column(db.String(20), nullable=False, default='parcial')  # parcial | completo
    estado_logistico = db.Column(db.String(30), nullable=False, default='retirado_centro')  # retirado_centro | en_transito | en_bodega
    estado_edicion = db.Column(db.String(30), nullable=False, default='finalizado')  # finalizado | edicion_solicitada | edicion_autorizada | edicion_rechazada
    observacion = db.Column(db.Text, nullable=True)
    observacion_bodega = db.Column(db.Text, nullable=True)
    recepcion_bodega_por = db.Column(db.String(120), nullable=True)
    recepcion_bodega_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    fecha_recepcion_bodega = db.Column(db.DateTime, nullable=True)
    tecnico_1 = db.Column(db.String(120), nullable=True)
    firma_tecnico_1 = db.Column(db.Text, nullable=True)
    tecnico_2 = db.Column(db.String(120), nullable=True)
    firma_tecnico_2 = db.Column(db.Text, nullable=True)
    recepciona_nombre = db.Column(db.String(120), nullable=True)
    recepciona_rut = db.Column(db.String(20), nullable=True)
    firma_recepciona = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    centro = db.relationship('Centro', backref=db.backref('retiros_terreno', cascade="all, delete-orphan"))
    recepcion_bodega_user = db.relationship('User', backref='retiros_terreno_recepcionados')

    def __repr__(self):
        return (
            f"<RetiroTerreno(id_retiro_terreno={self.id_retiro_terreno}, centro_id={self.centro_id}, "
            f"fecha_retiro={self.fecha_retiro}, tipo_retiro={self.tipo_retiro})>"
        )


class RetiroTerrenoEquipo(db.Model):
    __tablename__ = 'retiros_terreno_equipos'

    id_retiro_equipo = db.Column(db.Integer, primary_key=True, autoincrement=True)
    retiro_terreno_id = db.Column(
        db.Integer,
        db.ForeignKey('retiros_terreno.id_retiro_terreno', ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    equipo_id = db.Column(db.Integer, db.ForeignKey('equipos_ip.id_equipo', ondelete="SET NULL"), nullable=True, index=True)
    equipo_nombre = db.Column(db.String(120), nullable=False)
    numero_serie = db.Column(db.String(60), nullable=True)
    codigo = db.Column(db.String(60), nullable=True)
    retirado = db.Column(db.Boolean, nullable=False, default=False)
    modalidad_retorno = db.Column(db.String(30), nullable=False, default='despacho_orca')
    recibido_bodega = db.Column(db.Boolean, nullable=False, default=False)
    estado_logistico = db.Column(db.String(30), nullable=False, default='en_transito_bodega', index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    retiro = db.relationship('RetiroTerreno', backref=db.backref('equipos', cascade="all, delete-orphan"))
    equipo_ref = db.relationship('EquiposIP', backref='retiros_terreno')

    def __repr__(self):
        return (
            f"<RetiroTerrenoEquipo(id_retiro_equipo={self.id_retiro_equipo}, "
            f"retiro_terreno_id={self.retiro_terreno_id}, equipo='{self.equipo_nombre}', retirado={self.retirado})>"
        )


class LevantamientoTerreno(db.Model):
    __tablename__ = 'levantamientos_terreno'

    id_levantamiento_terreno = db.Column(db.Integer, primary_key=True, autoincrement=True)
    centro_id = db.Column(db.BigInteger, db.ForeignKey('centros.id_centro', ondelete="CASCADE"), nullable=False, index=True)
    actividad_id = db.Column(db.Integer, nullable=True, index=True)
    fecha_levantamiento = db.Column(db.Date, nullable=False, index=True)
    region = db.Column(db.String(120), nullable=True)
    localidad = db.Column(db.String(120), nullable=True)
    codigo_ponton = db.Column(db.String(180), nullable=True)
    resumen = db.Column(db.Text, nullable=True)
    observaciones = db.Column(db.Text, nullable=True)
    medicion_voltaje = db.Column(db.String(50), nullable=True)
    medicion_corriente = db.Column(db.String(50), nullable=True)
    medicion_potencia = db.Column(db.String(50), nullable=True)
    fotos = db.Column(db.Text, nullable=True)
    estado = db.Column(db.String(30), nullable=False, default='finalizado')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    centro = db.relationship('Centro', backref=db.backref('levantamientos_terreno', cascade="all, delete-orphan"))

    def __repr__(self):
        return (
            f"<LevantamientoTerreno(id_levantamiento_terreno={self.id_levantamiento_terreno}, "
            f"centro_id={self.centro_id}, fecha_levantamiento={self.fecha_levantamiento})>"
        )


class RevisionEquipoOrden(db.Model):
    __tablename__ = 'revision_equipos_ordenes'

    id_revision_orden = db.Column(db.Integer, primary_key=True, autoincrement=True)
    retiro_terreno_id = db.Column(
        db.Integer,
        db.ForeignKey('retiros_terreno.id_retiro_terreno', ondelete="SET NULL"),
        nullable=True,
        index=True
    )
    centro_id = db.Column(db.BigInteger, db.ForeignKey('centros.id_centro', ondelete="SET NULL"), nullable=True, index=True)
    area = db.Column(db.String(30), nullable=False, default='camaras')  # camaras | pc | energia
    estado = db.Column(db.String(30), nullable=False, default='pendiente')  # pendiente | en_revision | diagnosticado | cerrado
    asignado_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    asignado_nombre = db.Column(db.String(120), nullable=True)
    creado_por_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    fecha_asignacion = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    fecha_inicio_revision = db.Column(db.DateTime, nullable=True)
    fecha_cierre = db.Column(db.DateTime, nullable=True)
    observacion = db.Column(db.Text, nullable=True)
    checklist_json = db.Column(db.Text, nullable=True)

    retiro = db.relationship('RetiroTerreno', backref='ordenes_revision')
    centro = db.relationship('Centro', backref='ordenes_revision_equipos')
    asignado_user = db.relationship('User', foreign_keys=[asignado_user_id], backref='ordenes_revision_asignadas')
    creado_por_user = db.relationship('User', foreign_keys=[creado_por_user_id], backref='ordenes_revision_creadas')

    def __repr__(self):
        return (
            f"<RevisionEquipoOrden(id={self.id_revision_orden}, area='{self.area}', estado='{self.estado}', "
            f"centro_id={self.centro_id})>"
        )


class RevisionEquipoDetalle(db.Model):
    __tablename__ = 'revision_equipos_detalles'

    id_revision_detalle = db.Column(db.Integer, primary_key=True, autoincrement=True)
    revision_orden_id = db.Column(
        db.Integer,
        db.ForeignKey('revision_equipos_ordenes.id_revision_orden', ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    retiro_equipo_id = db.Column(
        db.Integer,
        db.ForeignKey('retiros_terreno_equipos.id_retiro_equipo', ondelete="SET NULL"),
        nullable=True,
        index=True
    )
    bodega_equipo_id = db.Column(
        db.Integer,
        db.ForeignKey('bodega_inventario_equipos.id_bodega_equipo', ondelete="SET NULL"),
        nullable=True,
        index=True
    )
    equipo_nombre = db.Column(db.String(120), nullable=False)
    numero_serie = db.Column(db.String(60), nullable=True)
    codigo = db.Column(db.String(60), nullable=True)
    ip_configurada = db.Column(db.String(15), nullable=True)
    checklist_ok = db.Column(db.Boolean, nullable=False, default=False)
    diagnostico = db.Column(db.Text, nullable=True)
    resultado = db.Column(db.String(30), nullable=True)  # operativo | reparable | no_reparable | requiere_repuesto
    disponible_bodega = db.Column(db.Boolean, nullable=False, default=False)
    fecha_disponible_bodega = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    orden = db.relationship('RevisionEquipoOrden', backref=db.backref('detalles', cascade="all, delete-orphan"))
    retiro_equipo = db.relationship('RetiroTerrenoEquipo', backref='revision_detalles')
    bodega_equipo = db.relationship('BodegaInventarioEquipo', backref='revision_detalles')

    def __repr__(self):
        return (
            f"<RevisionEquipoDetalle(id={self.id_revision_detalle}, orden={self.revision_orden_id}, "
            f"equipo='{self.equipo_nombre}', resultado='{self.resultado}')>"
        )


class ReservaEquipoTrabajo(db.Model):
    __tablename__ = 'reservas_equipos_trabajo'

    id_reserva = db.Column(db.Integer, primary_key=True)
    revision_detalle_id = db.Column(db.Integer, db.ForeignKey('revision_equipos_detalles.id_revision_detalle', ondelete='SET NULL'), index=True)
    bodega_equipo_id = db.Column(db.Integer, db.ForeignKey('bodega_inventario_equipos.id_bodega_equipo', ondelete='SET NULL'), index=True)
    retiro_equipo_id = db.Column(db.Integer, db.ForeignKey('retiros_terreno_equipos.id_retiro_equipo', ondelete='SET NULL'), index=True)
    serie_normalizada = db.Column(db.String(120), nullable=True)
    equipo_nombre = db.Column(db.String(160), nullable=False)
    tipo = db.Column(db.String(20), nullable=False)
    armado_id = db.Column(db.Integer, db.ForeignKey('armados.id_armado', ondelete='SET NULL'))
    soporte_id = db.Column(db.Integer, db.ForeignKey('soporte.id_soporte', ondelete='SET NULL'))
    destino_numero = db.Column(db.Integer, nullable=False)
    centro_nombre = db.Column(db.String(160), nullable=False)
    cliente_nombre = db.Column(db.String(160), nullable=True)
    estado = db.Column(db.String(20), nullable=False, default='reservado')
    creado_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'))
    creado_por_nombre = db.Column(db.String(120), nullable=False)
    fecha_reserva = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    motivo_cancelacion = db.Column(db.Text, nullable=True)
    cancelado_por_nombre = db.Column(db.String(120), nullable=True)
    fecha_cancelacion = db.Column(db.DateTime, nullable=True)

    equipo_aplicado_id = db.Column(db.Integer, db.ForeignKey('equipos_ip.id_equipo', ondelete='SET NULL'))
    fecha_aplicacion = db.Column(db.DateTime, nullable=True)

    __table_args__ = (
        db.CheckConstraint("tipo IN ('armado', 'mantencion')", name='ck_reserva_tipo'),
        db.CheckConstraint("estado IN ('reservado', 'cancelado', 'aplicado')", name='ck_reserva_estado'),
        # Partial unique indexes arbitrate concurrent reservations, including duplicate stock rows.
        *(db.Index(f'uq_reserva_activa_{campo}', campo, unique=True,
                   postgresql_where=db.text("estado = 'reservado'"),
                   sqlite_where=db.text("estado = 'reservado'"))
          for campo in ('revision_detalle_id', 'bodega_equipo_id', 'retiro_equipo_id', 'serie_normalizada')),
    )


class RevisionEquipoEvento(db.Model):
    __tablename__ = 'revision_equipos_eventos'

    id_evento = db.Column(db.Integer, primary_key=True, autoincrement=True)
    revision_orden_id = db.Column(
        db.Integer,
        db.ForeignKey('revision_equipos_ordenes.id_revision_orden', ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    revision_detalle_id = db.Column(
        db.Integer,
        db.ForeignKey('revision_equipos_detalles.id_revision_detalle', ondelete="SET NULL"),
        nullable=True,
        index=True
    )
    evento = db.Column(db.String(60), nullable=False)  # diagnostico | devuelto_bodega | reasignado
    resultado = db.Column(db.String(30), nullable=True)
    observacion = db.Column(db.Text, nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    user_nombre = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)

    orden = db.relationship('RevisionEquipoOrden', backref=db.backref('eventos', cascade="all, delete-orphan"))
    detalle = db.relationship('RevisionEquipoDetalle', backref='eventos')
    user = db.relationship('User', backref='revision_eventos')

    def __repr__(self):
        return f"<RevisionEquipoEvento(id={self.id_evento}, evento='{self.evento}', orden={self.revision_orden_id})>"


# Tabla Armados técnicos
class Armado(db.Model):
    __tablename__ = 'armados'

    id_armado = db.Column(db.Integer, primary_key=True, autoincrement=True)
    centro_id = db.Column(db.Integer, db.ForeignKey('centros.id_centro'), nullable=False)
    tecnico_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    estado = db.Column(db.String(20), default='pendiente')  # pendiente | en_proceso | prefinalizado | finalizado
    fecha_asignacion = db.Column(db.Date, default=datetime.utcnow)
    fecha_inicio = db.Column(db.Date, nullable=True)
    fecha_cierre = db.Column(db.Date, nullable=True)
    check_tecnico_fecha = db.Column(db.Date, nullable=True)
    observacion = db.Column(db.Text, nullable=True)
    total_cajas_manual = db.Column(db.Integer, nullable=True)
    cajas_estado_json = db.Column(db.Text, nullable=True)
    creado_por = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    centro = db.relationship('Centro', backref=db.backref('armados', cascade="all, delete-orphan"))
    tecnico = db.relationship('User', foreign_keys=[tecnico_id], backref='armados_asignados')
    creador = db.relationship('User', foreign_keys=[creado_por], backref='armados_creados')

    def __repr__(self):
        return (
            f"<Armado(id_armado={self.id_armado}, centro_id={self.centro_id}, tecnico_id={self.tecnico_id}, "
            f"estado='{self.estado}', fecha_asignacion={self.fecha_asignacion}, "
            f"fecha_inicio={self.fecha_inicio}, fecha_cierre={self.fecha_cierre})>"
        )


class ArmadoDevolucion(db.Model):
    __tablename__ = 'armados_devoluciones'

    id_devolucion = db.Column(db.Integer, primary_key=True)
    armado_id = db.Column(db.Integer, nullable=False, unique=True)
    centro_id = db.Column(db.BigInteger, nullable=False)
    centro_nombre = db.Column(db.String(100), nullable=False)
    cliente_nombre = db.Column(db.String(100), nullable=False)
    motivo = db.Column(db.Text, nullable=False)
    recibido_por_id = db.Column(db.Integer, nullable=False)
    recibido_por_nombre = db.Column(db.String(120), nullable=False)
    fecha = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    detalle_json = db.Column(db.Text, nullable=False)


class BodegaMaterialDevuelto(db.Model):
    __tablename__ = 'bodega_materiales_devueltos'

    id_material_bodega = db.Column(db.Integer, primary_key=True)
    devolucion_id = db.Column(db.Integer, db.ForeignKey('armados_devoluciones.id_devolucion'), nullable=False, index=True)
    nombre = db.Column(db.String(200), nullable=False)
    cantidad = db.Column(db.Numeric(10, 2), nullable=False)
    estado = db.Column(db.String(30), nullable=False, default='Por revisar')
    ubicacion = db.Column(db.String(120), nullable=False, default='Bodega central')


class ArmadoCambioDestino(db.Model):
    __tablename__ = 'armados_cambios_destino'

    id_cambio = db.Column(db.Integer, primary_key=True)
    # Snapshots deliberately have no FK: deleting an empty origin must not erase the audit.
    armado_id = db.Column(db.Integer, nullable=False, index=True)
    centro_origen_id = db.Column(db.BigInteger, nullable=False)
    centro_destino_id = db.Column(db.BigInteger, nullable=False)
    origen_nombre = db.Column(db.String(100), nullable=False)
    destino_nombre = db.Column(db.String(100), nullable=False)
    cliente_nombre = db.Column(db.String(100), nullable=False)
    motivo = db.Column(db.Text, nullable=False)
    usuario_id = db.Column(db.Integer, nullable=False)
    usuario_nombre = db.Column(db.String(120), nullable=False)
    fecha = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    detalle_json = db.Column(db.Text, nullable=False)


class ArmadoObservacionImagen(db.Model):
    __tablename__ = 'armados_observacion_imagenes'
    __table_args__ = (
        db.UniqueConstraint('armado_id', 'posicion', name='uq_armado_observacion_posicion'),
        db.CheckConstraint('posicion IN (1, 2)', name='ck_armado_observacion_dos_imagenes'),
    )
    id_imagen = db.Column(db.Integer, primary_key=True)
    armado_id = db.Column(db.Integer, db.ForeignKey('armados.id_armado', ondelete='CASCADE'), nullable=False, index=True)
    posicion = db.Column(db.Integer, nullable=False)
    archivo = db.Column(db.String(80), nullable=False)
    nombre = db.Column(db.String(200), nullable=False)
    armado = db.relationship('Armado', backref=db.backref('imagenes_observacion', cascade='all, delete-orphan'))


class ArmadoActividadInstalacion(db.Model):
    __tablename__ = 'armados_actividades_instalacion'

    actividad_id = db.Column(db.Integer, db.ForeignKey('actividades.id_actividad', ondelete='CASCADE'), primary_key=True)
    armado_id = db.Column(db.Integer, db.ForeignKey('armados.id_armado', ondelete='CASCADE'), nullable=False, index=True)
    actividad = db.relationship('Actividad', backref=db.backref('vinculo_instalacion', uselist=False, cascade='all, delete-orphan'))
    armado = db.relationship('Armado', backref=db.backref('actividades_instalacion', cascade='all, delete-orphan'))


class ArmadoInstalacionConfirmada(db.Model):
    __tablename__ = 'armados_instalaciones_confirmadas'

    armado_id = db.Column(db.Integer, db.ForeignKey('armados.id_armado', ondelete='CASCADE'), primary_key=True)
    fecha_instalacion = db.Column(db.Date, nullable=False)
    acta_entrega_id = db.Column(db.Integer, db.ForeignKey('actas_entrega.id_acta_entrega', ondelete='SET NULL'), nullable=True)
    confirmado_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    confirmado_por_nombre = db.Column(db.String(120), nullable=True)
    observacion = db.Column(db.Text, nullable=True)
    confirmado_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    armado = db.relationship('Armado', backref=db.backref('instalacion_confirmada', uselist=False, cascade='all, delete-orphan'))


class ArmadoGuiaSalida(db.Model):
    __tablename__ = 'armados_guias_salida'

    id_guia_salida = db.Column(db.Integer, primary_key=True, autoincrement=True)
    armado_id = db.Column(
        db.Integer,
        db.ForeignKey('armados.id_armado', ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    numero_guia = db.Column(db.String(80), nullable=False)
    fecha_salida = db.Column(db.Date, nullable=False)
    fecha_recepcion_centro = db.Column(db.DateTime, nullable=True)
    observacion = db.Column(db.Text, nullable=True)
    tipo_despacho = db.Column(db.String(20), nullable=False, default='total')
    modalidad_salida = db.Column(db.String(30), nullable=False, default='guia')
    cajas_json = db.Column(db.Text, nullable=True)
    estado = db.Column(db.String(40), nullable=False, default='en_transito_centro')
    motivo_cancelacion = db.Column(db.Text, nullable=True)
    fecha_cancelacion = db.Column(db.DateTime, nullable=True)
    cancelado_por_id = db.Column(db.Integer, nullable=True)
    cancelado_por_nombre = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    armado = db.relationship('Armado', backref=db.backref('guias_salida', cascade="all, delete-orphan"))

    def __repr__(self):
        return (
            f"<ArmadoGuiaSalida(id_guia_salida={self.id_guia_salida}, armado_id={self.armado_id}, "
            f"numero_guia='{self.numero_guia}', estado='{self.estado}')>"
        )


class ArmadoParticipacion(db.Model):
    __tablename__ = 'armados_tecnicos'

    id_participacion = db.Column(db.Integer, primary_key=True, autoincrement=True)
    armado_id = db.Column(db.Integer, db.ForeignKey('armados.id_armado', ondelete="CASCADE"), nullable=False)
    tecnico_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    fecha_inicio = db.Column(db.Date, default=datetime.utcnow)
    fecha_fin = db.Column(db.Date, nullable=True)
    nota = db.Column(db.Text, nullable=True)

    armado = db.relationship('Armado', backref=db.backref('participaciones', cascade="all, delete-orphan"))
    tecnico = db.relationship('User', backref='participaciones_armados')

    def __repr__(self):
        return (
            f"<ArmadoParticipacion(id_participacion={self.id_participacion}, armado_id={self.armado_id}, "
            f"tecnico_id={self.tecnico_id}, fecha_inicio={self.fecha_inicio}, fecha_fin={self.fecha_fin})>"
        )


class ArmadoMaterial(db.Model):
    __tablename__ = 'armados_materiales'

    id_material = db.Column(db.Integer, primary_key=True, autoincrement=True)
    armado_id = db.Column(db.Integer, db.ForeignKey('armados.id_armado', ondelete="CASCADE"), nullable=False)
    nombre = db.Column(db.String(200), nullable=False)
    cantidad = db.Column(db.Numeric(10, 2), default=0)
    caja = db.Column(db.String(50), default='Caja 1')
    caja_tecnico_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    estado_registro = db.Column(db.String(20), nullable=True)
    observacion_registro = db.Column(db.Text, nullable=True)

    armado = db.relationship('Armado', backref=db.backref('materiales', cascade="all, delete-orphan"))
    caja_tecnico = db.relationship('User', foreign_keys=[caja_tecnico_id], backref='materiales_caja_asignados')


class ArmadoCajaMovimiento(db.Model):
    __tablename__ = 'armado_caja_movimientos'

    id_movimiento = db.Column(db.Integer, primary_key=True, autoincrement=True)
    armado_id = db.Column(db.Integer, db.ForeignKey('armados.id_armado', ondelete="CASCADE"), nullable=False)
    tipo = db.Column(db.String(20), nullable=False)  # 'material' | 'equipo'
    item_id = db.Column(db.Integer, nullable=False)
    nombre_item = db.Column(db.String(200), nullable=False)
    numero_serie = db.Column(db.String(60), nullable=True)
    caja = db.Column(db.String(50), nullable=False)
    cantidad = db.Column(db.Numeric(10, 2), default=0)
    accion = db.Column(db.String(20), nullable=True)
    cantidad_anterior = db.Column(db.Numeric(10, 2), nullable=True)
    cantidad_nueva = db.Column(db.Numeric(10, 2), nullable=True)
    tecnico_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    fecha = db.Column(db.DateTime, default=datetime.utcnow)

    armado = db.relationship('Armado', backref=db.backref('caja_movimientos', cascade="all, delete-orphan"))
    tecnico = db.relationship('User', backref='caja_movimientos')

    def __repr__(self):
        return f"<ArmadoMaterial(id_material={self.id_material}, armado_id={self.armado_id}, nombre='{self.nombre}', cantidad={self.cantidad})>"


