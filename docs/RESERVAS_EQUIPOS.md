# Reservas de equipos por trabajo

En Revision de equipos > Disponibles se puede reservar un equipo para un
armado abierto o un soporte de tipo terreno pendiente/en seguimiento.

- Se guarda el ID del trabajo, no una asociacion por nombre del centro.
- Solo se admiten equipos operativos de una revision cerrada, sin revision
  posterior y aun no entregados a bodega.
- La reserva no cambia ubicacion, estado de asignacion, planillas ni stock.
- Los equipos reservados siguen visibles pero no son libres para asignacion
  directa a un tecnico ni para escanearlos en una planilla de armado.
- Entregar a bodega registra el movimiento fisico y conserva la reserva.
- Cancelar requiere motivo y conserva el historial; no revierte entregas.
- La entrega al tecnico vinculada al trabajo queda para la siguiente etapa.

## Despliegue

Actualizar y reiniciar el backend antes de publicar el frontend.
El inicio normal del backend (`db.create_all`) crea de forma aditiva la tabla
`reservas_equipos_trabajo`, sus claves foraneas e indices unicos parciales.
No requiere modificar columnas de tablas existentes ni migrar registros.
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
4. Comprobar que no se puede reservar de nuevo ni asignar directamente.
5. Entregar fisicamente a bodega; comprobar que conserva el destino.
6. Cancelar con motivo y comprobar que queda libre sin moverlo de bodega.

Las pruebas automatizadas usan un namespace aislado y SQLite en memoria;
no importan `app.create_app`, no envian correos ni acceden a la base real.
