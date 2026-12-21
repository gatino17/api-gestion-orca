# Informe de retiro en mobile

- Base tierra y cantidad de radares se consultan como informacion del centro.
- GPS de solo lectura, debajo del correo: ultimo registro del mismo centro con
  coordenadas completas, entre permisos de instalacion y mantenciones. No depende
  del filtro de fechas ni del tecnico que este generando el retiro.
- La consulta GPS conserva una copia local por usuario y centro. Si falla la
  conexion, informa que muestra datos guardados; sin copia muestra el error,
  no afirma que no existan coordenadas.
- Retiro no muestra sellos, mediciones ni edicion de coordenadas, y estos campos
  ocultos no bloquean su guardado. Instalacion y mantencion conservan sus campos.
- Fecha de salida opcional, con borde naranjo cuando falta. Se conserva en la cola
  offline y se restaura al editar. No puede ser anterior a la fecha del retiro.

## Despliegue

Actualizar y reiniciar el backend antes de instalar el APK nuevo. El arranque
agrega la columna nullable `retiros_terreno.fecha_salida`, de forma idempotente,
sin completar ni modificar fechas de registros anteriores. Las versiones
anteriores de la app pueden continuar creando retiros sin este campo; al editar,
omitirlo conserva el valor existente y enviar null lo limpia.

Las pruebas usan mocks o SQLite en memoria, sin ejecutar el arranque de la app
contra la base compartida. No hay dependencias nuevas para este cambio.
