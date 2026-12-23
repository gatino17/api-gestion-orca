# Cambiar destino del armado

Desde Armado tecnico, administracion y operaciones pueden consultar y cambiar el
destino de la misma ficha. No se duplica ni queda una ficha vacia en el origen.
El centro de origen no se renombra, se elimina ni cambia de estado.

## Condiciones

- Destino activo del mismo cliente, sin armado, equipos, conexiones ni informes
  de instalacion. No se mezclan planillas ni se sobrescribe contenido del destino.
- Un unico armado en el origen: los equipos se vinculan al centro, no al armado.
- Sin guia vigente, recepcion en centro, instalacion confirmada o informes
  operativos en origen. Se conservan las guias canceladas.
- La instalacion vinculada de Calendario debe cancelarse antes del cambio. Su
  historial permanece en el centro original; se programa otra para el destino.
- Motivo obligatorio. Una solicitud con origen anterior se rechaza si alguien
  ya cambio el destino; un reintento no genera otro traslado.

## Que se mueve

Se actualizan el centro del armado, sus equipos (incluidos los registros por
cantidad) y conexiones. Materiales, bultos, movimientos, tecnicos, observacion
y archivos mantienen sus identificadores y vinculos al mismo armado. Las
reservas vigentes/aplicadas conservan su estado y actualizan el nombre del destino.
No cambia el stock disponible ni se realiza una devolucion fisica a bodega.
Los guardados de equipos con un centro/armado desactualizado se rechazan con
409 para evitar que una cola antigua de mobile recree datos en el origen.

Todo se confirma en una transaccion. La auditoria conserva origen, destino,
cliente, usuario, fecha UTC, motivo e identificadores del contenido. Sus nombres
e identificadores de centros no son FKs: eliminar un origen realmente vacio
no elimina esa trazabilidad. Se consulta en el mismo modal, incluso si el
armado ya no puede volver a trasladarse.

## Eliminacion segura de centros

Eliminar centro comprueba referencias declaradas por el ORM y las FK reales
de tablas anteriores, sin borrar documentos o equipos en cascada. Devuelve 409
si queda cualquier registro vinculado, incluidas actividades canceladas. No
debe eliminarse historial para desbloquear esta operacion.

## Despliegue y pruebas

Actualizar y reiniciar primero el backend: su `db.create_all()` habitual crea la
tabla nueva `armados_cambios_destino`; no se alteran datos ni tablas existentes.
Despues actualizar el frontend. No hay dependencias nuevas ni se requiere APK.
No se ejecuto ninguna reasignacion sobre datos reales durante el desarrollo.
Las pruebas usan una app aislada y SQLite en memoria, sin iniciar `create_app`.
