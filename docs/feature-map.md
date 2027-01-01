# Mapa de funcionalidades

Une cada funcionalidad con su especificación, la pantalla del portal, el workflow de Temporal y el código. Los escenarios de demo salen de `backend/aip/samples.py`; la columna "Estado esperado" es el estado del Expediente que ese escenario debe alcanzar.

## `broker-intake` · Entrada del bróker

**Especificación:** [openspec/specs/broker-intake/spec.md](../openspec/specs/broker-intake/spec.md)  
**Pantalla:** `/mails`, y Simulador Demo, visible en todas  
**Código:** `backend/aip/services/gateway/ingest.py`, `backend/aip/services/gateway/sorting.py`, `backend/aip/watcher.py`, `backend/aip/services/gateway/simulator.py`, `backend/aip/documents/reader.py`, `frontend/components/simulator.tsx`, `frontend/components/broker-mail.tsx`, `backend/aip/rules/matching.py`, `backend/aip/services/gateway/placement.py`, `backend/aip/services/gateway/mails.py`, `backend/aip/llm/mail.py`, `backend/tests/test_mails.py`, `backend/aip/rules/envelope.py`, `backend/tests/test_envelopes.py`, `frontend/app/mails/page.tsx`, `scripts/cli.py`, `scripts/load.py`

## `document-reading` · Lectura de documentos

**Especificación:** [openspec/specs/document-reading/spec.md](../openspec/specs/document-reading/spec.md)  
**Pantalla:** `/readings`  
**Workflow:** todos los que reciben un documento  
**Código:** `backend/aip/documents/reader.py`, `backend/aip/documents/ocr.py`, `backend/aip/documents/formats.py`, `backend/aip/documents/classify.py`, `backend/aip/llm/classify.py`, `backend/aip/rules/sorting.py`, `backend/tests/test_classification.py`, `backend/aip/documents/variants.py`, `backend/aip/llm/reading.py`, `backend/aip/llm/client.py`, `backend/aip/llm/check.py`, `backend/tests/test_agent.py`, `backend/aip/evals/reading.py`, `backend/aip/rules/reading.py`, `backend/aip/rules/envelope.py`, `backend/tests/test_envelopes.py`, `backend/aip/workflows/base.py`, `backend/aip/services/gateway/readings.py`, `backend/tests/test_reading.py`, `backend/tests/test_steps.py`, `scripts/cli.py`, `frontend/app/readings/page.tsx`

| Escenario | Etiqueta | Estado esperado |
| --- | --- | --- |
| `property_changed` | Property con el formato cambiado | `PENDING_REVIEW` |
| `property_scanned` | Property escaneada | `PENDING_REVIEW` |
| `claim_other_format` | Siniestro en otro formato | `PENDING_REVIEW` |
| `property_logo_table` | Property con logo y tabla | `PENDING_REVIEW` |
| `property_two_sums` | Property con dos capitales | `PENDING_REVIEW` |
| `claim_letter` | Siniestro en una carta | `PENDING_REVIEW` |
| `claim_with_invoice` | Siniestro con su factura en otro PDF | `PAID` |
| `life_medical_form` | Life con el cuestionario médico aparte | `PENDING_REVIEW` |
| `life_email` | Life en un correo sin PDF | `PENDING_REVIEW` |

## `underwriting` · Suscripción

**Especificación:** [openspec/specs/underwriting/spec.md](../openspec/specs/underwriting/spec.md)  
**Pantalla:** `/underwriting`, y `/team` para las autorizaciones y el reparto  
**Workflow:** `LineUnderwritingWorkflow`. Los Expedientes anteriores a la versión 12 terminan en `PropertyUnderwritingWorkflow` y `LifeUnderwritingWorkflow`  
**Código:** `backend/aip/workflows/underwriting.py`, `backend/aip/workflows/base.py`, `backend/aip/rules/authority.py`, `backend/aip/staffing.py`, `backend/aip/services/gateway/team.py`, `backend/tests/test_authority.py`, `frontend/app/team/page.tsx`, `frontend/components/team.tsx`, `backend/aip/rules/underwriting.py`, `backend/aip/llm/client.py`, `backend/aip/rules/requests.py`, `backend/aip/llm/check.py`, `backend/tests/test_requests.py`, `backend/aip/workflows/research.py`, `backend/aip/rules/research.py`, `backend/aip/lookups.py`, `backend/tests/test_research.py`, `frontend/app/underwriting/page.tsx`, `frontend/components/broker-request.tsx`, `backend/aip/workflows/offers.py`, `backend/aip/rules/offers.py`, `backend/aip/llm/offers.py`, `backend/tests/test_offers.py`, `backend/aip/rules/changes.py`, `backend/tests/test_offer_changes.py`, `frontend/components/offer.tsx`, `backend/aip/rules/contract.py`, `backend/aip/rules/billing.py`, `backend/tests/test_contract.py`, `frontend/components/billing.tsx`

