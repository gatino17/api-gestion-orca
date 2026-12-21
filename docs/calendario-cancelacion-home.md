# Cancelacion de actividades y Home

Al cambiar una actividad de Calendario a Cancelado, se registra el instante del
servidor en UTC en `actividades.fecha_cancelacion`. La API publica tambien el dia
correspondiente de America/Santiago como `fecha_cancelacion_chile`.

Home conserva la tarjeta en rojo durante ese dia y la oculta desde el siguiente.
Se usa el dia de cancelacion, no la fecha programada ni un plazo de 24 horas.
No se elimina la actividad ni se reactiva su asignacion: Calendario mantiene el
historial y mobile sigue excluyendo los pendientes cancelados.

Editar o repetir Cancelado no renueva la fecha. Reactivar la actividad limpia el
instante; una cancelacion posterior registra uno nuevo. Los registros antiguos
sin fecha permanecen sin fecha y no reaparecen artificialmente en Home.

Actualizar y reiniciar primero el backend: el arranque agrega la columna nullable
de forma idempotente. Despues actualizar el frontend. No requiere otro APK.
