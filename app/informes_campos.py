import re
import unicodedata


def normalizar_nombre_recepciona(valor):
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ValueError('El nombre de quien recepciona debe ser texto.')
    nombre = unicodedata.normalize('NFC', valor).strip()
    if any(caracter != ' ' and unicodedata.category(caracter)[0] not in 'LM' for caracter in nombre):
        raise ValueError('El nombre de quien recepciona solo admite letras y espacios, sin numeros ni simbolos.')
    return nombre or None


def normalizar_trabajo_pendiente(valor):
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ValueError('El trabajo pendiente debe ser texto.')
    valor = valor.strip()
    if len(valor) > 5000:
        raise ValueError('El trabajo pendiente admite hasta 5000 caracteres.')
    return valor or None


def normalizar_boca_conexion(data, informe=None):
    campos = ('boca_conexion_numero', 'boca_conexion_nombre')
    valores = []
    for campo in campos:
        valor = data[campo] if campo in data else getattr(informe, campo, None)
        if valor is not None and (isinstance(valor, bool) or not isinstance(valor, (str, int))):
            raise ValueError('Boca de conexion: numero y nombre deben ser texto valido.')
        valores.append(str(valor).strip() if valor is not None else '')
    numero, nombre = valores
    if numero and not re.fullmatch(r'[0-9]{1,20}', numero):
        raise ValueError('El numero de boca de conexion debe contener hasta 20 digitos.')
    if len(nombre) > 150:
        raise ValueError('El nombre de boca de conexion admite hasta 150 caracteres.')
    if bool(numero) != bool(nombre):
        raise ValueError('Completa el numero de boca de conexion y el nombre del router o switch.')
    return dict(zip(campos, (numero or None, nombre or None)))