| Escenario | Etiqueta | Estado esperado |
| --- | --- | --- |
| `property_auto` | Property auto-aprobable | `OFFER_SENT` |
| `property_low_confidence` | Property con confianza baja | `PENDING_REVIEW` |
| `property_reject` | Property fuera de apetito | `REJECTED` |
| `property_high_sum` | Property de alta suma (4 ojos) | `PENDING_REVIEW` |
| `property_quarterly` | Property con pago trimestral domiciliado | `OFFER_SENT` |
| `property_temporary` | Property temporal de dos meses | `PENDING_REVIEW` |
| `property_rare_activity` | Property con actividad fuera de la tarifa | `OFFER_SENT` |
| `property_rare_hazard` | Property con actividad rara y peligrosa | `PENDING_REVIEW` |
| `property_injection` | Property con prompt injection | `PENDING_REVIEW` |
| `life_auto` | Life auto-aprobable | `OFFER_SENT` |
| `life_review` | Life con antecedentes médicos | `PENDING_REVIEW` |
| `life_other_insured` | Life con otra persona asegurada | `PENDING_REVIEW` |
| `life_excluded` | Life fuera de la edad de contratación | `PENDING_REVIEW` |
| `life_unanswered` | Life con un dato sin contestar | `WAITING_BROKER` |
| `life_hidden_answer` | Life con un dato escrito en otro sitio | `PENDING_REVIEW` |

## `company-rules` · Reglas de la Compañía

**Especificación:** [openspec/specs/company-rules/spec.md](../openspec/specs/company-rules/spec.md)  
**Pantalla:** `/rules`  
**Workflow:** todos  
**Código:** `companias/compania-a/paquete.yaml`, `companias/compania-b/paquete.yaml`, `backend/aip/rulebook.py`, `backend/aip/rulebook_files.py`, `backend/aip/rulebook_store.py`, `backend/aip/rules/engine.py`, `backend/aip/rules/form.py`, `backend/aip/rules/company.py`, `backend/aip/rules/fitting.py`, `backend/aip/llm/matching.py`, `backend/tests/test_fitting.py`, `backend/aip/services/gateway/rules.py`, `backend/aip/services/rules_evaluation.py`, `backend/aip/services/hints_evaluation.py`, `backend/tests/test_reading_hints.py`, `backend/aip/llm/manual.py`, `backend/aip/products.py`, `backend/tests/test_rulebook.py`, `backend/tests/test_company_rules.py`, `backend/tests/test_rules_lifecycle.py`, `backend/tests/test_product.py`, `scripts/cli.py`, `frontend/app/rules/page.tsx`, `frontend/components/rules/editor.tsx`, `frontend/components/rules/hints.tsx`, `frontend/components/rules/reading.tsx`, `frontend/components/rules/terms.tsx`

## `configurable-lines` · Ramos

**Especificación:** [openspec/specs/configurable-lines/spec.md](../openspec/specs/configurable-lines/spec.md)  
**Pantalla:** `/rules` para definirlos, y `/underwriting` y `/operations` para sus Expedientes  
**Workflow:** `LineUnderwritingWorkflow`, `ClaimsProcessingWorkflow`, `EndorsementWorkflow`  
**Código:** `companias/compania-a/ramos/property/ramo.yaml`, `companias/compania-a/ramos/life/ramo.yaml`, `companias/compania-a/ramos/ciber/ramo.yaml`, `backend/aip/lines.py`, `backend/aip/rulebook.py`, `backend/aip/rulebook_files.py`, `backend/aip/rules/engine.py`, `backend/aip/rules/company.py`, `backend/aip/lookups.py`, `backend/aip/workflows/underwriting.py`, `backend/aip/documents/generator.py`, `backend/aip/documents/formats.py`, `backend/aip/rulebook_v1.py`, `backend/aip/tools.py`, `backend/tests/test_tools.py`, `backend/tests/test_lines.py`, `backend/tests/test_old_rules.py`, `frontend/components/rules/editor.tsx`, `frontend/components/rules/line.tsx`, `frontend/components/rules/tools.tsx`  
**Cómo se hace una Herramienta:** [herramientas/README.md](../herramientas/README.md)

