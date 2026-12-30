# PII, datos médicos y reproducibilidad

## Why

Javier preguntó qué más se podía hacer para minimizar la PII y reproducir los modelos, y pidió hacerlo, con un
modelo defectuoso más completo.

## What Changes

- Detector local (spaCy `es_core_news_md`) y reglas para nombres, direcciones y empresas sin rótulo.
- Datos de cada Expediente cifrados en PostgreSQL, y datos de salud solo a proveedores autorizados.
- Traza repetible, también sin Expediente, con caducidad.
- Cinco formas de fallar en las pruebas del Golden Dataset, el caso G23 y el texto obligado a estar en su cita.

## Fuera de alcance

Modelo local para Life (llega con el proveedor `ollama` de otro cambio), cifrar título, avisos y PAS, y medir
con un modelo real cuánto varía entre repeticiones.

## Supuestos sin confirmar

1. Proveedor autorizado para datos de salud: solo `anthropic`.
2. Las trazas sin Expediente duran 30 días.
3. Una clave única para la columna de datos, no una por Expediente.

## Impact

`llm/`, gateway, archivador, `db.py`, Compose, imagen del backend (spaCy y su modelo), evals y documentación.
