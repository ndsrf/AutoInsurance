# Plan de implementación

Principio rector: **el modelo propone; el código determinista decide.**

Orden de construcción: cada bloque solo depende de los anteriores.

| # | Módulo | Contenido | Ubicación |
|---|--------|-----------|-----------|
| 1 | Contratos y datos | Modelos Pydantic, esquema PostgreSQL (`core`, `pas`, `bank`, `fraud`, `kms`), migración Alembic | `backend/aip/contracts.py`, `db.py`, `backend/migrations` |
| 2 | Seguridad | JWT/JWKS, RBAC, Context Propagator, KMS, codec AES-GCM por expediente, crypto-shredding | `backend/aip/security` |
| 3 | Documentos | Claim Check (MinIO + SHA-256), generador de PDFs, lectura y resaltado de citas | `backend/aip/documents`, `storage.py` |
| 4 | Agente IA | Motor determinista, proveedores reales opcionales, redacción de PII, verificación de citas, presupuesto de tokens | `backend/aip/llm` |
| 5 | Reglas | Rating, umbrales, cobertura, IBAN, 4 ojos y tolerancias. Funciones puras | `backend/aip/rules` |
| 6 | Mocks de negocio | Auth, Codec/KMS, PAS, evaluación, fraude, banco/ERP | `backend/aip/services` |
| 7 | Plano de control | 6 workflows, activities y 6 pools de workers con credenciales separadas, y el archivador | `backend/aip/workflows`, `activities`, `worker.py` |
| 8 | Ingesta y API | Email, SFTP vigilado, documentos, JSON estructurado; API del portal y simulador | `backend/aip/services/gateway`, `watcher.py` |
| 9 | Bootstrap | Migraciones, semillas, namespaces, search attributes, buckets y PDFs de ejemplo. Idempotente | `backend/aip/bootstrap.py` |
| 10 | Portal | 4 módulos, selector de usuario y panel Simulador Demo | `frontend/` |
| 11 | Verificación | `make test`, `make eval`, `make demo` | `backend/tests`, `backend/aip/evals`, `scripts/run_demo.py` |

## Decisiones de diseño

- **Namespaces aislados.** `uw-property`, `uw-life`, `claims` y `finance-prod`. Un child workflow no puede cruzar namespaces, así que Claims lanza el pago con una Activity cuyo `workflow_id` es determinista (`payout-<siniestro>`).
- **Clave por expediente.** El codec deriva la clave del `workflow_id`. El KMS asocia cada expediente a un cliente; borrar un cliente destruye todas sus claves (historial de Temporal, PDFs y archivo WORM).
- **Mínimo privilegio.** Solo `worker-finance` recibe la clave del banco y solo `worker-pas` la de escritura del PAS. El worker que lee PDFs no tiene ninguna de las dos.
- **Kill Switch en vivo.** La versión de configuración se fija al iniciar el expediente; el interruptor, en cambio, se consulta justo antes de cada acción automática.
- **Firma y cobro son ejes distintos.** Una prima puede cobrarse antes de la firma. Claims exige firma, no cobro.
