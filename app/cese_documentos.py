import io
from pathlib import Path
from uuid import uuid4

import jwt
from flask import current_app, request
from PIL import Image, UnidentifiedImageError

from .database import db
from .models import User
from .permissions import get_pages_for_role_name

MAX_DOCUMENTO_CESE = 10 * 1024 * 1024


class LectorPDFNoDisponible(RuntimeError):
    pass


def _obtener_lector_pdf():
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader
        except ImportError:
            current_app.logger.exception('No hay un lector PDF disponible para validar documentos de cese.')
            raise LectorPDFNoDisponible(
                'El servidor no tiene disponible el lector PDF. Debe instalarse pypdf en el entorno del backend y reiniciar el servicio.'
            ) from None
    return PdfReader


def autorizar_documento_cese(pagina):
    from .routes.auth_routes import SECRET_KEY
    cabecera = request.headers.get('Authorization', '')
    try:
        if not cabecera.startswith('Bearer '):
            return 'Debes iniciar sesion.', 401
        payload = jwt.decode(cabecera[7:], SECRET_KEY, algorithms=['HS256'])
        usuario = db.session.get(User, int(payload['user_id']))
        if not usuario:
            return 'Debes iniciar sesion.', 401
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        return 'Debes iniciar sesion.', 401
    if pagina not in get_pages_for_role_name(usuario.rol):
        return 'No tienes permiso para adjuntar documentos de cese.', 403
    return None


def preparar_documento_cese(archivo):
    extension = Path(archivo.filename or '').suffix.lower()
    if extension not in {'.pdf', '.jpg', '.jpeg', '.png'}:
        raise ValueError('Adjunta un PDF, JPG o PNG de hasta 10 MB.')
    contenido = archivo.stream.read(MAX_DOCUMENTO_CESE + 1)
    if not contenido or len(contenido) > MAX_DOCUMENTO_CESE:
        raise ValueError('El documento debe tener contenido y pesar hasta 10 MB.')
    lector_pdf = _obtener_lector_pdf() if extension == '.pdf' else None
    try:
        if extension == '.pdf':
            lector = lector_pdf(io.BytesIO(contenido))
            if not contenido.startswith(b'%PDF-') or lector.is_encrypted or not lector.pages:
                raise ValueError()
        else:
            with Image.open(io.BytesIO(contenido)) as imagen:
                formatos = {'.jpg': 'JPEG', '.jpeg': 'JPEG', '.png': 'PNG'}
                if imagen.format != formatos[extension] or imagen.width * imagen.height > 20_000_000:
                    raise ValueError()
                imagen.verify()
    except (ValueError, OSError, SyntaxError, UnidentifiedImageError, Image.DecompressionBombError):
        raise ValueError('El documento no es un PDF o una imagen valida.') from None
    except Exception as error:
        current_app.logger.warning('Error al leer un documento de cese (%s).', type(error).__name__, exc_info=True)
        raise ValueError('No se pudo leer el documento. Usa un PDF sin contrasena, JPG o PNG.') from None
    return contenido, extension


def _ruta(documento):
    carpeta = (Path.cwd() / 'uploads' / 'ceses_docs').resolve()
    ruta = (Path.cwd() / 'uploads' / documento).resolve()
    if ruta.parent != carpeta:
        raise ValueError('Ruta de documento de cese invalida.')
    return ruta


def limpiar_documento_cese(documento):
    if documento:
        try:
            _ruta(documento).unlink(missing_ok=True)
        except (OSError, ValueError):
            current_app.logger.warning('No se pudo limpiar un documento de cese.')


def escribir_documento_cese(cese, preparado):
    contenido, extension = preparado
    nuevo = 'ceses_docs/' + uuid4().hex + extension
    ruta = _ruta(nuevo)
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(contenido)
    except OSError:
        limpiar_documento_cese(nuevo)
        raise
    anterior = cese.documento_cese
    cese.documento_cese = nuevo
    return nuevo, anterior
