# Especificación: Recuperación

**Personas:** [Operación de la plataforma](../../../docs/personas.md#operator)

## Purpose

Volver a tener la plataforma después de perder sus datos.

## Requirements

### Requirement: Copia y restauración

El sistema DEBE (SHALL) copiar juntos los datos y las claves, comprobar la integridad al restaurar y negarse a escribir sobre datos existentes.

#### Scenario: Restaurar sobre datos

- **GIVEN** volúmenes que ya existen
- **WHEN** se intenta restaurar
- **THEN** se rechaza sin escribir

Prueba: `backend/tests/test_controls.py::test_restore_refuses_to_write_over_existing_data`
