# Centros activos en el indicador de reinicios

El denominador del indicador de Soporte / Detalle usa centros activos en el
periodo seleccionado. Cuenta el mes del cese porque el centro opero parte del
periodo, no solo a partir del estado actual de la ficha. Se mantienen los filtros
de cliente y centro.

## Datos

`GET /api/centros/?per_page=0&incluir_historial_operativo=1` agrega:

- `fecha_primer_soporte`: primera fecha de soporte del mismo ID de centro.
- `fecha_cese`: fecha de termino del centro en cese, o la fecha del ultimo
  registro de Cese si la ficha no tiene fecha de termino. Se envia como fecha
  ISO, sin modificar la ficha. Para centros activos devuelve null.

La consulta agrupa los soportes en una sola consulta adicional; no modifica
centros, documentos ni fechas. Sin el parametro, la respuesta conserva su forma
anterior. No requiere migraciones.

## Reglas

- Inicio conocido: activacion; si falta, instalacion; si falta, creacion.
- Si existe un soporte anterior, se conserva ese inicio historico. Una
  reinstalacion posterior no puede borrar meses con actividad documentada.
- Un centro nuevo con inicio posterior al mes no entra al denominador ni a los
  pendientes de ese periodo.
- Los centros hoy en cese participan hasta el mes de su cese, inclusive, y
  quedan fuera desde el mes siguiente. Un cese sin fecha verificable no se incluye.
- Un centro hoy activo no se cierra por una fecha de termino antigua conservada
  en su ficha. Se mantienen excluidos centrales y retirados.
- Los registros antiguos sin fecha de inicio conservan el tratamiento previo;
  no se excluyen solo por carecer de ese dato.

## Alcance

No existe un historial completo de transiciones de estado: usa el inicio conocido
y la fecha del ultimo cese; no reconstruye pausas o reactivaciones intermedias.
Los retirados siguen excluidos. No crea un indicador adicional de ceses.

Ejemplo: Costa Pucheguin, instalado el 16/06/2025 y cesado el 21/08/2026,
participa en junio, julio y agosto de 2026, pero no desde septiembre. La falta de
`centros.fecha_termino` no debe ocultar el cese ya registrado en `ceses`.

El porcentaje sigue siendo centros activos con reinicio registrado en el mes
dividido por centros activos elegibles. No se cambia el calculo semanal de
vencimientos ni los demas indicadores de soporte.

## Despliegue y pruebas

Actualizar backend y frontend. Reiniciar el backend y compilar el frontend.
No requiere APK nuevo ni cambios de base de datos.

Prueba aislada del contrato de datos, sin iniciar la aplicacion productiva:

```sh
python -m unittest discover -s tests -p test_centros_historial_operativo.py -v
```