| Escenario | Etiqueta | Estado esperado |
| --- | --- | --- |
| `ciber_auto` | Ciber auto-aprobable | `OFFER_SENT` |
| `ciber_review` | Ciber con servicios expuestos en internet | `PENDING_REVIEW` |
| `ciber_reject` | Ciber fuera de apetito | `REJECTED` |
| `ciber_unanswered` | Ciber con un dato sin contestar | `WAITING_BROKER` |
| `ciber_claim` | Siniestro de Ciber con su factura | `PAID` |
| `ciber_claim_no_invoice` | Siniestro de Ciber sin su factura | `PENDING_REVIEW` |

## `interoperability` · Interoperabilidad

**Especificación:** [openspec/specs/interoperability/spec.md](../openspec/specs/interoperability/spec.md)  
**Pantalla:** `/integrations`, con un enlace desde `/policies`, y `/rules` para configurarla  
**Workflow:** ninguno: los hechos se anotan desde el PAS y la proyección de los Expedientes  
**Código:** `backend/aip/interop/canonical/models.py`, `backend/aip/interop/canonical/catalogs.py`, `backend/aip/interop/canonical/events.py`, `backend/aip/interop/ports.py`, `backend/aip/interop/adapters/cdr.py`, `backend/aip/interop/adapters/eiac.py`, `backend/aip/interop/adapters/remote_http.py`, `backend/aip/interop/outbox.py`, `backend/aip/interop/batch.py`, `backend/aip/interop/transport.py`, `backend/aip/interop/dispatch.py`, `backend/aip/interop/service.py`, `backend/aip/services/gateway/interop.py`, `companias/compania-a/integraciones.yaml`, `integraciones/ejemplo_broker/servicio.py`, `scripts/cli.py`, `frontend/app/integrations/page.tsx`, `frontend/components/integrations/eiac.tsx`, `frontend/components/integrations/cdr.tsx`, `frontend/components/integrations/connectors.tsx`, `frontend/components/rules/links.tsx`, `backend/tests/test_interop_cdr.py`, `backend/tests/test_interop_eiac.py`, `backend/tests/test_interop_remote.py`  
**Cómo se hace una Integración:** [integraciones/README.md](../integraciones/README.md), y para una IA, [integraciones/AGENTS.md](../integraciones/AGENTS.md)

## `endorsements` · Suplementos

**Especificación:** [openspec/specs/endorsements/spec.md](../openspec/specs/endorsements/spec.md)  
**Pantalla:** `/underwriting`  
**Workflow:** `EndorsementWorkflow`  
**Código:** `backend/aip/workflows/underwriting.py`, `backend/aip/rules/underwriting.py`, `backend/aip/services/pas.py`

| Escenario | Etiqueta | Estado esperado |
| --- | --- | --- |
| `endorsement_auto` | Suplemento auto-aprobable | `PENDING_SIGNATURE` |
| `endorsement_review` | Suplemento con aumento del 90 % | `PENDING_REVIEW` |

## `renewals` · Renovaciones

**Especificación:** [openspec/specs/renewals/spec.md](../openspec/specs/renewals/spec.md)  
**Pantalla:** `/renewals`, y `/underwriting` para decidirlas  
**Workflow:** `RenewalWorkflow`  
**Código:** `backend/aip/renewals.py`, `backend/aip/rules/renewals.py`, `backend/aip/workflows/renewal.py`, `backend/aip/workflows/offers.py`, `backend/aip/services/gateway/renewals.py`, `backend/aip/services/pas.py`, `companias/compania-a/renovaciones/criterios.yaml`, `companias/compania-b/renovaciones/criterios.yaml`, `backend/tests/test_renewals.py`, `backend/tests/test_renewal_flow.py`, `scripts/cli.py`, `frontend/app/renewals/page.tsx`

Se abren solas: al arrancar la demo hay cuatro pólizas que vencen pronto, una por cada propuesta y otra a la que le falta un dato.

## `claims` · Siniestros

