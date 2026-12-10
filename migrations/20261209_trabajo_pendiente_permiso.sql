BEGIN;
ALTER TABLE permisos_trabajo ADD COLUMN IF NOT EXISTS trabajo_pendiente TEXT;
COMMIT;
