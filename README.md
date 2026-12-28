# AutoInsurance

Demo completa de una plataforma de seguros con agentes de IA: suscripción, suplementos, siniestros con control
de fraude, pagos y conciliación de primas. Los procesos corren en Temporal, los sistemas externos son simulados
y todo funciona en tu máquina, sin claves ni configuración.

El principio que la ordena: **el modelo propone, el código determinista decide.**

## Arrancar

Necesitas Docker con una versión reciente de Compose v2.

```bash
docker compose up --build
```

O `make up`, que hace lo mismo en segundo plano y vuelve cuando todo está listo. La primera vez descarga
imágenes y tarda unos minutos. Después abre <http://localhost:3000>.

| Qué | Dirección | Acceso |
| --- | --- | --- |
| Portal | <http://localhost:3000> | Usuario en la cabecera, sin contraseña |
| Temporal UI | <http://localhost:8233> | Descifra con la sesión del portal |
| MinIO | <http://localhost:9001> | `aipadmin` / `aipadmin-dev-only` |
| Gateway, Swagger | <http://localhost:8000/docs> | Token de `POST /login` en Auth |
| Auth, Swagger | <http://localhost:8001/docs> | |
| Codec Server y KMS, Swagger | <http://localhost:8002/docs> | |
| PAS, Swagger | <http://localhost:8003/docs> | |
| APIs de evaluación, Swagger | <http://localhost:8004/docs> | |
| Motor de fraude, Swagger | <http://localhost:8005/docs> | |
| Banco y ERP, Swagger | <http://localhost:8006/docs> | |

## Recorrido de 5 minutos

Todo se hace en el portal. El panel **Simulador Demo**, a la derecha, hace de bróker, de firmante y de banco.

1. **Llega un correo.** Con Ana García, en «Correo de un bróker», deja `01_property_auto_aprobable.pdf` y pulsa
   **Enviar correo**. En la pestaña **Todos** aparece el expediente aprobado sin intervención, con la página y la cita de cada
   dato. En «Firma externa (PAS)», pulsa **Firmar**.
2. **Un correo falso.** Marca **Suplantado** y envíalo otra vez: se rechaza y no se crea ningún expediente. Desmárcalo.
3. **La IA duda.** Envía `02_property_baja_confianza.pdf`. En **Mi cola** verás la frase ambigua resaltada en el PDF y
   los tres motivos. Pulsa **Corregir datos**, cambia la cubierta a «Hormigón», guarda y **Aprobar**.
4. **Control de calidad.** Marca **Forzar muestra QA** y lanza «Property auto-aprobable». Cambia a Carlos Ruiz, abre
   **Inspección aleatoria**, inspecciona el caso y registra una discrepancia: pasa a candidata del Golden Dataset.
5. **Siniestros.** Con Laura Medina, en **Claims y Finanzas**, lanza los cuatro: «pago automático» acaba pagado,
   «fraudulento» va a SIU por factura duplicada, «póliza sin firmar» se rechaza y «pago a 4 ojos» espera a Finanzas.
6. **4 ojos.** Con David Soler, en **Pagos**, abre la orden y firma. No puede firmar dos veces: pulsa **Elena Prat** y
   firma la segunda. Antes de lanzar otro «pago automático», prueba **Perder la próxima respuesta**: el banco
   cobra una sola vez aunque se reintente.
7. **Primas.** En **Primas**, lanza «Prima en tránsito» y pulsa **Confirmar** en «Banco»: el proceso despierta y
   actualiza el PAS. «Prima con descuadre» queda en manos de Finanzas.
8. **Kill Switch.** Con Alex Molina, en **Gobierno IA**, pausa Property y lanza «Property auto-aprobable»: pasa a la
   cola humana sin llamar al agente. Reactívalo.
9. **Derecho al olvido.** En **Privacidad**, pulsa **Ver cifrado** en un caso y luego **Borrar datos** de ese cliente: el
   historial sigue ahí, pero nadie puede leerlo.

Desde cualquier expediente, «Ver el historial en Temporal» abre el proceso paso a paso.

## Probar desde la terminal, o con una IA

`./seguros` hace lo mismo sin navegador. Responde en JSON y sale con 0 si el resultado es el esperado, así que sirve
igual para una persona, un script o un agente de IA. Solo necesita Docker.

