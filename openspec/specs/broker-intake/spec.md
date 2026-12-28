# Especificación: Entrada de solicitudes del bróker

## Purpose

Recibir los envíos de los brókeres por correo, SFTP, API de documentos y API JSON, rechazar los que no superan los controles y abrir un Expediente por cada uno aceptado.

## Requirements

### Requirement: Cuatro canales

El sistema DEBE (SHALL) aceptar envíos por correo, SFTP, API de documentos y API JSON y abrir un Expediente por cada envío aceptado.

#### Scenario: Un envío por cada canal

- **GIVEN** la plataforma arrancada
- **WHEN** se lanzan solicitudes por correo, SFTP, API JSON y API de documentos
- **THEN** cada una abre un Expediente que avanza hasta su estado

Prueba: `scripts/run_demo.py`

### Requirement: Correo autenticado y de un bróker registrado

La entrada de correo DEBE (SHALL) rechazar con 403 los mensajes que no superen SPF, DKIM y DMARC y los de un dominio que no pertenezca a un bróker registrado.

#### Scenario: Falta DMARC

- **GIVEN** un correo con SPF y DKIM correctos y sin DMARC
- **WHEN** llega a `/ingest/email`
- **THEN** se responde 403 y el motivo nombra DMARC

Prueba: `scripts/run_demo.py`

#### Scenario: Remitente desconocido

- **GIVEN** un correo autenticado de un dominio no registrado
- **WHEN** llega a `/ingest/email`
- **THEN** se responde 403

Prueba: `scripts/run_demo.py`

### Requirement: Adjuntos inspeccionados

El sistema DEBE (SHALL) rechazar los adjuntos que no sean un PDF legible o que contengan la firma de prueba del antivirus (EICAR).

#### Scenario: Adjunto inválido

- **GIVEN** un fichero que no es PDF, un PDF roto o uno con la cadena EICAR
- **WHEN** se inspecciona
- **THEN** se rechaza como documento no válido

Prueba: `backend/tests/test_agent.py::test_document_inspection`

#### Scenario: PDF dañado por la API

- **GIVEN** un PDF dañado
- **WHEN** se envía a `/ingest/documents`
- **THEN** se responde 422

Prueba: `scripts/run_demo.py`

### Requirement: Reenvíos sin duplicar

Un envío repetido con la misma Clave de idempotencia DEBE (SHALL) devolver el Expediente ya creado.

#### Scenario: Misma cabecera dos veces

- **GIVEN** un envío JSON de Life con `Idempotency-Key`
- **WHEN** se envía dos veces
- **THEN** las dos respuestas tienen el mismo identificador de Expediente

Prueba: `scripts/run_demo.py`

### Requirement: Entrada estructurada sin IA

Un envío por la API JSON DEBE (SHALL) procesarse sin llamar al Agente de extracción.

#### Scenario: Life por JSON

- **GIVEN** una solicitud de Life aprobable enviada como JSON
- **WHEN** se procesa
- **THEN** llega a `PENDING_SIGNATURE` sin ninguna llamada al modelo

Prueba: `scripts/run_demo.py`
