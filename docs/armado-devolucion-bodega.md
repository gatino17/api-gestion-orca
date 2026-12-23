# Devolucion completa de armado a bodega

Primera etapa: recepcion fisica completa de un armado finalizado cuyo despacho
fue cancelado antes de llegar al centro. No es un retiro de equipos instalados.

## Flujo

En Bodega retiros, Despachos a centro, En espera: Devolver a bodega.
La consulta muestra bultos originales, equipos con serie y materiales por
cantidad. Cada equipo requiere condicion Operativo o Requiere revision; la
opcion inicial es revision. Los materiales tienen su propia condicion.
Motivo y confirmacion de recepcion fisica completa son obligatorios.

La confirmacion actualiza o crea stock central por serie normalizada. Si falta
el codigo de un equipo que no existia en inventario, se usa su propia serie
como codigo, sin inventar una serie nueva. Los elementos sin serie presentes
en un bulto se reciben por cantidad en el stock separado de materiales.
Los registros pendientes/no aplica no se acreditan como contenido fisico.

No cambia el centro ni se crea acta de instalacion o retiro. Se conservan las
guias canceladas, tecnicos, fechas de trabajo, movimientos, observacion y
adjuntos. Una instantanea guarda todas las filas originales, incluidas IP,
bultos y cantidades. Solo entonces se retiran sus asociaciones vivas al centro
para permitir reutilizar las series sin dejar duplicados en Datos IP.
Las reservas del trabajo se cancelan con motivo, responsable y fecha. Las
reservas de equipos aun en un departamento se liberan, pero no se acreditan
como recibidos si no figuraban fisicamente en la planilla.

El armado cambia a devuelto_bodega, no se puede borrar, editar, reactivar ni
volver a despachar. En Armado tecnico, el filtro Historial: devueltos a bodega
muestra la ficha y su comprobante. En Bodega hay una vista Devueltos a bodega.
El total activo es cero; el comprobante conserva los bultos originales.
Materiales devueltos se consultan por separado dentro de En bodega; sus
cantidades no incrementan el contador de equipos serializados.

## Seguridad y consistencia

- Roles: admin, superadmin, inventario, bodega, operaciones, almacen,
  logistica/logistico. El backend valida la autorizacion.
- Solo un armado por origen, finalizado, con guias canceladas, sin despacho
  vigente, recepcion en centro ni informes operativos/instalacion confirmada.
  La actividad de instalacion vinculada debe estar cancelada en Calendario.
- Version del contenido y centro comprobados al confirmar; un cambio posterior
  a la consulta exige volver a abrir el formulario.
- Una sola transaccion, bloqueo de centro/armado, bloqueos de serie compartidos
  con el escaneo y restriccion unica de devolucion por armado.
- Un reintento de la misma recepcion devuelve el comprobante guardado sin
  incrementar inventario ni cambiar su autor/fecha.
- Bloquea series repetidas, equipos presentes en otro centro, stock asignado a
  otro proceso, reservas ajenas y referencias externas a equipos de la planilla.
- Las solicitudes antiguas de mobile no pueden recrear equipos o materiales
  dentro del armado devuelto.

## Mobile y despliegue

La consulta habitual /armados/ omite los devueltos. No hace falta cambiar el APK
para dejar de ofrecerlos como trabajo activo. El historial web solicita
incluir_devueltos=1 o estado=devuelto_bodega. El backend rechaza escrituras en
el armado aunque una pantalla antigua siga abierta o haya datos cacheados.
Sin conexion, la app puede seguir mostrando su cache hasta sincronizar.

Actualizar y reiniciar el backend primero. El db.create_all() existente crea
armados_devoluciones y bodega_materiales_devueltos; no hay columnas nuevas en
tablas existentes ni dependencias adicionales. Despues actualizar el frontend.
No ejecutar devoluciones contra datos reales como parte del despliegue.

## Pruebas

python -m unittest discover -s tests -p test_armado_devolucion.py -q

Usa SQLite en memoria y la fixture aislada de test_armado_destino; nunca inicia
create_app ni conecta a configuraciones o datos de produccion.

Las devoluciones por bulto, equipo y cantidad parcial quedan para las etapas
siguientes. No deben simularse con una recepcion completa.
