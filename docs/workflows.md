# Qué hace cada workflow

Los pasos de cada proceso, en el orden en que los hace el código de `backend/aip/workflows`, y qué configuración entra en cada uno.
Es lo que hace un Expediente nuevo; los abiertos siguen con [su versión](adr/005-versiones-de-workflow.md).

- [De dónde sale la configuración](#de-dónde-sale-la-configuración)
- Pasos comunes: [leer un documento](#leer-un-documento) y [esperar a una persona](#esperar-a-una-persona)
- [Suscripción](#suscripción), [Suplementos](#suplementos), [Siniestros](#siniestros), [Pagos](#pagos) y [Primas](#primas)

En azul, código; en morado, pasos que pueden usar IA; en amarillo, personas. Las flechas de puntos son la configuración:
en **verde**, la que se fija y no cambia aunque después se apruebe otra versión; en **rosa**, la que se lee en ese momento. En azul y redondeado, un sistema externo.
Bajo cada paso está el nombre de su función.

## De dónde sale la configuración

| Configuración | Qué decide | Quién la cambia | Cuándo se lee |
| --- | --- | --- | --- |
| **Reglas de la compañía**, en `companias/<compañía>/` | Campos, consultas, precios, criterios, límites automáticos y coberturas | Los sénior de cada área, en **Reglas** | Al empezar. Un sénior de suscripción o de siniestros puede pasar un Expediente abierto a las de hoy |
| **Agentes** | Modelo, prompt, confianza mínima, plazos y presupuesto de tokens | Gobierno IA, con evaluación y otra persona que lo promociona | Al empezar. Encaje e Investigación, la primera vez que hacen falta |
| **Límites de cada persona** | Hasta qué importe aprueba en cada área | Gobierno IA, en **Equipo** | Al asignar y en cada decisión |
| **Kill Switch** | Si un agente puede actuar solo | Gobierno IA. También pausan suscripción sénior, siniestros y Finanzas, cada uno los de su área | Antes de cada llamada a la IA y de resolver algo solo |

Los ficheros de reglas son la forma de guardarlas y exportarlas. La plataforma usa la versión aprobada, que está en la base de datos.
Los controles que ninguna compañía puede quitar, como las dos firmas de un pago o el fraude en rojo, están en el código.

## Leer un documento

Lo usan todos menos Pagos. Si no se leyó con un formato conocido, una persona confirma los datos.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34}}}%%
flowchart TB
  doc["Un documento"] --> q{"¿Formato<br/>conocido?<br/>classify_format"}
  q -- No --> a["Privacidad<br/>ocultar datos personales"]
  c1(["Agente de Privacidad<br/>modelo y prompt"]) -.-> a
  c1 ~~~ c2(["Agente de Ingesta<br/>modelo y prompt<br/>+ campos.yaml"]) -.-> b["Ingesta<br/>localizar el fragmento<br/>de cada dato"]
  c2 ~~~ c3(["Agente del trámite<br/>modelo y prompt<br/>+ campos.yaml"]) -.-> c["Interpretación<br/>qué vale cada dato"]
  c3 ~~~ c4(["Agente de Comprobación<br/>modelo y prompt"]) -.-> d["Comprobación<br/>si la cita dice ese valor"]
  a --> b --> c --> d --> e["El código busca la cita<br/>en la página<br/>verify"]
  e --> z["Datos con página y cita"]
  q -- "Sí, sin IA" --> z
  classDef ia fill:#ede9fe,stroke:#7c3aed,color:#1f1147
  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef cfg fill:#dcfce7,stroke:#15803d,color:#0b2e17,stroke-dasharray:4 3
  class a,b,c,d ia
  class doc,q,e,z cod
  class c1,c2,c3,c4 cfg
