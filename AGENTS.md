# Normas de trabajo para agentes

Valen para cualquier agente de programación y para cualquier persona. Siguen los principios de
[CalculatorApp](https://github.com/ndsrf/CalculatorApp), adaptados a esta plataforma.

## 1. Lee antes de cambiar

1. [docs/feature-map.md](docs/feature-map.md): cada funcionalidad con su especificación, pantalla, workflow, código y escenarios.
2. [docs/personas.md](docs/personas.md): para quién es cada funcionalidad, con enlaces a sus especificaciones, y [docs/glossary.md](docs/glossary.md): los términos que se usan y los sinónimos prohibidos.
3. [docs/non-goals.md](docs/non-goals.md) y [docs/security-boundaries.md](docs/security-boundaries.md).
4. La especificación afectada en [openspec/specs/](openspec/specs/) y las decisiones de [docs/adr/](docs/adr/).

## 2. Comandos

| Para | Comando |
| --- | --- |
| Arrancar todo | `make up` |
| Pasar todos los controles, los mismos que CI | `make check` |
| Solo una parte | `make lint`, `make test`, `make eval`, `make spec`, `make portal` |
| Comprobar que los controles fallan cuando deben | `make gates` |
| Recorrer todos los flujos por API | `make demo` |
| Medir con 100 Expedientes a la vez | `make load` |
| Recorrer el guion en un navegador, con capturas | `make e2e` |
| Rehacer las imágenes del README y del manual, tras `make reset` y `make up` | `make capturas` |
| Dibujar los diagramas de `docs/diagramas` | `make diagramas` |
| Arrancar Ollama y descargar un modelo local | `make ollama MODEL=<modelo>` |
| Arrancar Langfuse y enviarle una copia de las llamadas a la IA | `make langfuse` |
| Comparar modelos en Langfuse | `make comparar MODELOS="perfecto inventor"` |
| Grabar historiales tras añadir una versión de workflow | `make histories` |
| Buscar vulnerabilidades en dependencias | `make audit` |
| Copiar los datos y las claves, y recuperarlos | `make backup`, `make restore DIR=<copia>` |
| Empezar de cero | `make reset` y `make up` |

## 3. Mira lo que has construido

`./seguros` maneja la plataforma arrancada y responde en JSON. Sale con 0 si todo va bien, con 1 si la
plataforma rechaza la operación o el resultado no es el esperado, y con 2 si el comando está mal escrito.

```bash
./seguros verificar                      # los 40 escenarios contra su estado esperado
./seguros lanzar property_low_confidence # un caso, con motivos, citas y eventos
./seguros correo data/samples/06_claim_normal.pdf --de produccion@nortebrokers.example
./seguros correo data/samples/19_life_con_cuestionario.pdf data/samples/19b_cuestionario_medico.pdf   # varios documentos
./seguros correo --ejemplo PROPERTY           # una solicitud escrita en el correo, sin PDF
./seguros leer data/samples/12_claim_otro_formato.pdf   # qué se entiende de un PDF, sin abrir nada
./seguros cola                           # lo que espera a una persona, y a quién
./seguros equipo                         # límites por área, carga y disponibilidad
./seguros resumen siniestros --dias 7    # lo que ve el sénior de un área: pendientes, plazos, motivos y equipo
./seguros renovaciones                   # pólizas que vencen, con sus siniestros, su prima y la propuesta; con --buscar, busca ahora
./seguros usuarios                       # quién puede entrar, con su perfil; también crear, editar, borrar y recuperar
./seguros reasignar SOL-2026-8800 --motivo "Vacaciones"   # a quien tenga menos carga
./seguros decidir SOL-2026-8800 aprobar --como ana.underwriter   # sin --como, su Responsable
./seguros responder SOL-2026-8800 --texto "Fumador: No"   # contesta como bróker a una petición
./seguros responder SOL-2026-8800 --texto "Aceptamos la oferta 1"   # o a su oferta; sin su sí no se emite la póliza
./seguros oferta SOL-2026-8800 aceptada --motivo "Por teléfono"     # también rechazada, o retirar
./seguros correos                        # correos sin asignar, con el motivo y los expedientes posibles
./seguros asignar-correo MAIL-101 --a SOL-2026-8800   # o --nuevo LIFE, o --descartar "Motivo"
./seguros ver-correo MAIL-102            # sus documentos y el reparto propuesto si trae varias solicitudes
./seguros asignar-correo MAIL-102 --repartir --como laura.claims   # confirma lo suyo, o SOL-2026-8800=1 LIFE=0,2
./seguros ver SOL-2026-8800
./seguros preguntar SOL-2026-8800 "¿Qué falta?"   # contesta con la cita de cada frase y no decide
./seguros corregir SOL-2026-8800 suma_asegurada=640000 --motivo leyo-mal   # solo ese motivo sirve para aprender
./seguros aprendizaje                    # fallos repetidos; también agrupar, proponer, evaluar, aprobar, quitar y descartar
./seguros historial POL-2026-1001        # pasos automáticos, de personas y de terceros
./seguros reglas ver                     # versiones de las reglas; con una, sus ficheros. También comparar, evaluar, aprobar y volver
./seguros reglas comprobar companias/compania-b   # si unos ficheros están bien escritos, sin guardar nada
./seguros herramientas ver                # servicios de la Compañía que consultan sus ramos
./seguros herramientas comprobar herramientas/catastro   # si el fichero y el servicio cumplen; con --url, el que tienes en tu máquina
./seguros eiac ejecutar                   # saca los lotes EIAC pendientes; también lotes y ver
./seguros cdr POL-2026-1001              # una póliza o un expediente en CDR; con --validar, si un JSON lo cumple
./seguros integraciones ver               # traductores HTTP y sus últimos envíos; también anadir, enviar y reintentar
./seguros integraciones comprobar integraciones/ejemplo_broker   # el fichero y el servicio, contra el CDR; con --url, el de tu máquina
./seguros reglas leer ciber solicitud.pdf v2   # qué se lee de un PDF con esa versión, y qué se leía antes
./seguros guardar-caso SOL-2026-8800 --titulo "Cubierta dudosa" --decision HUMAN_REVIEW  # vista previa anonimizada
./seguros guardar-caso SOL-2026-8800 --titulo "Cuestionario en inglés" --tipo MEDICAL --documento 1   # qué era de verdad un documento
./seguros modelos                        # qué modelo usa cada agente. Con MODEL_PLAYGROUND=true: probar, parar y evaluar otro
./seguros versiones                      # versiones de workflow y Expedientes abiertos en cada una
```

«Compila» no es «funciona». Antes de dar por hecho un cambio de comportamiento, enséñalo con `./seguros` y,
si toca una pantalla, con las capturas de `make e2e` en `data/evidence`.

## 4. Funcionalidad nueva

1. **Aclara.** Usa la skill `.agents/skills/grill-with-docs/SKILL.md`: entrevista a quien lo pide y anota las
   respuestas en el glosario, en un ADR o en la propuesta.
2. **Propón.** Crea `openspec/changes/<id>/` con `proposal.md`, `tasks.md` y los deltas en
   `specs/<funcionalidad>/spec.md`. Si la funcionalidad no está en el mapa, una persona aprueba antes su sección.
   `make spec` valida el formato.
   Una especificación nueva lleva antes de `## Purpose` su línea **Personas**, y cada persona enlaza con ella en `docs/personas.md`: `make test` comprueba los dos sentidos.
3. **Implementa** en pasos pequeños, con la prueba que cada escenario cita.
4. **Revisa** con `.agents/skills/code-review/SKILL.md`: normas y especificación por separado.
5. **Archiva** con `npx @fission-ai/openspec@2.4.2 archive <id>`, que lleva los deltas a la especificación viva.

Las skills son copias literales de `mattpocock/skills`, fijadas en `skills-lock.json`. No las edites. Donde hablan
de `GLOSSARY.md` usa `docs/glossary.md`, y numera los ADR con tres cifras en `docs/adr/`. Lanzan subagentes:
úsalas cuando la persona lo pida.

**Hecho** significa que `make check` pasa, que la especificación describe el comportamiento nuevo, que el PR
trae evidencia y que nada de lo que promete el README ha dejado de ser cierto.

## 5. Reglas del dominio

- **El modelo propone; el código determinista decide.** Ninguna decisión, importe o pago sale de un modelo.
  Todo dato extraído lleva página y cita, y el código comprueba que la cita existe y contiene el valor.
- **Quien decide necesita rol y Autorización en el área.** La comprueban la API y el workflow, y se vuelve a leer en cada acción
  ([ADR 007](docs/adr/007-reparto-y-autorizaciones.md)). `./seguros decidir` actúa por defecto como el Responsable.
- **Las reglas son funciones puras** en `backend/aip/rules/`. Los workflows no hacen E/S: eso va en activities.
- **Un agente elige Consultas, no conclusiones.** Una fuente nueva se añade a `backend/aip/lookups.py` y a la `tool_allowlist` de
  una versión nueva. Lo que se concluye está en `backend/aip/rules/research.py`: si falta un requisito, decide una persona ([ADR 011](docs/adr/011-investigacion-con-lista-cerrada.md)).
- **Los controles de dinero viven en el workflow y en el banco,** no en la pantalla: 4 ojos, tope diario,
  Kill Switch y Clave de idempotencia.
- **Cambiar el comportamiento de un workflow** es añadir una versión en `backend/aip/workflow_versions.py` y ramificar
  con `self.version`; la rama anterior se queda. Después `make histories` graba la versión nueva ([ADR 005](docs/adr/005-versiones-de-workflow.md)).
  Si cambia un paso o la configuración que usa, actualiza su diagrama en `docs/diagramas/*.mmd` y ejecuta `make diagramas`.
- **Las reglas de una Compañía son datos,** no código: criterios, fórmula, límites y Campos propios. Se cambian con una Versión de reglas nueva,
  desde `/rules` o con `./seguros reglas`. No pongas en `backend/` nada que sea de una sola Compañía ([ADR 014](docs/adr/014-reglas-por-compania.md)).
- **Un ramo es una carpeta `ramos/<id>/`,** no un workflow, también Property y Life. Lo que valga para todos va en `backend/aip/rulebook.py` y `backend/aip/rules/`; nada pregunta
  por un ramo concreto. Una fuente externa nueva del producto va en `LINE_LOOKUPS` y `LOOKUP_FACTS` ([ADR 015](docs/adr/015-ramos-configurables.md) y [016](docs/adr/016-property-y-life-son-ramos.md)).
- **Un sistema de un cliente se conecta con una Herramienta,** no con código: un servicio suyo y un fichero. Cómo se hace está en
  [herramientas/AGENTS.md](herramientas/AGENTS.md). Un fallo suyo lo ve siempre una persona ([ADR 029](docs/adr/029-herramientas-de-la-compania.md)).
- **El núcleo no conoce ningún formato ajeno.** Se traduce al CDR en `backend/aip/interop/adapters/cdr.py`, y de ahí sale lo demás. Un hecho nuevo que interese fuera es un evento en `backend/aip/interop/canonical/events.py`, anotado
  en `backend/aip/interop/outbox.py` y nunca desde un workflow. El formato de un bróker es una Integración: [integraciones/AGENTS.md](integraciones/AGENTS.md) ([ADR 030](docs/adr/030-interoperabilidad.md)).
- **Los controles que ningún paquete quita** están en `backend/aip/rules/company.py`. Un dato o una operación nuevos para las reglas van en
  `backend/aip/rulebook.py` y `backend/aip/rules/engine.py`, con su caso en `companias/`. `backend/aip/products.py` y
  `backend/aip/rulebook_v1.py` no se editan: son de los Expedientes y las reglas antiguos.
- **Un dato que falta se pide al bróker o lo escribe una persona.** Ninguna regla lo sustituye por un valor supuesto.
  No se pide lo que el documento ya dice: lo busca la Comprobación (`backend/aip/llm/check.py`).
- **Una pantalla o una consulta nueva** necesita su fila en `backend/aip/security/access.py`: ahí se decide qué ve cada rol. Las operaciones que
  cambian algo exigen su rol con `require`, y el superusuario queda fuera: solo cambia
  usuarios ([ADR 012](docs/adr/012-gestion-de-usuarios.md)). Un perfil nuevo se añade a `PROFILES`, en ese mismo fichero.
- **Un formato de PDF nuevo** se añade a `backend/aip/documents/formats.py` junto a los que hay, con un caso en
  `backend/tests/test_reading.py`. Ante cualquier duda devuelve diferencias, nunca un dato probable.
- **La Clasificación dice qué es un documento,** no de quién es ni qué se hace con él. Lo que se acepta está en `backend/aip/rules/sorting.py`. Sin IA
  lo dice una persona ([ADR 013](docs/adr/013-clasificacion-con-ia.md)).
- **Lo que escribe una persona lo entiende un agente,** no una expresión regular ni una lista de palabras. El código se queda con lo que tiene estructura: Formatos conocidos, NIF, IBAN,
  referencias y YAML. Los patrones de `backend/aip/llm/mock_language.py` son solo la IA simulada: nada los usa con un modelo real.
- **Las palabras de las reglas las entiende el Encaje** (`backend/aip/llm/matching.py`). El código compara su respuesta con lo escrito en `backend/aip/rules/fitting.py`, y si cambia algo decide una persona
  ([ADR 021](docs/adr/021-encaje-en-las-reglas.md)). Una regla nueva que mire un texto libre usa `fitting.says`, nunca `in`.
- **Una póliza nueva se emite con lo que dice la última Oferta aceptada,** sin volver a calcular nada. Qué se hace con cada respuesta está en `backend/aip/rules/offers.py`; ante la duda, una persona. Otro proceso
  que necesite un sí del bróker hereda de `OfferWorkflow` ([ADR 023](docs/adr/023-oferta-antes-de-emitir.md)).
- **Vencimiento, pago, impuestos y personas son datos del contrato,** iguales en todos los ramos: se leen con `contract_specs`, los revisa `backend/aip/rules/contract.py` y los recibos salen de
  `backend/aip/rules/billing.py`. `premium` es siempre la prima neta de un año ([ADR 027](docs/adr/027-datos-del-contrato.md)).
- **Lo que el bróker puede cambiar en una Oferta sin una persona** es la lista `cambios_del_broker` de cada Ramo. Se compara y se aplica en `backend/aip/rules/changes.py`, y las reglas vuelven a decidir
  con el cambio hecho ([ADR 028](docs/adr/028-cambios-sencillos-en-la-oferta.md)). Un tipo de cambio nuevo se añade ahí, en `OFFER_SCHEMA` y en el prompt.
- **Preguntas solo sabe lo que escribe `backend/aip/dossier.py`** y lo que hay en los documentos. Un dato nuevo del Expediente que interese a quien decide se añade ahí, como una frase que se pueda citar
  ([ADR 025](docs/adr/025-preguntar-al-expediente.md)).
- **Aprendizaje propone y no aplica.** Lo que enseña una corrección y cuándo hay bastantes está en `backend/aip/rules/learning.py`. Las correcciones que examinan un cambio no se enseñan nunca al agente que lo propone
  ([ADR 026](docs/adr/026-aprender-de-las-correcciones.md)).
- **Una acción nueva con IA es un agente nuevo** en `backend/aip/registry.py`, con su prompt, su Kill Switch y su Golden Dataset en `backend/aip/evals/`. Así cada Compañía elige su modelo
  por separado ([ADR 020](docs/adr/020-el-lenguaje-lo-entiende-la-ia.md)).
- **Cómo se lee un campo concreto** va en sus Indicaciones de lectura, en las reglas de la Compañía. El prompt es para lo que vale en todos los ramos
  ([ADR 017](docs/adr/017-indicaciones-de-lectura.md)).
- **Un modelo simulado nuevo** va en `backend/aip/llm/mock_models.py`. Lo que se compara para aprobar algo usa `active_agent_config`, nunca `load_agent_config`, que puede
  devolver un modelo en pruebas ([ADR 019](docs/adr/019-modelos-de-prueba-y-locales.md)).
- **Cambiar un prompt** en `backend/aip/prompts/` sube su `version`. Después ejecuta `python -m aip.prompts` en
  `backend/`. Una base de datos ya sembrada conserva la versión anterior hasta `make reset` o hasta que se
  promocione un borrador.
- **La lectura tiene dos pasos,** Ingesta e Interpretación ([ADR 008](docs/adr/008-lectura-en-dos-pasos.md)), con Privacidad antes y la Comprobación después. Cada uno tiene sus versiones.
  Un documento que se lea mal se añade a `backend/aip/evals/reading_dataset/` con datos ficticios, si una persona lo autoriza.
- **Una discrepancia de QA se convierte en prueba.** `./seguros cosechar <expediente>` escribe el borrador del
  caso, sin datos personales. Una persona confirma el resultado esperado y lo añade al Golden Dataset.
- **Un caso guardado lo revisa una persona.** `./seguros guardar-caso` sin `--visto` solo enseña el texto anonimizado. Un
  agente no pasa la huella por su cuenta: la da quien ha leído el texto.

## 6. No rebajes los controles

- No borres ni saltes pruebas, no relajes umbrales de evaluación y no silencies reglas para ponerlo en verde.
  Si un control parece equivocado, para y explica por qué.
- Los evals, los tests de arquitectura y documentación, las skills y CI solo cambian si una persona lo autoriza.
  `.agents/hooks/pre-tool-guard.sh` bloquea esas ediciones salvo con `ALLOW_HARNESS_EDIT=1`. Conéctalo al evento
  previo a editar de tu herramienta. En Claude Code, en `.claude/settings.json`:

  ```json
  {"hooks": {"PreToolUse": [{"matcher": "Edit|Write", "hooks": [
    {"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.agents/hooks/pre-tool-guard.sh"}]}]}}
  ```

  Es un aviso, no un muro: un agente con acceso a la terminal puede esquivarlo. Lo que obliga de verdad es CI
  junto con la revisión de CODEOWNERS y la protección de rama.
- Nunca subas secretos. Las claves de proveedores van en variables de entorno o en un `.env` local ignorado.
- Comenta solo lo que el código no puede decir por sí mismo.
