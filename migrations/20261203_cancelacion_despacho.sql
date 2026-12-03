-- Tambien se aplica de forma idempotente al iniciar el backend.
ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS motivo_cancelacion TEXT;
ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS fecha_cancelacion TIMESTAMP;
ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS cancelado_por_id INTEGER;
ALTER TABLE armados_guias_salida ADD COLUMN IF NOT EXISTS cancelado_por_nombre VARCHAR(100);
