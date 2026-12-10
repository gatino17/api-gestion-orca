BEGIN;
ALTER TABLE mantenciones_terreno ADD COLUMN IF NOT EXISTS boca_conexion_numero VARCHAR(20);
ALTER TABLE mantenciones_terreno ADD COLUMN IF NOT EXISTS boca_conexion_nombre VARCHAR(150);
ALTER TABLE mantenciones_terreno ADD COLUMN IF NOT EXISTS trabajo_pendiente TEXT;
COMMIT;
