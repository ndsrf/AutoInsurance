# Personas

Para quién es cada funcionalidad: quién la usa, qué necesita y qué no puede hacer. Cada especificación de
[openspec/specs/](../openspec/specs/) empieza por la línea **Personas**, con quien actúa en ella o recibe su
resultado, y aquí cada persona enlaza con sus especificaciones. Los dos lados tienen que coincidir:
`make test` falla si un enlace falta, sobra o lleva a algo que no existe.

Las que entran en el portal son los [Perfiles](glossary.md) de `backend/aip/security/access.py`, con el mismo
identificador, sus pantallas y sus usuarios de la demo; también se comprueba que coinciden. Las que trabajan
fuera del portal no tienen esas líneas. Un sénior hace también todo lo de su equipo: en su ficha está solo lo que añade.

| Persona | Qué viene a hacer |
| --- | --- |
| [Bróker](#broker) | Enviar solicitudes y partes, y contestar a lo que se le pide |
| [Suscripción](#underwriter) | Decidir las solicitudes y los Suplementos que las reglas no resuelven |
| [Suscripción sénior](#senior_underwriter) | Repartir, revisar la calidad y responder de las reglas de suscripción |
| [Tramitación de siniestros](#claims_handler) | Decidir los siniestros que esperan a una persona |
| [Siniestros sénior](#senior_claims) | Responder de las reglas de siniestros |
| [Finanzas](#finance) | Firmar pagos y aceptar cobros con diferencias |
| [Finanzas sénior](#senior_finance) | Responder de las reglas de pagos y primas |
| [Gobierno IA](#ai_governance) | Vigilar a los agentes, sus versiones y los límites de las personas |
| [Superusuario](#superuser) | Dar acceso y consultar sin decidir |
| [Operación de la plataforma](#operator) | Instalar, actualizar, medir y recuperar la plataforma |

## `broker`

**Bróker.** Trabaja en otra empresa y no entra en el portal.

- **Cómo trabaja:** envía por correo, SFTP o API, con uno o varios documentos, y contesta a los correos que recibe.
- **Qué necesita:** no repetir datos que ya mandó, recibir una sola petición con todo lo que falta, saber el precio antes de que se emita nada y poder usar su propia referencia.
- **Qué no puede hacer:** decidir nada. Los datos que contesta los confirma una persona antes de usarse. Sí acepta o rechaza su Oferta: sin su sí no hay póliza.
- **Especificaciones:** [Entrada del bróker](../openspec/specs/broker-intake/spec.md), [Lectura de documentos](../openspec/specs/document-reading/spec.md), [Suscripción](../openspec/specs/underwriting/spec.md), [Ramos](../openspec/specs/configurable-lines/spec.md), [Suplementos](../openspec/specs/endorsements/spec.md), [Renovaciones](../openspec/specs/renewals/spec.md), [Siniestros](../openspec/specs/claims/spec.md), [Interoperabilidad](../openspec/specs/interoperability/spec.md)

## `underwriter`

**Suscripción.** Lleva los Expedientes que el reparto le asigna.

- **Usuarios de la demo:** `ana.underwriter`
- **Pantallas:** `/underwriting`, `/renewals`, `/mails`, `/policies`, `/readings`, `/integrations`, `/team`, `/qa`, `/alerts`
- **Cómo trabaja:** compara el documento con lo leído, corrige o pide lo que falta, y aprueba o rechaza con un motivo.
- **Qué necesita:** ver por qué un Expediente espera a una persona y de qué página sale cada dato.
- **Qué no puede hacer:** decidir por encima de su Autorización, ni un Expediente de otro Responsable, ni ver siniestros o pagos.
- **Especificaciones:** [Entrada del bróker](../openspec/specs/broker-intake/spec.md), [Lectura de documentos](../openspec/specs/document-reading/spec.md), [Suscripción](../openspec/specs/underwriting/spec.md), [Ramos](../openspec/specs/configurable-lines/spec.md), [Suplementos](../openspec/specs/endorsements/spec.md), [Renovaciones](../openspec/specs/renewals/spec.md), [Historial de pólizas](../openspec/specs/policy-history/spec.md), [QA Sampling](../openspec/specs/qa-sampling/spec.md), [Privacidad](../openspec/specs/privacy/spec.md), [Alertas](../openspec/specs/alerting/spec.md), [Preguntas a un Expediente](../openspec/specs/case-questions/spec.md), [Aprender de las correcciones](../openspec/specs/correction-learning/spec.md), [Interoperabilidad](../openspec/specs/interoperability/spec.md)

## `senior_underwriter`

**Suscripción sénior.** Suscribe con límites más altos y cuida de la calidad del equipo.

- **Usuarios de la demo:** `carlos.qa`, `marta.senior`, `lucia.vida`
- **Pantallas:** `/dashboard`, `/underwriting`, `/renewals`, `/mails`, `/policies`, `/readings`, `/integrations`, `/team`, `/qa`, `/rules`, `/learning`, `/alerts`
- **Cómo trabaja:** empieza por el Resumen del área, reasigna Expedientes, revisa la muestra de QA Sampling, guarda casos raros, convierte las correcciones repetidas en propuestas y aprueba las reglas de los ramos y de los Suplementos.
- **Qué necesita:** ver de un vistazo qué se retrasa y por qué, y saber qué cambia una Versión de reglas antes de aprobarla.
- **Qué no puede hacer:** aprobar unas reglas que ha escrito, ni cambiar límites, ni actuar en un ramo sin Autorización.
- **Especificaciones:** [Resumen del área](../openspec/specs/area-dashboard/spec.md), [Suscripción](../openspec/specs/underwriting/spec.md), [Reglas de la Compañía](../openspec/specs/company-rules/spec.md), [Ramos](../openspec/specs/configurable-lines/spec.md), [Suplementos](../openspec/specs/endorsements/spec.md), [Renovaciones](../openspec/specs/renewals/spec.md), [QA Sampling](../openspec/specs/qa-sampling/spec.md), [Gobierno de agentes](../openspec/specs/agent-governance/spec.md), [Aprender de las correcciones](../openspec/specs/correction-learning/spec.md), [Interoperabilidad](../openspec/specs/interoperability/spec.md)

## `claims_handler`

**Tramitación de siniestros.** Atiende los partes que no se pagan solos.

- **Usuarios de la demo:** `laura.claims`, `hugo.claims`
- **Pantallas:** `/operations`, `/mails`, `/policies`, `/readings`, `/integrations`, `/team`, `/alerts`
- **Cómo trabaja:** revisa cobertura, Franquicia, Semáforo de fraude y facturas, y aprueba, rechaza o pide datos.
- **Qué necesita:** la póliza, su Historial y los documentos del siniestro en el mismo sitio.
- **Qué no puede hacer:** aprobar un importe mayor que su Autorización, firmar el pago ni ver solicitudes de suscripción.
- **Especificaciones:** [Entrada del bróker](../openspec/specs/broker-intake/spec.md), [Lectura de documentos](../openspec/specs/document-reading/spec.md), [Ramos](../openspec/specs/configurable-lines/spec.md), [Siniestros](../openspec/specs/claims/spec.md), [Historial de pólizas](../openspec/specs/policy-history/spec.md), [Gobierno de agentes](../openspec/specs/agent-governance/spec.md), [Privacidad](../openspec/specs/privacy/spec.md), [Alertas](../openspec/specs/alerting/spec.md), [Preguntas a un Expediente](../openspec/specs/case-questions/spec.md), [Aprender de las correcciones](../openspec/specs/correction-learning/spec.md), [Interoperabilidad](../openspec/specs/interoperability/spec.md)

## `senior_claims`

**Siniestros sénior.** Tramita como su equipo y responde de sus reglas.

- **Usuarios de la demo:** `rosa.claims`
- **Pantallas:** `/dashboard`, `/operations`, `/mails`, `/policies`, `/readings`, `/integrations`, `/team`, `/rules`, `/learning`, `/alerts`
- **Cómo trabaja:** empieza por el Resumen del área, y propone o aprueba los criterios de siniestros, los comunes y los de cada Ramo.
- **Qué necesita:** ver qué siniestros cambiarían de resultado con unas reglas nuevas.
- **Qué no puede hacer:** aprobar unas reglas que ha escrito ni las de otra área.
- **Especificaciones:** [Resumen del área](../openspec/specs/area-dashboard/spec.md), [Reglas de la Compañía](../openspec/specs/company-rules/spec.md), [Ramos](../openspec/specs/configurable-lines/spec.md), [Siniestros](../openspec/specs/claims/spec.md), [Aprender de las correcciones](../openspec/specs/correction-learning/spec.md), [Interoperabilidad](../openspec/specs/interoperability/spec.md)

## `finance`

**Finanzas.** Última persona antes de que salga dinero.

- **Usuarios de la demo:** `david.finance1`, `elena.finance2`, `sergio.finance3`
- **Pantallas:** `/operations`, `/mails`, `/policies`, `/readings`, `/integrations`, `/team`, `/alerts`
- **Cómo trabaja:** firma los pagos que no son automáticos, con 4 ojos, y resuelve los cobros que no cuadran.
- **Qué necesita:** ver qué control ha detenido un pago y quién ha firmado ya, y poder pausar los pagos al momento.
- **Qué no puede hacer:** firmar dos veces el mismo pago, ni uno mayor que su Autorización, ni aceptar un cobro sin fondos.
- **Especificaciones:** [Entrada del bróker](../openspec/specs/broker-intake/spec.md), [Lectura de documentos](../openspec/specs/document-reading/spec.md), [Pagos](../openspec/specs/payouts/spec.md), [Conciliación de primas](../openspec/specs/premiums/spec.md), [Historial de pólizas](../openspec/specs/policy-history/spec.md), [Gobierno de agentes](../openspec/specs/agent-governance/spec.md), [Privacidad](../openspec/specs/privacy/spec.md), [Alertas](../openspec/specs/alerting/spec.md), [Preguntas a un Expediente](../openspec/specs/case-questions/spec.md), [Aprender de las correcciones](../openspec/specs/correction-learning/spec.md), [Interoperabilidad](../openspec/specs/interoperability/spec.md)

## `senior_finance`

**Finanzas sénior.** Firma como su equipo y responde de sus reglas.

- **Usuarios de la demo:** `pablo.finance`
- **Pantallas:** `/dashboard`, `/operations`, `/mails`, `/policies`, `/readings`, `/integrations`, `/team`, `/rules`, `/learning`, `/alerts`
- **Cómo trabaja:** empieza por el Resumen del área, y propone o aprueba el límite de pago automático, el Tope diario y la tolerancia de los cobros.
- **Qué necesita:** saber con qué Versión de reglas se hizo cada pago.
- **Qué no puede hacer:** aprobar unas reglas que ha escrito ni quitar los controles fijos del producto.
- **Especificaciones:** [Resumen del área](../openspec/specs/area-dashboard/spec.md), [Reglas de la Compañía](../openspec/specs/company-rules/spec.md), [Pagos](../openspec/specs/payouts/spec.md), [Conciliación de primas](../openspec/specs/premiums/spec.md), [Aprender de las correcciones](../openspec/specs/correction-learning/spec.md), [Interoperabilidad](../openspec/specs/interoperability/spec.md)

## `ai_governance`

**Gobierno IA.** Responde de los agentes, no de los clientes.

- **Usuarios de la demo:** `admin.arch`, `nuria.gov`
- **Pantallas:** `/governance`, `/integrations`, `/team`, `/qa`, `/rules`, `/learning`, `/alerts`
- **Cómo trabaja:** evalúa y promociona versiones de agentes, aprueba a qué servicios de la compañía se llama, activa y libera el Kill Switch, fija límites y borra los datos de un cliente.
- **Qué necesita:** la traza de cada llamada al modelo, su coste y el resultado de cada evaluación.
- **Qué no puede hacer:** ver Expedientes, pólizas o pagos, aprobar otras reglas que las Herramientas y las Integraciones ni reactivar un agente que ha pausado.
- **Especificaciones:** [Lectura de documentos](../openspec/specs/document-reading/spec.md), [Suscripción](../openspec/specs/underwriting/spec.md), [Reglas de la Compañía](../openspec/specs/company-rules/spec.md), [Ramos](../openspec/specs/configurable-lines/spec.md), [QA Sampling](../openspec/specs/qa-sampling/spec.md), [Gobierno de agentes](../openspec/specs/agent-governance/spec.md), [Privacidad](../openspec/specs/privacy/spec.md), [Versiones de workflow](../openspec/specs/workflow-versions/spec.md), [Alertas](../openspec/specs/alerting/spec.md), [Observabilidad](../openspec/specs/observability/spec.md), [Preguntas a un Expediente](../openspec/specs/case-questions/spec.md), [Aprender de las correcciones](../openspec/specs/correction-learning/spec.md), [Interoperabilidad](../openspec/specs/interoperability/spec.md)

## `superuser`

**Superusuario.** Gestiona quién entra y con qué Perfil.

- **Usuarios de la demo:** `super.lectura`
- **Pantallas:** `/dashboard`, `/underwriting`, `/renewals`, `/operations`, `/mails`, `/policies`, `/readings`, `/governance`, `/integrations`, `/team`, `/qa`, `/rules`, `/learning`, `/alerts`, `/users`
- **Cómo trabaja:** añade, edita, borra y recupera usuarios, consulta cualquier pantalla y maneja el simulador.
- **Qué necesita:** que un cambio de Perfil valga desde la siguiente petición y que el rastro de quien se va se conserve.
- **Qué no puede hacer:** aprobar, corregir, configurar ni borrar nada más que usuarios.
- **Especificaciones:** [Resumen del área](../openspec/specs/area-dashboard/spec.md), [Historial de pólizas](../openspec/specs/policy-history/spec.md), [Privacidad](../openspec/specs/privacy/spec.md), [Observabilidad](../openspec/specs/observability/spec.md), [Preguntas a un Expediente](../openspec/specs/case-questions/spec.md), [Aprender de las correcciones](../openspec/specs/correction-learning/spec.md), [Interoperabilidad](../openspec/specs/interoperability/spec.md)

## `operator`

**Operación de la plataforma.** Trabaja con la terminal, no con el portal.

- **Cómo trabaja:** arranca y actualiza con `make up`, copia y recupera con `make backup` y `make restore`, y mide con `make load`.
- **Qué necesita:** actualizar sin romper los Expedientes abiertos y seguir una petición de un servicio a otro.
- **Qué no puede hacer:** restaurar sobre datos que ya existen ni cambiar el registro de auditoría.
- **Especificaciones:** [Entrada del bróker](../openspec/specs/broker-intake/spec.md), [Privacidad](../openspec/specs/privacy/spec.md), [Versiones de workflow](../openspec/specs/workflow-versions/spec.md), [Observabilidad](../openspec/specs/observability/spec.md), [Recuperación](../openspec/specs/recovery/spec.md), [Interoperabilidad](../openspec/specs/interoperability/spec.md)