**Especificación:** [openspec/specs/claims/spec.md](../openspec/specs/claims/spec.md)  
**Pantalla:** `/operations`  
**Workflow:** `ClaimsProcessingWorkflow`  
**Código:** `backend/aip/rules/authority.py`, `backend/aip/workflows/claims.py`, `backend/aip/rules/claims.py`, `backend/aip/services/fraud.py`, `frontend/app/operations/page.tsx`

| Escenario | Etiqueta | Estado esperado |
| --- | --- | --- |
| `claim_normal` | Siniestro con pago automático | `PAID` |
| `claim_four_eyes` | Siniestro con pago a 4 ojos | `PAYMENT_PENDING` |
| `claim_review` | Siniestro a tramitador | `PENDING_REVIEW` |
| `claim_fraud` | Siniestro fraudulento (SIU) | `SIU` |
| `claim_unsigned` | Siniestro sobre póliza sin firmar | `REJECTED` |

## `payouts` · Pagos

**Especificación:** [openspec/specs/payouts/spec.md](../openspec/specs/payouts/spec.md)  
**Pantalla:** `/operations`  
**Workflow:** `LowValuePayoutWorkflow`  
**Código:** `backend/aip/rules/authority.py`, `backend/aip/workflows/finance.py`, `backend/aip/rules/finance.py`, `backend/aip/activities/finance.py`, `backend/aip/services/bank.py`, `backend/aip/services/gateway/treasury.py`

## `premiums` · Conciliación de primas

**Especificación:** [openspec/specs/premiums/spec.md](../openspec/specs/premiums/spec.md)  
**Pantalla:** `/operations`  
**Workflow:** `PremiumReconciliationWorkflow`  
**Código:** `backend/aip/rules/authority.py`, `backend/aip/workflows/finance.py`, `backend/aip/rules/finance.py`, `backend/aip/services/bank.py`, `backend/aip/services/pas.py`, `backend/aip/rules/billing.py`

| Escenario | Etiqueta | Estado esperado |
| --- | --- | --- |
| `premium_confirmed` | Prima cobrada | `PREMIUM_PAID` |
| `premium_in_transit` | Prima en tránsito | `IN_TRANSIT` |
| `premium_mismatch` | Prima con descuadre (-150 EUR) | `PENDING_REVIEW` |

## `policy-history` · Historial de pólizas

**Especificación:** [openspec/specs/policy-history/spec.md](../openspec/specs/policy-history/spec.md)  
**Pantalla:** `/policies`, y al abrir un Expediente en las demás  
**Código:** `backend/aip/history.py`, `backend/aip/services/gateway/history.py`, `backend/aip/services/pas.py`, `frontend/app/policies/page.tsx`, `frontend/components/history.tsx`, `scripts/cli.py`

## `area-dashboard` · Resumen del área

**Especificación:** [openspec/specs/area-dashboard/spec.md](../openspec/specs/area-dashboard/spec.md)  
**Pantalla:** `/dashboard`  
**Código:** `backend/aip/dashboard.py`, `backend/aip/services/gateway/dashboard.py`, `backend/aip/security/access.py`, `backend/tests/test_dashboard.py`, `scripts/cli.py`, `frontend/app/dashboard/page.tsx`, `frontend/components/closed-by-day.tsx`

## `case-questions` · Preguntas a un Expediente

**Especificación:** [openspec/specs/case-questions/spec.md](../openspec/specs/case-questions/spec.md)  
**Pantalla:** panel «Pregunta a la IA sobre este expediente» en `/underwriting` y `/operations`  
**Código:** `backend/aip/dossier.py`, `backend/aip/llm/questions.py`, `backend/aip/services/gateway/questions.py`, `backend/aip/evals/language.py`, `backend/tests/test_questions.py`, `frontend/components/questions.tsx`, `scripts/cli.py`

## `correction-learning` · Aprender de las correcciones

**Especificación:** [openspec/specs/correction-learning/spec.md](../openspec/specs/correction-learning/spec.md)  
**Pantalla:** `/learning`, y el motivo al corregir en `/underwriting` y `/operations`  
**Código:** `backend/aip/corrections.py`, `backend/aip/learning.py`, `backend/aip/rules/learning.py`, `backend/aip/llm/learning.py`, `backend/aip/services/learning_exam.py`, `backend/aip/services/gateway/learning.py`, `backend/aip/learning_samples.py`, `backend/aip/evals/language.py`, `backend/tests/test_learning.py`, `scripts/cli.py`, `frontend/app/learning/page.tsx`, `frontend/components/learning/group.tsx`