```

El Kill Switch se mira antes de leer y antes de cada llamada a la IA, y el presupuesto de tokens, en cada llamada.
Los plazos, los reintentos y qué pasa si falla la IA están en el [manual](manual.md#varios-agentes-cada-uno-a-su-ritmo).
`campos.yaml` es de los ramos; los campos de siniestros, Suplementos y primas son los mismos para todas las compañías.

## Esperar a una persona

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34}}}%%
flowchart TB
  c1(["Agente del trámite<br/>plazo de la revisión"]) -.-> a["Entra en la cola<br/>_enqueue"]
  c1 ~~~ v1(["Límite y disponibilidad<br/>de cada persona"]) -.-> b["En suscripción,<br/>asignar responsable<br/>_assign"]
  a --> b --> c{"¿Qué hace?"}
  c -- "Pide datos" --> d["Esperar al bróker<br/>_request"]
  c2(["Agente del trámite<br/>plazo del bróker"]) -.-> d
  c -- "Corrige" --> r["Volver a calcular<br/>y decidir<br/>_reassess"]
  d -- "Contesta" --> r
  r --> a2["Sigue en la cola"]
  c -- "Decide" --> e{"¿Puede?<br/>_authorize"}
  v2(["Rol y límite<br/>en ese momento"]) -.-> e
  e -- No --> a2
  e -- Sí --> z["Sigue el workflow,<br/>o firma otra persona"]
  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef per fill:#fef3c7,stroke:#b45309,color:#3b2405
  classDef cfg fill:#dcfce7,stroke:#15803d,color:#0b2e17,stroke-dasharray:4 3
  classDef vivo fill:#ffe4e6,stroke:#be123c,color:#4c0519,stroke-dasharray:4 3
  class a,b,r,e,z,a2 cod
  class c,d per
  class c1,c2 cfg
  class v1,v2 vivo
```

Un sénior de suscripción o de siniestros puede pasar el Expediente a las reglas de hoy (`change_rules`): se vuelve a calcular y las firmas dadas dejan de valer.
En suscripción, si lo único que falta es un dato del bróker, se le pide sin pasar por la cola. Siniestros y Finanzas no reparten: decide cualquiera del equipo con límite.

## Suscripción

`LineUnderwritingWorkflow`, el mismo para todos los ramos. Lo que cambia de Property a Life o Ciber es su carpeta `ramos/<id>/`.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34}}}%%
flowchart TB
  c1(["Agente del ramo<br/>y reglas vigentes"]) -.-> a["Fijar las versiones<br/>begin"]
  c1 ~~~ c2(["campos.yaml<br/>+ modelo y prompt de<br/>los agentes de lectura"]) -.-> b["Leer la solicitud<br/>extract"]
  c2 ~~~ c3(["ramo.yaml<br/>qué fuentes consultar"]) -.-> c["Consultar las fuentes<br/>ask_lookups"]
  c3 ~~~ c4(["Agente de Encaje<br/>+ palabras de las reglas"]) -.-> e["Entender las palabras<br/>del bróker<br/>fit"]
  c4 ~~~ c5(["Agente de Investigación<br/>fuentes y máximos"]) -.-> g["Si la tarifa no conoce la<br/>actividad, investigarla<br/>investigate"]
  c5 ~~~ c6(["prima, criterios y<br/>condiciones .yaml<br/>+ confianza mínima<br/>del agente"]) -.-> h{"Prima y<br/>decisión<br/>underwrite"}
  c6 ~~~ v1(["Kill Switch"]) -.-> k["Todo claro:<br/>se resuelve solo"]
  v1 ~~~ v2(["Límite de cada<br/>persona en ese ramo"]) -.-> p["Decide una persona,<br/>o dos<br/>await_human"]
  a --> b --> c --> e --> g --> h
  h --> k
  h -- "Duda o límite" --> p
  k -- "En pausa" --> p
  p --> z["Póliza por firmar, o rechazo<br/>_issue · _reject"]
  k --> z
  classDef ia fill:#ede9fe,stroke:#7c3aed,color:#1f1147
  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef per fill:#fef3c7,stroke:#b45309,color:#3b2405
  classDef cfg fill:#dcfce7,stroke:#15803d,color:#0b2e17,stroke-dasharray:4 3
  classDef vivo fill:#ffe4e6,stroke:#be123c,color:#4c0519,stroke-dasharray:4 3
  class b,e,g ia
  class a,c,h,k,z cod
  class p per
  class c1,c2,c3,c4,c5,c6 cfg
  class v1,v2 vivo
