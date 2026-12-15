import io
import re
import warnings
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import jwt
from flask import current_app, jsonify, request, send_file
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.utils import secure_filename

from .database import db
from .models import Centro, CentroImagenGeorreferencial, User
from .permissions import get_pages_for_role_name

MAX_IMAGEN = 5 * 1024 * 1024


def imagenes_centro(centro_id):
    return [dict(id_imagen=i.id_imagen, centro_id=i.centro_id, posicion=i.posicion, nombre=i.nombre,
                 updated_at=i.updated_at.isoformat() + 'Z',
                 url=f'/api/instalaciones/centros/{centro_id}/imagenes-georreferenciales/{i.id_imagen}')
            for i in CentroImagenGeorreferencial.query.filter_by(centro_id=centro_id).order_by(CentroImagenGeorreferencial.posicion).all()]


def _autorizar(escritura=False):
    # Usa el mismo firmante que login; SECRET_KEY de Flask puede ser diferente.
    from .routes.auth_routes import SECRET_KEY
    cabecera = request.headers.get('Authorization', '')
    usuario = None
    try:
        if cabecera.startswith('Bearer '):
            payload = jwt.decode(cabecera[7:], SECRET_KEY, algorithms=['HS256'])
            usuario = db.session.get(User, int(payload['user_id']))
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        pass
    if not usuario:
        return None, (jsonify(error='Debes iniciar sesion.'), 401)
    paginas = set(get_pages_for_role_name(usuario.rol))
    permitidas = {'registrosdocumentos'} if escritura else {'registrosdocumentos', 'consulta_centro'}
    if not paginas.intersection(permitidas):
        return None, (jsonify(error='No tienes permiso para gestionar estas imagenes.'), 403)
    return usuario, None


def _ruta(nombre):
    if not re.fullmatch(r'[a-f0-9]{32}\.jpg', nombre):
        raise ValueError('Archivo invalido.')
    carpeta = Path(current_app.config.get('INSTALACION_IMAGENES_UPLOAD_FOLDER', Path.cwd() / 'uploads' / 'instalaciones_georreferenciales')).resolve()
    ruta = (carpeta / nombre).resolve()
    if ruta.parent != carpeta:
        raise ValueError('Archivo invalido.')
    return ruta


def _borrar(nombres):
    for nombre in nombres:
        try:
            _ruta(nombre).unlink(missing_ok=True)
        except (OSError, ValueError):
            current_app.logger.warning('No se pudo limpiar una imagen georreferencial.')


def _imagen(file):
    if Path(file.filename or '').suffix.lower() not in {'.jpg', '.jpeg', '.png', '.webp'}:
        raise ValueError('Adjunta imagenes JPG, PNG o WebP.')
    contenido = file.stream.read(MAX_IMAGEN + 1)
    if not contenido or len(contenido) > MAX_IMAGEN:
        raise ValueError('Cada imagen debe tener contenido y pesar hasta 5 MB.')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(contenido)) as origen:
                if origen.format not in {'JPEG', 'PNG', 'WEBP'} or origen.width * origen.height > 20_000_000:
                    raise ValueError('Usa una imagen JPG, PNG o WebP de hasta 20 megapixeles.')
                origen.verify()
            with Image.open(io.BytesIO(contenido)) as origen:
                imagen = ImageOps.exif_transpose(origen)
                imagen.thumbnail((2400, 2400))
                rgba = imagen.convert('RGBA')
                fondo = Image.new('RGB', rgba.size, 'white')
                fondo.paste(rgba, mask=rgba.getchannel('A'))
                salida = io.BytesIO()
                fondo.save(salida, format='JPEG', quality=90)
                return salida.getvalue()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValueError('El archivo no es una imagen valida.') from None


def gestionar_imagenes(centro_id):
    usuario, error = _autorizar(request.method == 'PUT')
    if error:
        return error
    if request.method == 'GET':
        if not db.session.get(Centro, centro_id):
            return jsonify(error='Centro no encontrado.'), 404
        return jsonify(imagenes_centro(centro_id))
    nuevos, anteriores = [], []
    try:
        if set(request.files) - {'imagen_1', 'imagen_2'} or set(request.form) - {'eliminar_1', 'eliminar_2'}:
            raise ValueError('Puedes adjuntar hasta dos imagenes georreferenciales por centro.')
        contenidos = {}
        for posicion in (1, 2):
            archivos = request.files.getlist(f'imagen_{posicion}')
            eliminar = request.form.get(f'eliminar_{posicion}') == '1'
            if len(archivos) > 1 or (archivos and eliminar):
                raise ValueError('Indica una sola accion por imagen.')
            if archivos:
                contenidos[posicion] = (_imagen(archivos[0]), secure_filename(archivos[0].filename)[:200] or 'Imagen.jpg')
        # Evita los outer joins de las relaciones eager al bloquear en PostgreSQL.
        centro = (Centro.query.with_entities(Centro.id_centro)
                  .filter_by(id_centro=centro_id).with_for_update(of=Centro).first())
        if not centro:
            return jsonify(error='Centro no encontrado.'), 404
        existentes = {i.posicion: i for i in CentroImagenGeorreferencial.query.filter_by(centro_id=centro_id).all()}
        for posicion in (1, 2):
            actual = existentes.get(posicion)
            if posicion in contenidos:
                contenido, nombre = contenidos[posicion]
                archivo = uuid4().hex + '.jpg'
                ruta = _ruta(archivo)
                ruta.parent.mkdir(parents=True, exist_ok=True)
                nuevos.append(archivo)
                ruta.write_bytes(contenido)
                if actual:
                    anteriores.append(actual.archivo)
                else:
                    actual = CentroImagenGeorreferencial(centro_id=centro_id, posicion=posicion)
                    db.session.add(actual)
                actual.archivo, actual.nombre = archivo, nombre
                actual.updated_at, actual.actualizado_por_id = datetime.utcnow(), usuario.id
            elif request.form.get(f'eliminar_{posicion}') == '1' and actual:
                anteriores.append(actual.archivo)
                db.session.delete(actual)
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        _borrar(nuevos)
        return jsonify(error=str(error)), 400
    except Exception:
        db.session.rollback()
        _borrar(nuevos)
        current_app.logger.exception('No se pudieron guardar las imagenes georreferenciales.')
        return jsonify(error='No se pudieron guardar las imagenes. Puedes reintentar.'), 500
    _borrar(anteriores)
    return jsonify(imagenes_centro(centro_id))


def ver_imagen(centro_id, imagen_id):
    _, error = _autorizar()
    if error:
        return error
    imagen = CentroImagenGeorreferencial.query.filter_by(id_imagen=imagen_id, centro_id=centro_id).first()
    if not imagen:
        return jsonify(error='Imagen no encontrada para este centro.'), 404
    try:
        ruta = _ruta(imagen.archivo)
        if not ruta.is_file():
            return jsonify(error='El archivo no se encuentra en este servidor. Vuelve a adjuntarlo desde la web.'), 404
        respuesta = send_file(str(ruta), mimetype='image/jpeg', as_attachment=False, download_name='Imagen-georreferencial.jpg')
        respuesta.headers['Cache-Control'] = 'private, no-store'
        respuesta.headers['X-Content-Type-Options'] = 'nosniff'
        return respuesta
    except (OSError, ValueError):
        return jsonify(error='No se pudo abrir la imagen.'), 404
