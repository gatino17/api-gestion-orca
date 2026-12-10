BEGIN;
ALTER TABLE permisos_trabajo ADD COLUMN IF NOT EXISTS boca_conexion_numero VARCHAR(20);
ALTER TABLE permisos_trabajo ADD COLUMN IF NOT EXISTS boca_conexion_nombre VARCHAR(150);
COMMIT;
