# Inicio Bodega

Portada web de consulta en `/inicio-bodega`, permiso `inicio_bodega` en Roles.
Disponible por defecto para admin y operaciones. Los roles personalizados deben
tener este permiso; para abrir movimientos e inventario necesitan tambien
`bodega_retiros` e `inventario_bodega`, respectivamente.

## Datos y unidades

- Despachos: mismo resumen compartido que Bodega Retiros. Se cuentan armados
  finalizados unicos, no guias; las guias canceladas no son envios vigentes.
- Retornos a bodega: equipos pendientes de recibir de retiros, instalaciones y
  cambios de mantencion; no se mezclan con los envios hacia el centro.
- En bodega: registros del inventario central sin baja ni asignacion vigente,
  separados por disponibilidad del backend: listos, en revision, por entregar,
  reservados, no disponibles o sin clasificar. La suma coincide con el total.
  Reservados se cuenta por separado aunque tenga habilitada la asignacion
  solo a su destino. Por entregar no implica recepcion fisica del departamento.
- Trabajos: armados pendientes/en proceso/prefinalizados y soportes de terreno
  pendientes/en seguimiento. Sin limitar al dia o ano actual.
- Una mantencion sin reserva no implica que necesita un equipo.
- Una reserva que sigue en revision no representa una entrega fisica a bodega.
- Agenda de trabajos en curso: mismas actividades de calendario que Home
  (hoy, en progreso o pendientes con soporte); excluye canceladas y terminadas.
  Incluye retiros y mantenciones sin soporte y muestra los tecnicos asignados.
  Los armados en preparacion se muestran una sola vez en la agenda.
- Un retiro previsto o un posible cambio de mantencion no suma transito hasta
  que los equipos retornados queden registrados en los informes.
- Listas separadas de equipos asignados a tecnicos y reservas activas de los
  departamentos, con serie, destino, responsable, fecha y etapa de entrega.
- No se presenta un saldo contable ni un inventario fisico certificado. Los
  informes y diferencias se siguen consultando en Inventario Bodega.

## Actualizacion

Consulta al abrir, al volver al foco/visibilidad y al reconectar Socket.IO.
Escucha los eventos actuales y `bodega_updated`, invalidacion sin datos privados
emitida tras escrituras exitosas de retiros, actas e informes de mantencion.
No hay consultas por intervalo. Se agrupan eventos y se conservan los datos
anteriores con un aviso si una fuente falla, sin sustituirlos por ceros.

Los accesos a Bodega Retiros aceptan `vista=transito|despachos|asignaciones|bodega|seguimiento`,
`estado=por_despachar|en_transito|en_espera|recepcionados` y `buscar` en despachos.
No modifica operaciones ni requiere migraciones, librerias nuevas o APK.
