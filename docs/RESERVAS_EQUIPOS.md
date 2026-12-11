# Reservas de equipos por trabajo

En Revision de equipos > Disponibles se puede reservar un equipo para un
armado abierto o un soporte de tipo terreno pendiente/en seguimiento.

- Se guarda el ID del trabajo, no una asociacion por nombre del centro.
- Solo se admiten equipos operativos de una revision cerrada, sin revision
  posterior y aun no entregados a bodega.
- La reserva no cambia ubicacion, estado de asignacion, planillas ni stock.
- Los equipos reservados siguen visibles, pero solo pueden entregarse a un
  tecnico del trabajo reservado despues de su entrega fisica a bodega.
- Entregar a bodega registra el movimiento fisico y conserva la reserva.
- Cancelar requiere motivo y conserva el historial; no revierte entregas.
- La entrega al tecnico exige confirmar el ID de reserva y conserva el destino.
- Al registrar el equipo en su trabajo la reserva queda aplicada, con fecha,
  equipo de destino e historial; no se borra ni se confunde con una cancelacion.

## IP configurada

Cada detalle de revision admite una IPv4 opcional. Se puede cambiar o quitar
antes de entregar a bodega, incluso con reserva activa (en ese caso la edicion
solo acepta IP). Los cambios conservan IP anterior/nueva y usuario en eventos.
No se copian IP antiguas de centros anteriores ni se modifican retroactivamente
equipos instalados al editar una revision.

El escaneo autorizado devuelve la IP. Al guardar el equipo, o registrar su
cambio desde un informe de mantencion, el backend recupera nuevamente la IP
vigente de la revision, sin confiar en la cache del celular. Si reemplaza una IP
existente pide confirmacion expresa de la IP nueva; una IP repetida dentro del
centro se rechaza. Equipos sin IP siguen funcionando como antes.

La mantencion no necesita armado previo: requiere vinculo explicito entre
informe, actividad y soporte reservado, ademas de entrega al tecnico autenticado.
Datos IP y Consulta Centro leen el mismo registro `equipos_ip` actualizado.

## Despliegue

Actualizar y reiniciar el backend antes de publicar el frontend.
El inicio normal del backend (`db.create_all`) crea de forma aditiva la tabla
`reservas_equipos_trabajo`, sus claves foraneas e indices unicos parciales.
`ensure_revision_ip_schema` agrega `ip_configurada` a los detalles de revision,
`equipo_aplicado_id` y `fecha_aplicacion` a reservas y permite el estado `aplicado`
en PostgreSQL. Es idempotente y no rellena ni cambia IP existentes.
No se debe ejecutar `create_app` para una simple comprobacion de codigo:
el arranque habitual del proyecto contiene otras migraciones automaticas.

La base de produccion es PostgreSQL. Los indices unicos impiden reservas
activas duplicadas por detalle, inventario, retiro o serie normalizada.
Las mutaciones usan el bloqueo transaccional de serie compartido con armado.
Los departamentos conservan el alcance autorizado sobre las revisiones.

## Prueba funcional

1. Finalizar una revision con resultado operativo y entrar a Disponibles.
2. Reservar el equipo eligiendo tipo e ID de trabajo; comprobar su destino.
3. Verificar que ubicacion y cantidades de inventario no cambiaron.
4. Comprobar que no se puede reservar de nuevo ni entregar antes de bodega.
5. Entregar fisicamente a bodega; comprobar que conserva el destino.
6. Entregar al tecnico de ese trabajo, confirmar reserva y escanear en su trabajo.
7. Guardar y comprobar IP en Datos IP / Consulta Centro y reserva aplicada.
8. Para cancelar, devolver primero a bodega si ya estaba entregado al tecnico.

Las pruebas automatizadas usan un namespace aislado y SQLite en memoria;
no importan `app.create_app`, no envian correos ni acceden a la base real.
