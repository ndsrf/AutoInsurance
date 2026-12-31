## ADDED Requirements

### Requirement: Las coberturas que cambió el bróker conservan su precio

La Renovación DEBE (SHALL) calcular la prima con las coberturas que el bróker quitó o añadió en su Oferta, con los precios de las reglas de hoy.

#### Scenario: Una cobertura quitada

- **GIVEN** una póliza sin una cobertura que el bróker quitó
- **WHEN** se calcula su Renovación
- **THEN** la prima lleva el mismo descuento, y una póliza que nunca la tuvo paga lo de siempre

Prueba: `backend/tests/test_offer_changes.py::test_a_renewal_keeps_the_price_of_the_covers_it_has`

