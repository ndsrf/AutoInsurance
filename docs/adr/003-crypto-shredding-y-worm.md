# ADR 003: Crypto-shredding y WORM

## Estado

Aceptada.

## Contexto

La auditoría pide un archivo que no se pueda alterar. El derecho de supresión pide que los datos de un cliente dejen de ser legibles. Un archivo inmutable no se puede borrar.

## Decisión

Cada Expediente tiene su clave AES-256. Con ella se cifran los payloads de Temporal y sus documentos. El KMS asocia la clave a un seudónimo del NIF del cliente. El historial se archiva en `audit-worm` tal como está, cifrado, con Object Lock COMPLIANCE. Borrar un cliente destruye sus claves y limpia las vistas del portal.

## Consecuencias

- El archivo sigue intacto y su contenido cifrado queda ilegible.
- No es un borrado completo: el PAS conserva el contrato, y quedan en claro los registros del banco, los avisos, la auditoría, los search attributes y los campos `audit` y `llm_calls` que acompañan al historial archivado.
- Un Expediente sin nombre y NIF reconocidos no queda asociado a ningún cliente y el borrado no lo alcanza.
- Perder la clave maestra del KMS equivale a perder todos los datos cifrados.