```bash
# Simular el correo de un bróker, con un PDF de ejemplo o con uno tuyo
./seguros remitentes
./seguros correo data/samples/01_property_auto_aprobable.pdf --de produccion@nortebrokers.example
./seguros correo data/samples/07_claim_fraudulento.pdf
./seguros correo data/samples/01_property_auto_aprobable.pdf --suplantado   # se rechaza

# Lanzar cualquier caso y seguirlo
./seguros escenarios
./seguros lanzar property_low_confidence --canal SFTP
./seguros cola
./seguros ver SOL-2026-8800
./seguros versiones      # qué versiones de workflow quedan con Expedientes abiertos

# Hacer de persona, de firmante y de banco
./seguros corregir SOL-2026-8800 cubierta=Hormigón
./seguros decidir SOL-2026-8800 aprobar --prima 14000 --motivo "Recargo por actividad"
./seguros pendiente
./seguros firmar POL-2026-8800
./seguros agente pausar property-uw-agent

# Comprobar los 17 casos contra su resultado esperado
./seguros verificar
```

Los PDF de ejemplo se crean en `data/samples` al arrancar. También puedes copiar uno en `data/sftp/BRK-ATLAS/`: el
vigilante lo recoge como si llegara por SFTP. Tus propios PDF deben parecerse a los de ejemplo mientras uses el
lector simulado. Si envías dos veces el mismo parte, el motor de fraude detecta la factura repetida.

Para una IA basta con pedírselo: [AGENTS.md](AGENTS.md) le explica las normas del proyecto y cómo usar el CLI.

## Controles

| Comando | Qué comprueba |
| --- | --- |
| `make check` | Todo lo que pasa CI: estilo, tests, evals, especificaciones y compilación del portal |
| `make test` | Reglas, 4 ojos, idempotencia, Kill Switch, cifrado y workflows sobre un servidor de Temporal real |
| `make eval` | Los 10 casos del Golden Dataset. Una aprobación indebida lo bloquea |
| `make gates` | Rompe diez reglas a propósito y exige que cada control lo detecte |
| `make demo` | Todos los flujos por API, sobre la plataforma arrancada |
| `make e2e` | El recorrido de arriba en un navegador, con capturas en `data/evidence` |

`make down` para la plataforma y `make reset` borra además sus datos.

## Funcionalidad nueva

El proyecto sigue los principios de [CalculatorApp](https://github.com/ndsrf/CalculatorApp). Cada funcionalidad tiene su
especificación en [openspec/specs](openspec/specs/) y cada escenario cita la prueba que lo demuestra. Para un cambio
nuevo, pide a tu agente que use la skill `grill-with-docs`: te entrevista, anota las respuestas en el glosario y las
decisiones, y deja una propuesta en `openspec/changes/`. El proceso completo está en [AGENTS.md](AGENTS.md).

## Cambiar un workflow con Expedientes abiertos

Cada Expediente conserva la versión de workflow con la que arrancó, así que `make up` actualiza una instalación sin
perder los que esperan a una persona o a unos fondos. No se puede volver a una imagen anterior a una versión mientras
queden Expedientes de esa versión abiertos. Ver [ADR 005](docs/adr/005-versiones-de-workflow.md).

## Usar un modelo real

Por defecto lee los documentos un motor determinista. Para usar un modelo:

```bash
MOCK_LLM=false ANTHROPIC_API_KEY=... docker compose up --build
```

`OPENAI_API_KEY` activa el proveedor de respaldo. Los datos personales se sustituyen por marcadores antes de cada
llamada. Este camino tiene tests con proveedores simulados, pero no se ha probado con claves reales.

## Cómo está hecho

```
backend/aip/workflows    procesos de Temporal        backend/aip/rules      reglas deterministas
backend/aip/activities   llamadas a sistemas         backend/aip/llm        agente de extracción
backend/aip/services     gateway y mocks             backend/aip/prompts    prompts versionados
frontend                 portal Next.js              openspec, docs         especificación y decisiones
scripts, e2e             CLI, demo y navegador       data                   PDF, SFTP y capturas
```

- [Mapa de funcionalidades](docs/feature-map.md), [glosario](docs/glossary.md) y [decisiones](docs/adr/)
- [Límites de seguridad](docs/security-boundaries.md)
- [Lo que la demo no hace](docs/non-goals.md): Kubernetes, mTLS, OpenTelemetry, y banco, PAS, firma y correo reales.
  Las cifras históricas del panel de calidad son ficticias.
- [Plan de implementación](IMPLEMENTATION_PLAN.md)

Es una demo: no la expongas a internet. Los puertos solo escuchan en `127.0.0.1` y las credenciales son de desarrollo.
