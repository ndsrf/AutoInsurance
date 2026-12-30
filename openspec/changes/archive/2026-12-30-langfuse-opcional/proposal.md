# Langfuse como visor opcional

## Why

Javier preguntó si merecía la pena integrar Langfuse. Se le propuso usarlo solo para ver las llamadas a la IA y comparar modelos, y pidió meterlo para poder enseñarlo en la demo, con una captura en el README.

## What Changes

- `make langfuse` lo arranca en local y envía una copia redactada de cada llamada de un Expediente.
- `make comparar` ejecuta el Golden Dataset de lectura con varios modelos y sube el resultado.
- El Crypto-shredding y un plazo de 30 días alcanzan a esas copias.

## Fuera de alcance

Gestionar en Langfuse los prompts o el Golden Dataset, entrar con los usuarios del portal y medir costes de un modelo real.

## Supuestos sin confirmar

1. El texto de las llamadas con datos de salud no se copia, tampoco en la demo.
2. Las copias duran 30 días.
3. Sin Langfuse encendido no se puede borrar a un cliente que tenga copias.

## Impact

`langfuse.py`, `langfuse_setup.py`, `langfuse_compare.py`, `worker-llm`, gateway, archivador, una columna en `llm_calls`, Compose y documentación. Sin cambios en workflows, reglas ni evals.