```

Desde qué suma firman dos personas lo dice `condiciones.yaml`. Solo los ramos que lo piden en `ramo.yaml` investigan la actividad, como Property. De lo que se resuelve solo, una parte pasa a QA Sampling; la proporción
está en el agente del ramo.

## Suplementos

`EndorsementWorkflow`. Usa dos versiones de las reglas: la prima se calcula con las de la póliza y se decide con las vigentes.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34}}}%%
flowchart TB
  c1(["Agente de suplementos<br/>y reglas vigentes"]) -.-> a["Fijar las versiones<br/>begin"]
  c1 ~~~ c2(["Modelo y prompt de<br/>los agentes de lectura"]) -.-> b["Leer lo que se pide<br/>extract"]
  c2 ~~~ s1(["PAS<br/>póliza contratada"]) -.-> c["Ver qué cambia<br/>endorsement_changes"]
  s1 ~~~ c3(["Agente de Encaje<br/>+ coberturas del ramo"]) -.-> e["Entender la<br/>cobertura pedida<br/>fit"]
  c3 ~~~ c4(["ramo.yaml<br/>de las reglas<br/>de la póliza"]) -.-> f["Consultar las fuentes<br/>que pueden cambiar<br/>ask_lookups"]
  c4 ~~~ c5(["prima.yaml<br/>de las reglas<br/>de la póliza"]) -.-> g["Recalcular la prima<br/>rate_endorsement"]
  c5 ~~~ c6(["suplementos/<br/>de las reglas vigentes<br/>+ confianza mínima<br/>del agente"]) -.-> h{"Decidir<br/>decide_<br/>endorsement"}
  c6 ~~~ v1(["Kill Switch"]) -.-> k["Todo claro:<br/>se resuelve solo"]
  v1 ~~~ v2(["Límite de cada persona<br/>en el ramo de la póliza"]) -.-> p["Decide una persona<br/>await_human"]
  a --> b --> c --> e --> f --> g --> h
  h --> k
  h -- "Duda o límite" --> p
  k -- "En pausa" --> p
  k --> z["Suplemento por firmar,<br/>o rechazo"]
  p --> z
  classDef ia fill:#ede9fe,stroke:#7c3aed,color:#1f1147
  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef per fill:#fef3c7,stroke:#b45309,color:#3b2405
  classDef cfg fill:#dcfce7,stroke:#15803d,color:#0b2e17,stroke-dasharray:4 3
  classDef vivo fill:#ffe4e6,stroke:#be123c,color:#4c0519,stroke-dasharray:4 3
  class b,e ia
  class s1,a,c,f,g,h,k,z cod
  class p per
  class c1,c2,c3,c4,c5,c6 cfg
  class v1,v2 vivo
```

Si la póliza no existe o no está en vigor, se rechaza. En un seguro de personas, lo decide una persona.

## Siniestros

`ClaimsProcessingWorkflow`. Los criterios son los comunes de `siniestros/`, salvo en un ramo que tenga los suyos, como Ciber en `ramos/ciber/siniestros/`.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34}}}%%
flowchart TB
  c1(["Agente de siniestros<br/>y reglas vigentes"]) -.-> a["Fijar las versiones<br/>begin"]
  c1 ~~~ c2(["Modelo y prompt de<br/>los agentes de lectura"]) -.-> b["Leer el parte<br/>y sus facturas<br/>extract"]
  c2 ~~~ s1(["PAS<br/>póliza contratada"]) -.-> c{"¿Firmada y<br/>en vigor?<br/>verify_policy"}
  s1 ~~~ c3(["Agente de Encaje<br/>+ tipos de siniestro<br/>de las reglas"]) -.-> e["Entender la causa<br/>del daño<br/>fit"]
  c3 ~~~ c4(["condiciones.yaml<br/>qué cubre cada daño<br/>+ suma y franquicia<br/>de la póliza"]) -.-> f["Cobertura e importe<br/>coverage"]
  c4 ~~~ s2(["Motor de fraude<br/>externo"]) -.-> g["Semáforo de fraude<br/>score_fraud"]
  s2 ~~~ c5(["condiciones y<br/>criterios .yaml<br/>+ confianza mínima<br/>del agente"]) -.-> h{"Decidir<br/>decide_claim"}
  c5 ~~~ v1(["Kill Switch"]) -.-> k["Todo claro:<br/>se aprueba solo"]
  v1 ~~~ v2(["Límite de cada<br/>persona en siniestros"]) -.-> p["Decide una persona<br/>await_human"]
  a --> b --> c
  c -- Sí --> e
  c -- No --> no["Rechazo"]
  e --> f --> g --> h
  h --> k
  h -- "Duda o límite" --> p
  h -- "Fraude rojo" --> siu["SIU"]
  k -- "En pausa" --> p
  k --> z["Lanzar el workflow de pago<br/>start_payout"]
  p -- "Aprueba" --> z
  classDef ia fill:#ede9fe,stroke:#7c3aed,color:#1f1147
  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef per fill:#fef3c7,stroke:#b45309,color:#3b2405
  classDef cfg fill:#dcfce7,stroke:#15803d,color:#0b2e17,stroke-dasharray:4 3
  classDef vivo fill:#ffe4e6,stroke:#be123c,color:#4c0519,stroke-dasharray:4 3
  class b,e ia
  class s1,s2,c,a,f,g,h,k,z,no,siu cod
  class p per
  class c1,c2,c3,c4,c5 cfg
  class v1,v2 vivo
