## ADDED Requirements

### Requirement: Muchos envíos a la vez

El sistema DEBE (SHALL) aceptar más envíos simultáneos que conexiones tiene el gateway, haciendo esperar a los que no
caben, y procesarlos con cualquier número de copias de los workers sin repetir pagos ni archivos.

#### Scenario: Más envíos que conexiones

- **GIVEN** el triple de envíos con clave que conexiones en el pool
- **WHEN** llegan a la vez
- **THEN** todos se aceptan y los que están en curso nunca ocupan más de la mitad del pool

Prueba: `backend/tests/test_scaling.py::test_many_submissions_leave_connections_free`

#### Scenario: Conexiones por proceso

- **GIVEN** un proceso con `DB_POOL_SIZE` conexiones
- **WHEN** necesita más
- **THEN** espera a que se libere una, sin abrir conexiones de más

Prueba: `backend/tests/test_scaling.py::test_each_process_has_a_fixed_number_of_connections`

#### Scenario: Varios PDF a la vez

- **GIVEN** muchos PDF y varios hilos en un mismo proceso
- **WHEN** se inspeccionan y se leen a la vez
- **THEN** se leen todos y el proceso sigue en pie

Prueba: `backend/tests/test_scaling.py::test_concurrent_pdf_reads_do_not_crash_the_process`

#### Scenario: Carga con varias copias

- **GIVEN** la plataforma arrancada, con una o varias copias de los workers
- **WHEN** entran cien Expedientes seguidos
- **THEN** todos terminan, se respeta el Tope diario y cada siniestro y cada historial se paga o archiva una sola vez

Prueba: `scripts/load.py`
