# Documento de cese compartido

En Centros > Editar Centro, estado Cese, el icono de adjuntar esta junto a la fecha de termino. El archivo se selecciona y se confirma con **Guardar Centro**. No se sube al elegirlo ni al cancelar la ventana.

El icono verde indica que el cese ya tiene un documento. PDF, JPG y PNG; maximo 10 MB. El servidor verifica tambien su contenido. Adjuntar requiere una sesion con acceso a Centros o Registro Documentos.

El PUT habitual de `/api/centros/<id>` sigue aceptando JSON. Cuando lleva archivo, acepta multipart con `datos_centro` (JSON completo, conservando sus tipos) y `documento_cese`. El cambio de centro, su fecha y su respaldo se confirman juntos. Un error conserva el documento anterior y limpia el archivo nuevo.

Registro Documentos usa el mismo registro `Cese`. Guardar un respaldo para el mismo centro y fecha reutiliza el cese existente en lugar de crear un duplicado. Cambiar un centro que ya esta en cese conserva su documento si no se adjunta otro.

No requiere migraciones ni APK. Actualizar/reiniciar el backend y actualizar el frontend. Los archivos viven en `uploads/ceses_docs` del backend y deben incluirse en sus respaldos persistentes; no se publican en Git.
