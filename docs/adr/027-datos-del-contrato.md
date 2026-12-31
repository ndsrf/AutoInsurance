# ADR 027: Vencimiento, recibos, impuestos y personas del contrato

## Estado

Aceptada. Amplía la Oferta del [ADR 023](023-oferta-antes-de-emitir.md), las condiciones del [ADR 014](014-reglas-por-compania.md) y las Renovaciones del [ADR 024](024-renovaciones.md).

## Contexto

El PAS ponía el vencimiento a 365 días y cobraba la prima de una vez, sin impuestos. La póliza no decía a quién se asegura ni quién cobra. La aplicación tampoco lo preguntaba.

## Decisión

- **Son datos del contrato, no del riesgo.** Los lleva cualquier Ramo y están en `contract_specs`, en `backend/aip/llm/schemas.py`. No entran en la tarifa ni en los `terms` de la póliza.
- **Lo que falta no se supone en silencio.** Sin otra cosa pedida, un año, pago anual y beneficiarios sin designar. La Oferta lo escribe y el bróker lo acepta. Solo se pide la persona asegurada de un seguro de personas.
- **La plataforma calcula los recibos y el PAS los guarda tal como se aceptaron.** `backend/aip/rules/billing.py` cuenta en céntimos y reparte el redondeo: siempre suman el total.
- **`premium` sigue siendo la prima neta de un año.** Los criterios, la mínima y las renovaciones no cambian. Lo que se paga está en `Billing`: prorrateado por meses y días, con recargo e impuestos aparte.
- **La duración, los recargos y los impuestos son de la Compañía,** en las condiciones de cada Ramo. Unas reglas antiguas no los tienen y conservan su huella.
- **Lo que ningún paquete quita,** en `backend/aip/rules/contract.py`: el vencimiento va después del efecto, diez años como mucho salvo en vida (artículo 22 de la Ley de Contrato de Seguro), una cuenta válida y una
  forma de pago que se ofrezca. Si se asegura la vida de otra persona, alguien comprueba su consentimiento por escrito (artículo 83).
- **Cada recibo tiene su referencia.** `POL-2026-8801` es el primero y `POL-2026-8801-R2`, el segundo. Así un aviso repetido nunca paga el recibo siguiente.
- **Si el bróker acepta tarde,** se mueven las fechas y no cambian ni la duración ni los importes.
- **Una Renovación dura un año** y conserva la forma de pago, las personas y la cuenta. Lo temporal, menos de un año, no se renueva.
- **La cuenta se cifra en el PAS** y solo sale enmascarada. Los agentes de apoyo no ven ni la cuenta ni las personas.

## Impuestos de la demo

- Impuesto sobre las Primas de Seguros, 8 % en Property y Ciber ([Ley 13/1996](https://www.hacienda.gob.es/Documentacion/Publico/NormativaDoctrina/Tributaria/Impuesto%20sobre%20primas%20de%20seguro/LEY%2013-96.pdf)). La vida está exenta. El tipo y la exención no se han
  comprobado en el texto de la ley.
- Recargo del Consorcio, 0,18 por mil de la suma asegurada en Property ([resolución del BOE](https://www.boe.es/boe/dias/2025/12/31/pdfs/BOE-A-2025-27118.pdf), en vigor desde el 1 de enero de 2026). Viviendas y oficinas tienen otra tarifa, que no se distingue.
- Faltan el recargo para la liquidación de entidades y el del Consorcio en los seguros de personas.

Son cifras de demostración: las comprueba una asesoría fiscal antes de usarlas.

## Alternativas descartadas

- **Que los calcule el PAS:** el bróker aceptaría un importe que otro sistema puede cambiar después.
- **Pedir siempre todos los datos:** pararía solicitudes por un dato con un valor habitual que el bróker ve antes de aceptar.
- **Beneficiarios como lista con porcentajes:** muchos se designan con una fórmula («los herederos legales»). Un texto la conserva como se escribió.

## Consecuencias

- Versión de workflow 17 y migración 0017. Un Expediente anterior termina sin estos datos.
- Una instalación que ya funcionaba sigue con un año, pago anual y sin impuestos hasta que importe y apruebe las condiciones nuevas.
- Las pólizas de antes no tienen recibos: se cobran con su número, como hasta ahora.
- No se emiten remesas ni se reclama un impago. Una póliza con un recibo vencido se ve en la propuesta de Renovación.
