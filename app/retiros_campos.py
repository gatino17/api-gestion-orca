from datetime import datetime


def fecha_salida_retiro(data, fecha_ingreso, actual=None):
    if 'fecha_salida' not in data:
        salida = actual
    elif data['fecha_salida'] in (None, ''):
        salida = None
    else:
        try:
            salida = datetime.strptime(str(data['fecha_salida']), '%Y-%m-%d').date()
        except (TypeError, ValueError):
            raise ValueError('fecha_salida invalida. Usa AAAA-MM-DD.') from None
    if salida and fecha_ingreso and salida < fecha_ingreso:
        raise ValueError('La fecha de salida no puede ser anterior a la fecha de ingreso.')
    return salida
