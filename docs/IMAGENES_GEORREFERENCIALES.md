# Imagenes georreferenciales de instalacion

- Registro documentos > Instalacion permite guardar dos imagenes opcionales por centro, independientemente de sus actas o documentos manuales.
- Cada posicion permite adjuntar, reemplazar o quitar su imagen. Los cambios se confirman con **Guardar imagenes**.
- Consulta Centro muestra las imagenes bajo el titulo **Geo-referencia**, debajo de sus botones de accion y sin controles de ampliacion. El formulario de carga conserva su vista previa ampliada.
- Son referencias visuales cargadas por el usuario: no se extraen coordenadas GPS ni se genera un mapa.

## API y permisos

`/api/instalaciones/centros/<centro_id>/imagenes-georreferenciales`

- GET: lista los metadatos del centro.
- PUT multipart: `imagen_1` y/o `imagen_2`; para quitar una imagen, `eliminar_1=1` o `eliminar_2=1`. No mezclar cargar y quitar la misma posicion.
- GET `/<imagen_id>`: imagen JPEG autenticada, solo si pertenece a ese centro.
- Todas las rutas requieren el token de inicio de sesion. Lectura: acceso a Consulta Centro o Registro documentos; escritura: Registro documentos. Se consultan los permisos actuales del rol en el backend.

Se aceptan JPG, PNG y WebP de hasta 5 MB y 20 megapixeles por imagen. El servidor verifica el contenido, corrige la orientacion y normaliza a JPEG de hasta 2400 px para su visualizacion.

## Despliegue y respaldo

Actualizar y reiniciar primero el backend: el `db.create_all()` existente crea la tabla nueva `centros_imagenes_georreferenciales`. Despues actualizar el frontend.

Los archivos se guardan en `uploads/instalaciones_georreferenciales` respecto al directorio de trabajo del backend; la configuracion Flask `INSTALACION_IMAGENES_UPLOAD_FOLDER` permite cambiarlo. La carpeta debe ser persistente, escribible por el servicio y respaldarse junto con la base de datos. No se publica en Git.

Si local y servidor comparten base de datos pero no los archivos, una imagen cargada localmente no estara disponible en el servidor. Cargarla desde la web del servidor o transferir su carpeta de respaldo conservando los nombres.
