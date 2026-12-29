## ADDED Requirements

### Requirement: Correos sin asignar, según el rol

Un Correo sin asignar DEBE (SHALL) guardarse cifrado y verse solo si el rol ve alguno de sus Expedientes posibles o el tipo reconocido. Si
no hay ninguna pista, lo ven todos los roles que tramitan. Gobierno IA NO DEBE (SHALL NOT) verlos.

#### Scenario: Cada rol ve los suyos

- **GIVEN** correos con Expedientes posibles de áreas distintas
- **WHEN** suscripción, siniestros y Gobierno IA los piden
- **THEN** cada área recibe los suyos y Gobierno IA, un 403

Prueba: `backend/tests/test_mails.py::test_each_role_sees_its_mails`

#### Scenario: Expediente posible de otra área

- **GIVEN** un correo con Expedientes posibles de dos áreas
- **WHEN** lo abre alguien de una de ellas
- **THEN** ve los de su área y solo cuántos hay en la otra

Prueba: `backend/tests/test_mails.py::test_a_candidate_of_another_area_is_only_counted`

#### Scenario: Sin copias

- **GIVEN** un correo ya unido a un Expediente
- **WHEN** se consulta en la bandeja
- **THEN** su contenido solo está en el Expediente

Prueba: `backend/tests/test_mails.py::test_the_copy_is_erased_once_assigned`

#### Scenario: Derecho al olvido

- **GIVEN** un Correo sin asignar con el NIF de un cliente
- **WHEN** se guarda
- **THEN** su clave queda ligada a ese cliente y se destruye con las suyas

Prueba: `backend/tests/test_mails.py::test_the_key_follows_the_customer`
