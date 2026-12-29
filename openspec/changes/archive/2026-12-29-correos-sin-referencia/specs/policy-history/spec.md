## ADDED Requirements

### Requirement: Referencia externa e interna de la póliza

Al emitir una póliza, el PAS DEBE (SHALL) asignarle una Referencia interna única, además de la externa (`POL-…`). La interna DEBE (SHALL)
verse en Pólizas y NO DEBE (SHALL NOT) salir en los avisos al bróker ni al cliente.

#### Scenario: Póliza recién emitida

- **GIVEN** una solicitud aprobada
- **WHEN** el PAS emite la póliza
- **THEN** la póliza tiene las dos referencias y el aviso al bróker solo lleva la externa

Prueba: `scripts/run_demo.py`

#### Scenario: En la pantalla

- **GIVEN** la pantalla Pólizas
- **WHEN** se abre una póliza
- **THEN** aparecen la referencia externa y la interna del PAS

Prueba: `e2e/portal.mjs`
