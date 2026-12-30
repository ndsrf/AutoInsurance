## ADDED Requirements

### Requirement: El borrado alcanza a las copias de Langfuse

Antes de destruir las claves de un cliente, el sistema DEBE (SHALL) pedir a Langfuse que borre las copias de sus Expedientes. Si las hay y Langfuse no responde, DEBE (SHALL) rechazar el borrado sin destruir nada.

#### Scenario: Langfuse no responde

- **GIVEN** un cliente con copias y un Langfuse caído
- **WHEN** Gobierno IA pide el borrado
- **THEN** se rechaza, la clave sigue viva y se puede repetir

Prueba: `backend/tests/test_langfuse.py::test_erasing_a_customer_also_deletes_the_copies`

#### Scenario: Langfuse apagado después de usarlo

- **GIVEN** un Expediente con copias y la plataforma arrancada sin Langfuse
- **WHEN** se pide el borrado
- **THEN** no se dan por borradas

Prueba: `backend/tests/test_langfuse.py::test_copies_that_exist_block_the_erasure_even_when_langfuse_is_off`
