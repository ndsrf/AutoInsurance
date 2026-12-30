# ADR 004: Dependencias de la demo

## Estado

Aceptada.

## Contexto

La demo tiene que arrancar igual en otra máquina, sin claves de API ni servicios de terceros.

## Decisión

- Versiones exactas de Python en `backend/requirements.txt` y `requirements-dev.txt`. El portal declara rangos en `package.json` y se instala con `npm ci` desde `package-lock.json`.
- Imágenes: `temporalio/auto-setup:1.29.7`, `temporalio/ui:2.61.0`, `temporalio/admin-tools:1.33.0` (tests) y `pgsty/minio:RELEASE.2026-08-04T00-00-00Z`. PostgreSQL, Python y Node fijan versión mayor (`postgres:16-alpine`, `python:3.12-slim`, `node:22-alpine`).
- Solo con `make langfuse`: `langfuse/langfuse:4.107.0`, `langfuse/langfuse-worker:4.107.0`, `clickhouse/clickhouse-server:26.3.87.14` y `valkey/valkey:8.1-alpine` ([ADR 022](022-langfuse-como-visor.md)).
- MinIO se toma de `pgsty/minio`, un fork comunitario, porque la imagen oficial `minio/minio` ya no está disponible en Docker Hub.
- El registro fija el modelo exacto `claude-opus-5-5` porque admite Zero Data Retention, con `gpt-5-2025-08-07` de respaldo. El código no activa ni comprueba esa condición: depende de la cuenta del proveedor.
- Por defecto `MOCK_LLM=true`: no se llama a ningún proveedor. Un agente puede usar un modelo local de Ollama (`ollama/ollama:0.40.22`, [ADR 019](019-modelos-de-prueba-y-locales.md)).

## Consecuencias

- `make up` funciona sin claves y los resultados son repetibles.
- Las imágenes con etiqueta mayor pueden cambiar entre construcciones.
- Con `MOCK_LLM=false` cambian los resultados y el respaldo de OpenAI queda fuera del motivo de elección del modelo principal.
