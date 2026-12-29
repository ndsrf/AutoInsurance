# Tareas

## 1. Referencia

- [ ] 1.1 Añadir a `scripts/load.py` el recuento de lecturas repetidas y el fallo por lecturas agotadas
- [ ] 1.2 Medir con `make load` antes del cambio, con una y varias copias de los workers

## 2. Cambio

- [ ] 2.1 Test que recoge una lectura y no la contesta; debe fallar sin el cambio
- [ ] 2.2 Señal de vida cada 5 segundos en `extract_document`, que termina con la lectura
- [ ] 2.3 `heartbeat_timeout` de 30 segundos solo para `extract_document`, con el plazo de 200 y los tres intentos
- [ ] 2.4 `max_heartbeat_throttle_interval` de 5 segundos en `worker-llm`

## 3. Pruebas y ajuste

- [ ] 3.1 Tests del resto de escenarios, con tiempos cortos para no alargar `make test`
- [ ] 3.2 Comprobar que los historiales grabados se repiten sin divergencias
- [ ] 3.3 Repetir `make load` en las condiciones de 1.2 y ajustar el aviso si se repiten lecturas que iban bien

## 4. Documentación

- [ ] 4.1 `docs/manual.md`: sustituir «Reintentos lentos» por el comportamiento y las cifras medidas
- [ ] 4.2 Glosario: término «Señal de vida»
- [ ] 4.3 Archivar el cambio, que añade el requisito a `agent-governance`