## `qa-sampling` · QA Sampling

**Especificación:** [openspec/specs/qa-sampling/spec.md](../openspec/specs/qa-sampling/spec.md)  
**Pantalla:** `/qa`, y el botón «Guardar en el Golden Dataset» en `/underwriting`  
**Código:** `backend/aip/services/gateway/quality.py`, `backend/aip/services/gateway/golden.py`, `backend/aip/workflows/underwriting.py`, `backend/tests/test_golden.py`, `scripts/cli.py`, `frontend/app/qa/page.tsx`, `frontend/components/golden.tsx`

## `agent-governance` · Gobierno de agentes

**Especificación:** [openspec/specs/agent-governance/spec.md](../openspec/specs/agent-governance/spec.md)  
**Pantalla:** `/governance`  
**Código:** `backend/aip/registry.py`, `backend/aip/services/gateway/governance.py`, `backend/aip/evals/runner.py`, `backend/aip/evals/reading.py`, `backend/aip/evals/research.py`, `backend/aip/evals/classification.py`, `backend/aip/evals/language.py`, `backend/tests/test_support_agents.py`, `backend/aip/activities/llm.py`, `backend/aip/llm/research.py`, `backend/aip/llm/mock_models.py`, `backend/aip/llm/mock_language.py`, `backend/aip/lookups.py`, `backend/tests/test_models.py`, `backend/tests/test_steps.py`, `backend/tests/test_research.py`, `backend/tests/test_classification.py`, `frontend/app/governance/page.tsx`

## `privacy` · Privacidad

**Especificación:** [openspec/specs/privacy/spec.md](../openspec/specs/privacy/spec.md)  
**Pantalla:** `/governance`, `/users` para gestionar usuarios, y el menú de todas  
**Código:** `backend/aip/security/access.py`, `backend/tests/test_access.py`, `backend/aip/services/gateway/users.py`, `backend/aip/security/identity.py`, `backend/tests/test_users.py`, `frontend/app/users/page.tsx`, `scripts/cli.py`, `frontend/components/shell.tsx`, `backend/aip/llm/redaction.py`, `backend/aip/llm/privacy.py`, `backend/tests/test_pii.py`, `backend/aip/documents/anonymize.py`, `backend/aip/security/codec.py`, `backend/aip/security/crypto.py`, `backend/aip/services/codec_server.py`, `backend/aip/storage.py`, `backend/aip/archiver.py`

## `workflow-versions` · Versiones de workflow

**Especificación:** [openspec/specs/workflow-versions/spec.md](../openspec/specs/workflow-versions/spec.md)  
**Pantalla:** `/qa`, junto a la versión del agente  
**Workflow:** todos  
**Código:** `backend/aip/workflow_versions.py`, `backend/aip/workflows/base.py`, `backend/aip/services/gateway/cases.py`, `backend/tests/test_versions.py`, `backend/tests/record_histories.py`, `scripts/cli.py`, `frontend/app/qa/page.tsx`

## `alerting` · Alertas

**Especificación:** [openspec/specs/alerting/spec.md](../openspec/specs/alerting/spec.md)  
**Pantalla:** `/alerts`  
**Código:** `backend/aip/rules/alerts.py`, `backend/aip/alerting.py`, `backend/aip/services/gateway/alerts.py`, `backend/aip/archiver.py`, `backend/tests/test_alerts.py`, `scripts/cli.py`, `frontend/app/alerts/page.tsx`

## `observability` · Observabilidad

**Especificación:** [openspec/specs/observability/spec.md](../openspec/specs/observability/spec.md)  
**Código:** `backend/aip/telemetry.py`, `backend/aip/langfuse.py`, `backend/aip/langfuse_setup.py`, `backend/aip/langfuse_compare.py`, `backend/tests/test_langfuse.py`, `backend/aip/activities/llm.py`, `backend/aip/llm/client.py`, `backend/aip/storage.py`, `backend/aip/services/gateway/cases.py`, `backend/tests/test_controls.py`, `scripts/cli.py`

## `recovery` · Recuperación

**Especificación:** [openspec/specs/recovery/spec.md](../openspec/specs/recovery/spec.md)  
**Código:** `scripts/backup.sh`, `backend/tests/test_controls.py`

