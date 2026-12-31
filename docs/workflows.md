# Qué hace cada workflow

Los pasos de cada proceso, en el orden en que los hace el código de `backend/aip/workflows`, y qué configuración entra en cada uno.
Es lo que hace un Expediente nuevo; los abiertos siguen con [su versión](adr/005-versiones-de-workflow.md).

- [De dónde sale la configuración](#de-dónde-sale-la-configuración)
- Pasos comunes: [leer un documento](#leer-un-documento) y [esperar a una persona](#esperar-a-una-persona)
- [Suscripción](#suscripción), [Suplementos](#suplementos), [Renovaciones](#renovaciones), [Siniestros](#siniestros), [Pagos](#pagos) y [Primas](#primas)

En azul, código; en morado, pasos que pueden usar IA; en amarillo, personas. Las flechas de puntos son la configuración:
en **verde**, la que se fija y no cambia aunque después se apruebe otra versión; en **rosa**, la que se lee en ese momento. En azul y redondeado, un sistema externo.
Bajo cada paso está el nombre de su función. Pulsa un diagrama para ampliarlo.

## De dónde sale la configuración

| Configuración | Qué decide | Quién la cambia | Cuándo se lee |
| --- | --- | --- | --- |
| **Reglas de la compañía**, en `companias/<compañía>/` | Campos, consultas, precios, criterios, límites automáticos y coberturas | Los sénior de cada área, en **Reglas** | Al empezar. Un sénior de suscripción o de siniestros puede pasar un Expediente abierto a las de hoy |
| **Agentes** | Modelo, prompt, confianza mínima, plazos y presupuesto de tokens | Gobierno IA, con evaluación y otra persona que lo promociona | Al empezar. Encaje, Investigación y Ofertas, la primera vez que hacen falta |
| **Límites de cada persona** | Hasta qué importe aprueba en cada área | Gobierno IA, en **Equipo** | Al asignar y en cada decisión |
| **Kill Switch** | Si un agente puede actuar solo | Gobierno IA. También pausan suscripción sénior, siniestros y Finanzas, cada uno los de su área | Antes de cada llamada a la IA y de resolver algo solo |

Los ficheros de reglas son la forma de guardarlas y exportarlas. La plataforma usa la versión aprobada, que está en la base de datos.
Los controles que ninguna compañía puede quitar, como las dos firmas de un pago o el fraude en rojo, están en el código.

## Leer un documento

Lo usan todos menos Pagos. Si no se leyó con un formato conocido, una persona confirma los datos.

<img src="diagramas/lectura.webp" alt="Los pasos para leer un documento, con el agente que hace cada uno" width="600">

El Kill Switch se mira antes de leer y antes de cada llamada a la IA, y el presupuesto de tokens, en cada llamada.
Los plazos, los reintentos y qué pasa si falla la IA están en el [manual](manual.md#varios-agentes-cada-uno-a-su-ritmo).
`campos.yaml` es de los ramos; los campos de siniestros, Suplementos y primas son los mismos para todas las compañías.

## Esperar a una persona

<img src="diagramas/persona.webp" alt="Qué puede hacer una persona con un expediente en cola, y qué pasa después" width="600">

Un sénior de suscripción o de siniestros puede pasar el Expediente a las reglas de hoy (`change_rules`): se vuelve a calcular y las firmas dadas dejan de valer.
En suscripción, si lo único que falta es un dato del bróker, se le pide sin pasar por la cola. Siniestros y Finanzas no reparten: decide cualquiera del equipo con límite.

## Suscripción

`LineUnderwritingWorkflow`, el mismo para todos los ramos. Lo que cambia de Property a Life o Ciber es su carpeta `ramos/<id>/`.

<img src="diagramas/suscripcion.webp" alt="Los pasos de suscripción, con la configuración que entra en cada uno" width="600">

Desde qué suma firman dos personas lo dice `condiciones.yaml`. Solo los ramos que lo piden en `ramo.yaml` investigan la actividad, como Property. De lo que se resuelve solo, una parte pasa a QA Sampling; la proporción
está en el agente del ramo.

**La Oferta.** Una solicitud aprobada no emite la póliza: sale una Oferta con la prima, la franquicia, las coberturas y hasta cuándo vale. Solo un sí sin condiciones a la última emite sin una persona. Otra franquicia, otra
fecha, otra forma de pago u otra cobertura de la lista del ramo son otra Oferta. Lo demás vuelve a la persona que lleva el Expediente. Si caduca o la rechazan, se cierra sin póliza. El mecanismo está en `backend/aip/workflows/offers.py` y no depende de la suscripción. Ver [ADR 023](adr/023-oferta-antes-de-emitir.md) y [ADR 028](adr/028-cambios-sencillos-en-la-oferta.md).

## Suplementos

`EndorsementWorkflow`. Usa dos versiones de las reglas: la prima se calcula con las de la póliza y se decide con las vigentes.

<img src="diagramas/suplementos.webp" alt="Los pasos de un Suplemento, con la configuración que entra en cada uno" width="600">

Si la póliza no existe o no está en vigor, se rechaza. En un seguro de personas, lo decide una persona.

## Renovaciones

`RenewalWorkflow`. Lo abre un proceso aparte, `backend/aip/renewals.py`, que mira cada hora qué pólizas vencen. Los datos salen de la póliza, no de un documento.

<img src="diagramas/renovaciones.webp" alt="Los pasos de una renovación, con la configuración que entra en cada uno" width="600">

La prima sale de la tarifa vigente. Si la compañía ha retirado el ramo, de las reglas de la póliza. Si el bróker no contesta, o la póliza cambia antes de que acepte, vuelve a una persona.

## Siniestros

`ClaimsProcessingWorkflow`. Los criterios son los comunes de `siniestros/`, salvo en un ramo que tenga los suyos, como Ciber en `ramos/ciber/siniestros/`.

<img src="diagramas/siniestros.webp" alt="Los pasos de un siniestro, con la configuración que entra en cada uno" width="600">

Si la póliza no está firmada o en vigor, pero el número o la fecha se han leído con dudas, no se rechaza: lo ve una persona. Quien decide también puede rechazar o derivar a SIU.

## Pagos

`LowValuePayoutWorkflow`. Ningún paso usa IA. El presupuesto de tokens de su agente es 0.

<img src="diagramas/pagos.webp" alt="Los pasos de un pago, con la configuración que entra en cada uno" width="600">

El tope del día se reserva antes de transferir y se libera si el Kill Switch lo detiene. Repetir la transferencia no paga dos veces: lleva siempre la misma Clave de idempotencia.

## Primas

`PremiumReconciliationWorkflow`. Puede esperar días a que llegue el dinero.

<img src="diagramas/primas.webp" alt="Los pasos del cobro de una prima, con la configuración que entra en cada uno" width="600">