```

Si la póliza no está firmada o en vigor, pero el número o la fecha se han leído con dudas, no se rechaza: lo ve una persona. Quien decide también puede rechazar o derivar a SIU.

## Pagos

`LowValuePayoutWorkflow`. Ningún paso usa IA. El presupuesto de tokens de su agente es 0.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34}}}%%
flowchart TB
  c1(["Agente de pagos<br/>y reglas vigentes"]) -.-> a["Fijar las versiones<br/>begin"]
  c1 ~~~ s1(["Banco y listas<br/>de sanciones"]) -.-> b{"¿Cuenta y<br/>siniestro<br/>correctos?<br/>validate_payout"}
  s1 ~~~ c2(["pagos/<br/>importe automático<br/>y criterios"]) -.-> c{"¿Puede<br/>salir solo?<br/>payout_reviews"}
  c2 ~~~ v1(["Kill Switch"]) -.-> k{"¿Agente<br/>en pausa?<br/>killed"}
  v1 ~~~ c3(["pagos/<br/>tope diario"]) -.-> d{"¿Cabe en el<br/>tope de hoy?<br/>reserve_daily_cap"}
  c3 ~~~ v2(["Kill Switch, otra vez"]) -.-> t["Transferir solo<br/>execute_transfer"]
  v2 ~~~ v3(["Límite de cada<br/>persona en pagos"]) -.-> p["Firman dos personas<br/>y se transfiere<br/>await_human"]
  a --> b
  b -- Sí --> c
  b -- No --> x["Pago<br/>bloqueado"]
  c -- Sí --> k
  k -- No --> d
  d -- Sí --> t
  c -- No --> p
  k -- Sí --> p
  d -- No --> p
  t -- "En pausa" --> p
  t --> z["Apuntar en el ERP y<br/>cerrar el siniestro<br/>post_erp_entry"]
  p -- "Aprueban" --> z
  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef per fill:#fef3c7,stroke:#b45309,color:#3b2405
  classDef cfg fill:#dcfce7,stroke:#15803d,color:#0b2e17,stroke-dasharray:4 3
  classDef vivo fill:#ffe4e6,stroke:#be123c,color:#4c0519,stroke-dasharray:4 3
  class s1,a,b,x,c,k,d,t,z cod
  class p per
  class c1,c2,c3 cfg
  class v1,v2,v3 vivo
```

El tope del día se reserva antes de transferir y se libera si el Kill Switch lo detiene. Repetir la transferencia no paga dos veces: lleva siempre la misma Clave de idempotencia.

## Primas

`PremiumReconciliationWorkflow`. Puede esperar días a que llegue el dinero.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 24, "rankSpacing": 34}}}%%
flowchart TB
  c1(["Agente de primas<br/>y reglas vigentes"]) -.-> a["Fijar las versiones<br/>begin"]
  c1 ~~~ c2(["Modelo y prompt de<br/>los agentes de lectura"]) -.-> b["Leer el justificante<br/>extract"]
  c2 ~~~ c3(["Agente de primas<br/>confianza mínima"]) -.-> c{"¿Recibo en<br/>el PAS y datos<br/>claros?<br/>assess"}
  c3 ~~~ c4(["Agente de primas<br/>cada cuánto mira<br/>y plazo máximo"]) -.-> w{"¿Llegan los<br/>fondos?<br/>_wait_for_funds"}
  c4 ~~~ c5(["primas/<br/>tolerancia<br/>y criterios"]) -.-> h{"¿Cuadra?<br/>premium_reviews"}
  c5 ~~~ v1(["Kill Switch"]) -.-> k["Se acepta solo"]
  v1 ~~~ v2(["Límite de cada<br/>persona en primas"]) -.-> p["Decide una persona<br/>await_human"]
  a --> b --> c
  c -- Sí --> w
  w -- Sí --> h
  h -- Sí --> k
  c -- No --> p
  w -- "Vence el plazo" --> p
  h -- No --> p
  k -- "En pausa" --> p
  k --> z["Prima cobrada en el PAS<br/>y apunte en el ERP"]
  p -- "Aprueba" --> z
  classDef ia fill:#ede9fe,stroke:#7c3aed,color:#1f1147
  classDef cod fill:#e0f2fe,stroke:#0369a1,color:#0c2a3d
  classDef per fill:#fef3c7,stroke:#b45309,color:#3b2405
  classDef cfg fill:#dcfce7,stroke:#15803d,color:#0b2e17,stroke-dasharray:4 3
  classDef vivo fill:#ffe4e6,stroke:#be123c,color:#4c0519,stroke-dasharray:4 3
  class b ia
  class a,c,w,h,k,z cod
  class p per
  class c1,c2,c3,c4,c5 cfg
  class v1,v2 vivo
```
