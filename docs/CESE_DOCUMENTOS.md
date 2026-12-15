# Documento de cese compartido

En Centros > Editar Centro, estado Cese, el icono de adjuntar esta junto a la fecha de termino. El archivo se selecciona y se confirma con **Guardar Centro**. No se sube al elegirlo ni al cancelar la ventana.

El icono verde indica que el cese ya tiene un documento. PDF, JPG y PNG; maximo 10 MB. El servidor verifica tambien su contenido. Adjuntar requiere una sesion con acceso a Centros o Registro Documentos.

El PUT habitual de `/api/centros/<id>` sigue aceptando JSON. Cuando lleva archivo, acepta multipart con `datos_centro` (JSON completo, conservando sus tipos) y `documento_cese`. El cambio de centro, su fecha y su respaldo se confirman juntos. Un error conserva el documento anterior y limpia el archivo nuevo.

Registro Documentos usa el mismo registro `Cese`. Guardar un respaldo para el mismo centro y fecha reutiliza el cese existente en lugar de crear un duplicado. Cambiar un centro que ya esta en cese conserva su documento si no se adjunta otro.

No requiere migraciones ni APK. Actualizar/reiniciar el backend y actualizar el frontend. Los archivos viven en `uploads/ceses_docs` del backend y deben incluirse en sus respaldos persistentes; no se publican en Git.

## Lectura de PDF en el servidor

La validacion usa `pypdf` o, si no esta disponible, `PyPDF2`. Ambos figuran en `requirements.txt`. Si faltan los dos en el entorno que ejecuta Gunicorn, ambas paginas responden 503 con un mensaje de configuracion del servidor, sin modificar el cese ni reemplazar su documento anterior. No es un problema del archivo del usuario.

Para comprobarlo, ejecutar `python -m pip show pypdf PyPDF2` con el Python del entorno virtual del servicio, no con otro Python del sistema. Instalar las dependencias PDF del proyecto en ese entorno y reiniciar `api-gestion-orca.service`. El registro del servicio conserva el detalle tecnico de errores de lectura inesperados. Los PDF invalidos o protegidos con contrasena siguen rechazandose.
