// Hace las capturas del README y del manual, con la plataforma recién arrancada (make reset, make up y make capturas).
// Con nombres de pasos como argumentos hace solo esos: node capturas.mjs reglas gobierno
import { createHash } from "node:crypto";
import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";

const PORTAL = "http://localhost:3000";
const OUT = process.env.CAPTURES_DIR ?? "/capturas";
const rules = process.env.HOST_RULES;
const MAX_WIDTH = 2000;

const browser = await chromium.launch({ args: rules ? [`--host-resolver-rules=${rules}`] : [] });
const context = await browser.newContext({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2, locale: "es-ES" });
const page = await context.newPage();
page.setDefaultTimeout(20_000);
const converter = await context.newPage();
await page.bringToFront();

const main = page.locator("main");
const simulator = page.getByRole("complementary", { name: "Simulador Demo" });
const from = simulator.locator("label", { has: page.getByText("De", { exact: true }) }).locator("select");
const toast = (text) => page.locator("[aria-live] p", { hasText: text }).last();
const button = (name) => main.getByRole("button", { name }).first();
const row = (id) => main.locator("tr", { hasText: id }).first();
const item = (id) => main.locator("li:has(> button)", { hasText: id });
const panel = (text) => main.locator("section", { hasText: text }).last();
const settle = () => page.waitForLoadState("networkidle", { timeout: 3000 }).catch(() => {}); // el portal sondea siempre
const module = async (name) => {
  await page.getByRole("navigation", { name: "Módulos" }).getByRole("link", { name: new RegExp(`^${name}`) }).click();
  await settle();
};
const as = async (username) => {
  await page.getByRole("combobox", { name: /^Usuario/ }).selectOption(username);
  await settle();
};
const clearToasts = async () => {
  const close = page.getByRole("button", { name: "Cerrar aviso" });
  while (await close.count()) await close.first().click({ timeout: 2000 }).catch(() => {});
};
const caseId = async (text) => {
  const id = (await toast(text).innerText()).match(/[A-Z]{3}-\d{4}-\d+/)?.[0];
  await clearToasts();
  return id;
};
const launch = async (label) => {
  await simulator.getByRole("button", { name: label, exact: true }).click();
  return caseId(label);
};
const mail = async (sample, sender) => {
  if (sender) await from.selectOption({ label: sender });
  await simulator.getByLabel("PDF adjunto").selectOption(sample);
  await simulator.getByRole("button", { name: "Enviar correo" }).click();
};
// Contesta a la oferta como el bróker, con uno de los textos preparados.
const answerOffer = async (id, reply = "Acepta", number = 1) => {
  await simulator.locator("label", { hasText: "Contesta a" }).locator(`option[value="${id}"]`, { hasText: `oferta ${number}` }).waitFor({ state: "attached" });
  await simulator.getByLabel("Contesta a").selectOption(id);
  await simulator.getByRole("button", { name: reply, exact: true }).click();
  await simulator.getByRole("button", { name: "Enviar correo" }).click();
  await caseId("Correo aceptado");
};
const tab = (name) => main.getByRole("tab", { name }).first().click();
const open = async (id, list = /^Todos/) => {
  await tab(list);
  await item(id).click();
  await main.getByText(`${id} · `).waitFor();
  await settle();
};
const lastPage = async () => {
  const next = main.getByRole("button", { name: "Página siguiente" });
  while (await next.isEnabled()) await next.click();
  await settle();
};
// Abre un expediente como la persona que lo lleva. El propio portal dice quién es.
const openAsResponsible = async (id) => {
  await open(id, /^Equipo/);
  const decision = main.locator("section", { has: page.getByRole("heading", { name: /^Decisión/ }) });
  await decision.waitFor();
  const other = decision.getByText(/no puede decidir aquí|Ya has firmado/);
  if (await other.count()) {
    await decision.getByRole("button").first().click();
    await other.waitFor({ state: "detached" });
  }
  await open(id, /^Mi cola/);
};

/**
 * Una captura en WebP.
 * - `sim`: deja a la vista el simulador. Por defecto se oculta.
 * - `w`, `h`: tamaño de la ventana. `full`: la página entera, hasta `h` si se indica.
 * - `of`: solo estos elementos, con margen `pad` y hasta `max` de alto.
 * - `toasts`: deja los avisos.
 */
async function shot(name, { sim = false, w = 1600, h = 1000, full = false, of, pad = 12, max = Infinity, toasts = false, target = page } = {}) {
  const portal = target === page;
  let hidden = false;
  if (portal) {
    if (!toasts) await clearToasts();
    const hide = page.getByRole("button", { name: "Ocultar simulador" });
    hidden = !sim && (await hide.count()) > 0;
    if (hidden) await hide.click();
  }
  await target.setViewportSize({ width: w, height: h });
  await target.evaluate(() => scrollTo(0, 0));
  await target.waitForTimeout(900);
  const options = { fullPage: full || !!of };
  if (of) {
    const boxes = await Promise.all([of].flat().map((l) => l.boundingBox()));
    const x = Math.min(...boxes.map((b) => b.x)) - pad;
    const y = Math.min(...boxes.map((b) => b.y)) - pad;
    const right = Math.max(...boxes.map((b) => b.x + b.width)) + pad;
    const bottom = Math.max(...boxes.map((b) => b.y + b.height)) + pad;
    options.clip = { x: Math.max(0, x), y: Math.max(0, y), width: right - Math.max(0, x), height: Math.min(bottom - Math.max(0, y), max) };
  }
  const png = await target.screenshot(options);
  const webp = await converter.evaluate(
    async ([data, max]) => {
      const image = new Image();
      image.src = `data:image/png;base64,${data}`;
      await image.decode();
      const scale = Math.min(1, max / image.width);
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(image.width * scale);
      canvas.height = Math.round(image.height * scale);
      const draw = canvas.getContext("2d");
      draw.imageSmoothingQuality = "high";
      draw.drawImage(image, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/webp", 0.82).split(",")[1];
    },
    [png.toString("base64"), MAX_WIDTH],
  );
  await writeFile(`${OUT}/${name}.webp`, Buffer.from(webp, "base64"));
  console.log(`  ${name}.webp`);
  await target.setViewportSize({ width: 1600, height: 1000 });
  if (hidden) await page.getByRole("button", { name: "Simulador", exact: true }).click();
}

const only = process.argv.slice(2);
const failures = [];
async function step(name, run) {
  if (only.length && !only.includes(name)) return;
  console.log(name);
  try {
    await page.goto(PORTAL);
    await page.getByRole("combobox", { name: /^Usuario/ }).waitFor();
    await run();
  } catch (e) {
    failures.push(`${name}: ${e.message.split("\n").slice(0, 3).join(" ")}`);
    console.log(`  FALLO: ${e.message.split("\n")[0]}`);
    await page.screenshot({ path: `/tmp/fallo-${name}.png`, fullPage: true }).catch(() => {});
  }
}
// Un cuestionario que llama «Cifra de negocio» a la facturación, para probar cómo se lee.
const cyberPdf = async () => {
  const lines = [
    "Cuestionario de ciberriesgo", "Tomador: Talleres Ficticios SL", "NIF/CIF: B12345674", "Suma asegurada: 300.000 EUR",
    "Sector de actividad: Comercio", "Cifra de negocio: 1.200.000 EUR", "Facturación prevista: 1.500.000 EUR",
    "Dominio web: ficticia.example", "Doble factor de autenticación: Sí", "Copias de seguridad: diarias",
  ];
  const sheet = await context.newPage();
  await sheet.setContent(`<body style="font: 14px sans-serif">${lines.map((x) => `<p>${x}</p>`).join("")}</body>`);
  const buffer = await sheet.pdf({ format: "A4" });
  await sheet.close();
  await page.bringToFront();
  return { name: "cuestionario.pdf", mimeType: "application/pdf", buffer };
};
const workbench = async (who) => {
  await as(who);
  await module("Underwriter Workbench");
};

await step("suscripcion", async () => {
  await workbench("ana.underwriter");
  await mail("01_property_auto_aprobable.pdf", "Norte Brokers");
  const approved = await caseId("Correo aceptado");
  await tab(/^Todos/);
  await item(approved).click();
  await main.getByRole("heading", { name: "Oferta 1" }).waitFor();
  await answerOffer(approved, "Prefiere 500 € de franquicia");
  await main.getByRole("heading", { name: "Oferta 2" }).waitFor();
  const offer = main.locator("section", { has: page.getByRole("heading", { name: "Oferta 2" }) }).last();
  await offer.getByText("Ofertas anteriores").click();
  await shot("oferta", { of: offer, h: 1400 });
  await answerOffer(approved, "Acepta", 2);
  // Unos cuantos más, para que las listas no salgan vacías.
  await launch("Life con antecedentes médicos");
  await launch("Suplemento auto-aprobable");
  await launch("Life auto-aprobable");
  const injected = await launch("Property con prompt injection");
  const rejected = await launch("Property fuera de apetito");
  const increase = await launch("Suplemento con aumento del 90 %");
  await tab(/^Todos/);
  await item(approved).getByText("Pendiente de firma").waitFor();
  await open(approved);
  await main.getByRole("button", { name: /^Suma asegurada/ }).first().click();
  await shot("auto-aprobado");

  await mail("02_property_baja_confianza.pdf");
  const doubt = await caseId("Correo aceptado");
  await openAsResponsible(doubt);
  await shot("suscripcion-confianza-baja", { sim: true });

  await button("Rechazar").click();
  await toast("justificación").waitFor();
  await shot("rechazo-sin-justificar", { h: 900, toasts: true });

  await as("marta.senior");
  await open(injected);
  await lastPage(); // donde está el texto que intenta dar órdenes
  await shot("prompt-injection");
  await open(rejected);
  await shot("fuera-de-apetito");
  await open(increase);
  await lastPage();
  await shot("suplemento-cambios");
});

await step("entrada", async () => {
  await workbench("ana.underwriter");
  await simulator.getByLabel("Suplantado").check();
  await mail("01_property_auto_aprobable.pdf", "Norte Brokers");
  await toast("falla DMARC").waitFor();
  await shot("correo-suplantado", { sim: true, w: 1400, h: 900, toasts: true });
  await clearToasts();
  await simulator.getByLabel("Suplantado").uncheck();
  await mail("01_property_auto_aprobable.pdf", "Remitente desconocido");
  await toast("no es un bróker registrado").waitFor();
  await shot("remitente-desconocido", { sim: true, w: 1400, h: 900, toasts: true });
  await clearToasts();

  await from.selectOption({ label: "Mediación Sur" });
  await simulator.getByLabel("Rellenar con un ejemplo").selectOption("PROPERTY");
  await simulator.getByRole("button", { name: "Enviar correo" }).click();
  const id = await caseId("Correo aceptado");
  await openAsResponsible(id);
  await main.getByText(/Llegó solo por correo, sin PDF/).first().waitFor();
  await shot("correo-sin-pdf");
});

await step("varios", async () => {
  await workbench("ana.underwriter");
  await mail("19_life_con_cuestionario.pdf", "Atlas Correduría");
  const id = await caseId("Correo aceptado");
  await openAsResponsible(id);
  const papers = main.getByRole("list", { name: "Documentos del expediente" });
  await papers.getByText(/^Aporta: /).waitFor();
  await papers.getByRole("button", { name: /Documento médico/ }).click();
  await settle();
  await shot("varios-documentos", { of: main, pad: 0, max: 1750 });
  await as("super.lectura");
  await simulator.getByLabel("PDF adjunto").selectOption("19_life_con_cuestionario.pdf");
  await simulator.getByLabel("Añadir otro documento").selectOption("06_claim_normal.pdf");
  await simulator.getByRole("button", { name: "Enviar correo" }).click();
  await toast("Correos sin asignar").waitFor();
  await as("ana.underwriter");
  await module("Correos sin asignar");
  await main.locator("button[aria-pressed]", { hasText: "solicitudes distintas" }).last().click();
  await main.getByLabel("Destino de 19b_cuestionario_medico.pdf").waitFor();
  await settle();
  await shot("repartir-documentos");
});

await step("sin-asignar", async () => {
  await workbench("ana.underwriter");
  const dni = `${Date.now().toString().slice(-8)}K`;
  const write = async (text) => {
    await from.selectOption({ label: "Atlas Correduría" });
    await simulator.getByLabel("Asunto").fill("Datos de mi cliente");
    await simulator.getByLabel("Texto del correo").fill(text);
    await simulator.getByRole("button", { name: "Enviar correo" }).click();
  };
  await write(
    `Seguro de vida\nNuestra referencia: AT-${dni.slice(2, 7)}\nTomador: Marina Soler\nPersona asegurada: Marina Soler\nNIF/CIF: ${dni}\nEdad: 40\nProfesión: Docente\n` +
      "Índice de masa corporal: 22\nAntecedentes médicos: Ninguno\nCapital asegurado: 100.000 EUR",
  );
  const id = await caseId("Correo aceptado");
  await tab(/^Todos/);
  await item(id).getByText("Marina Soler").waitFor();
  await write(`Sobre mi cliente con DNI ${dni}: ya os llamo mañana.`);
  await toast("Correos sin asignar").waitFor();
  await module("Correos sin asignar");
  await main.locator("button[aria-pressed]").last().click();
  await main.locator("section[aria-label^='Correo MAIL-']").getByText(id).waitFor();
  await shot("correos-sin-asignar", { h: 820 });
});

await step("faltan", async () => {
  await workbench("ana.underwriter");
  const missing = await launch("Life con un dato sin contestar");
  await tab(/^Esperando/);
  await item(missing).click();
  await main.getByText(/Petición automática/).waitFor();
  await shot("dato-que-falta");
  const hidden = await launch("Life con un dato escrito en otro sitio");
  await openAsResponsible(hidden);
  await button("Ver en el documento").click();
  await shot("dato-en-otro-sitio");
});

await step("preguntas", async () => {
  await workbench("ana.underwriter");
  const id = await launch("Property con confianza baja");
  await openAsResponsible(id);
  const box = main.locator("section", { has: page.getByRole("heading", { name: /^Pregunta a la IA/ }) }).last();
  for (const question of ["¿Cuál es el material de cubierta?", "¿Por qué ha llegado a mí?"]) {
    await box.getByLabel("Tu pregunta").fill(question);
    await box.getByRole("button", { name: "Preguntar", exact: true }).click();
    await box.getByRole("article", { name: question }).waitFor();
  }
  await shot("preguntas", { of: box, w: 1000, h: 1400 });
});

await step("investigacion", async () => {
  await workbench("carlos.qa");
  const id = await launch("Property con actividad fuera de la tarifa");
  await open(id);
  const research = main.locator("section", { has: page.getByRole("heading", { name: "Qué ha consultado el agente" }) }).last();
  await research.waitFor();
  await shot("investigacion", { of: research, h: 1400 });
});

await step("ciber", async () => {
  await workbench("ana.underwriter");
  const id = await launch("Ciber auto-aprobable");
  await open(id);
  await main.getByText("Filtraciones de credenciales conocidas").waitFor();
  await shot("ciber", { h: 1200 });
});

await step("firmas", async () => {
  await workbench("ana.underwriter");
  const id = await launch("Property de alta suma (4 ojos)");
  await openAsResponsible(id);
  await button("Aprobar").click();
  await main.getByText("Ya has firmado").waitFor();
  await open(id, /^Equipo/);
  await shot("suscripcion-4-ojos");
});

await step("renovaciones", async () => {
  await as("ana.underwriter");
  await module("Renovaciones");
  await row("Papelería Indautxu").getByText("Oferta enviada").waitFor();
  await shot("renovaciones", { of: main, pad: 0, w: 1400, h: 700 });
  await row("Consultora Chamartín").getByRole("link", { name: /^Abrir REN-/ }).click();
  await main.getByRole("heading", { name: "Propuesta de renovación" }).waitFor();
  await shot("renovacion-propuesta");
});

await step("equipo", async () => {
  await as("super.lectura"); // ve las tres áreas
  await module("Equipo");
  await main.locator("tr", { hasText: "Elena Prat" }).first().waitFor();
  await shot("equipo", { of: main, pad: 0, w: 1400, h: 700 });
  await as("marta.senior");
  await module("Underwriter Workbench");
  const id = await launch("Life fuera de la edad de contratación");
  await open(id, /^Equipo/);
  await button("Reasignar").click();
  await main.getByRole("form", { name: "Reasignar expediente" }).getByLabel("Motivo").fill("Vacaciones");
  await shot("reasignar");
});

await step("siniestros", async () => {
  await as("laura.claims");
  await module("Claims y Finanzas");
  const paid = await launch("Siniestro con pago automático");
  const fraud = await launch("Siniestro fraudulento (SIU)");
  const unsigned = await launch("Siniestro sobre póliza sin firmar");
  const review = await launch("Siniestro a tramitador");
  await launch("Siniestro con pago a 4 ojos");
  await row(paid).getByText("Pagado").waitFor();
  await row(unsigned).getByText("Rechazado").waitFor();
  await row(fraud).getByText(/SIU/).waitFor();
  await row(review).getByText("Pendiente de decisión").waitFor();
  await shot("siniestros", { w: 1500, h: 700 });
  for (const [id, name, text] of [
    [fraud, "siniestro-siu", /ya presentada|duplicada/i],
    [unsigned, "poliza-sin-firmar", /sin firmar|no está en vigor/i],
    [review, "limite-superado", /Puedes aprobar hasta/],
  ]) {
    await button(`Abrir ${id}`).click();
    await main.getByText(text).first().waitFor();
    await settle();
    await shot(name, { of: main.getByText(`${id} · `).first().locator("xpath=ancestor::section[1]/.."), max: 960 });
  }
});

await step("pagos", async () => {
  await as("david.finance1");
  await module("Claims y Finanzas");
  await simulator.getByRole("button", { name: "Perder la próxima respuesta" }).click();
  const retried = await launch("Siniestro con pago automático");
  await tab(/^Pagos/);
  await main.locator("tr", { hasText: "TRX-" }).filter({ hasText: retried }).waitFor();
  const waiting = main.locator("tr", { hasText: "0 de 2 firmas" }).first();
  await shot("pagos", { w: 1500, h: 900 });
  await waiting.getByRole("button").click();
  await button("Firmar pago").click();
  await main.getByText("Ya has firmado").waitFor();
  const decision = main.locator("section", { hasText: "Ya has firmado" }).last();
  await shot("pago-4-ojos", { of: decision, w: 1400, h: 1400 });
});

await step("primas", async () => {
  await as("david.finance1");
  await module("Claims y Finanzas");
  await tab(/^Primas/);
  // De una en una: si no, comparten póliza y salen todas con descuadre.
  for (const [label, state] of [["Prima cobrada", /cobr|confirmado/i], ["Prima en tránsito", "En tránsito"], ["Prima con descuadre (-150 EUR)", "Descuadre"]]) {
    const id = await launch(label);
    await row(id).getByText(state).first().waitFor();
  }
  await shot("primas", { w: 1500, h: 700 });
});

await step("polizas", async () => {
  await workbench("ana.underwriter");
  await simulator.locator("li", { hasText: "POL-" }).filter({ hasNotText: "POL-2026-1003" }).getByRole("button", { name: "Firmar", exact: true }).first().click();
  await toast("firmada en el PAS").waitFor();
  await as("super.lectura");
  await module("Pólizas");
  await main.getByText("Referencia interna del PAS").waitFor();
  await shot("referencias-de-la-poliza", { h: 820 });
  // La póliza de los siniestros es la que más historia tiene.
  await main.getByText("POL-2026-1001").first().click();
  await main.locator("ol li").nth(5).waitFor();
  await settle();
  await shot("historial-poliza", { h: 1250 });
});

await step("lecturas", async () => {
  await as("laura.claims");
  await module("Lecturas");
  const id = await launch("Siniestro en otro formato");
  await item(id).getByRole("button").click();
  await main.locator("h2", { hasText: "Logística Guadalhorce SL" }).waitFor();
  await main.getByRole("button", { name: /Importe reclamado/ }).click();
  await settle();
  const detail = main.locator("section", { hasText: "Lo que se ha entendido" }).last();
  await shot("lecturas", { of: [item(id), detail], max: 1000 });
});

await step("calidad", async () => {
  await workbench("carlos.qa");
  await simulator.getByLabel("Forzar muestra QA").check();
  const sampled = await launch("Property auto-aprobable");
  await simulator.getByLabel("Forzar muestra QA").uncheck();
  await answerOffer(sampled);
  const id = await launch("Property con confianza baja");
  await module("Inspección aleatoria");
  await main.getByText("Expedientes en la muestra").waitFor();
  await settle();
  await shot("calidad");
  await module("Underwriter Workbench");
  await open(id);
  await button("Guardar en el Golden Dataset").click();
  const form = main.getByRole("form", { name: "Guardar en el Golden Dataset" });
  await form.getByLabel("Qué tiene de raro").fill("Cubierta renovada solo en parte");
  await form.getByLabel("Decisión que debería salir").selectOption("HUMAN_REVIEW");
  await form.getByRole("button", { name: "Ver cómo queda" }).click();
  await main.getByText("La versión activa ya acierta este caso").waitFor();
  await shot("golden-guardar", { of: main.getByText("Esto es lo que se guarda").locator("xpath=ancestor::div[1]"), w: 1400 });
});

await step("reglas", async () => {
  await as("carlos.qa");
  await module("Reglas");
  await tab("Reglas");
  await tab("Life");
  await shot("reglas-life", { w: 1400, h: 1300 });
  await tab("Herramientas");
  await shot("reglas-herramientas", { of: main.locator("section", { has: page.getByRole("heading", { name: "Catastro", exact: true }) }).last(), w: 1400 });
  await button("Cambiar las reglas").click();
  const editor = main.getByRole("form", { name: "Editor de reglas" });
  await editor.getByRole("tab", { name: "Property", exact: true }).click();
  await shot("reglas-editor", { of: editor.locator("section", { has: page.getByRole("heading", { name: "Criterios", exact: true }) }).last(), w: 1400, max: 900 });
  await editor.getByLabel("Cubierta: vale para sándwich").fill("1.4");
  await editor.getByLabel("Notas del cambio").fill("Más prima con cubierta de panel sándwich");
  await editor.getByRole("button", { name: "Guardar borrador" }).click();
  const version = (await toast(/Borrador v\d+/).innerText()).match(/v\d+/)[0];
  await tab("Versiones");
  await main.getByRole("button", { name: `Ver ${version}`, exact: true }).click();
  await button("Evaluar").click();
  await main.getByRole("heading", { name: new RegExp(`Evaluación de ${version}`) }).waitFor();
  await shot("reglas-evaluacion", { of: main.locator("section", { hasText: `Evaluación de ${version}` }).last(), w: 1400, h: 1300 });

  await tab("Desde un manual");
  const text = "1. Multirriesgo Property\n\nLa franquicia general es de 180 euros. Los hoteles llevan una tasa del 1,75 por mil.\n";
  await main.getByLabel("Manual (PDF, TXT o MD)").setInputFiles({ name: "manual.md", mimeType: "text/markdown", buffer: Buffer.from(text) });
  await button("Leer el manual").click();
  await main.getByText("«Los hoteles llevan una tasa del 1,75 por mil.»").waitFor();
  await shot("reglas-manual", { w: 1400, h: 960 });

  await tab("Reglas");
  await button("Cambiar las reglas").click();
  await editor.getByRole("button", { name: "Añadir un ramo", exact: true }).click();
  await editor.getByLabel("Nombre del ramo nuevo").fill("Mascotas");
  await editor.getByRole("button", { name: "Añadir", exact: true }).click();
  await editor.getByLabel("Qué cubre").fill("Gastos veterinarios y daños a terceros de un animal de compañía");
  await editor.getByLabel("Títulos con los que se reconoce").fill("seguro para mi mascota");
  for (const [i, label, type] of [[1, "Vacunas al día", "si_no"], [2, "Edad del animal", "numero"]]) {
    await editor.getByRole("button", { name: "Añadir campo", exact: true }).click();
    await editor.getByLabel(`Etiqueta del campo ${i}`).fill(label);
    await editor.getByLabel(`Tipo del campo ${i}`).selectOption(type);
  }
  await shot("ramo-nuevo", { w: 1400, h: 1300 });
});

await step("indicaciones", async () => {
  await as("carlos.qa");
  await module("Reglas");
  await tab("Reglas");
  await button("Cambiar las reglas").click();
  const editor = main.getByRole("form", { name: "Editor de reglas" });
  await editor.getByRole("tab", { name: "Ciber", exact: true }).click();
  const field = editor.getByRole("listitem", { name: "Campo propio 2", exact: true });
  await field.getByText("Cómo lee la IA el campo 2").click();
  await field.getByLabel("Cómo leerlo").fill("La del último ejercicio cerrado, sin IVA.");
  await field.getByLabel("También aparece como").fill("cifra de negocio, ventas netas");
  await field.getByLabel("No confundir con").fill("facturación prevista");
  await field.getByLabel("Ejemplo").fill("Ventas netas 2025: 1,2 M€ son 1200000");
  await shot("reglas-indicaciones", { of: field, pad: 0, w: 1200 });
  const trial = editor.locator("section", { has: page.getByRole("heading", { name: "Probar lectura" }) }).last();
  await trial.getByLabel("Solicitud para probar (PDF)").setInputFiles(await cyberPdf());
  await trial.getByRole("button", { name: "Probar lectura" }).click();
  await trial.locator("tr", { hasText: "Facturación anual" }).getByText("1.200.000,00").waitFor();
  await shot("reglas-probar-lectura", { of: trial, w: 1200 });
});

await step("gobierno", async () => {
  await as("admin.arch");
  await module("Gobierno IA");
  const form = panel("line-uw-agent");
  await form.getByRole("button", { name: "Nuevo borrador" }).click();
  await form.getByLabel("Notas del cambio").fill("Importes escritos con letra");
  await shot("gobierno-prompt", { of: form, h: 1600 });
  await form.getByRole("button", { name: "Descartar formulario" }).click();
  const draft = async (agent, threshold) => {
    const box = panel(agent);
    await box.getByRole("button", { name: "Nuevo borrador" }).click();
    if (threshold) await box.getByLabel("Confianza mínima (0 a 1)").fill(threshold);
    await box.getByLabel("Notas del cambio").fill(threshold ? "Aceptar cualquier lectura" : "Ajuste del prompt");
    await box.getByRole("button", { name: "Crear borrador" }).click();
    const row = box.locator("tr", { hasText: "Borrador" }).first();
    await row.getByRole("button", { name: "Evaluar" }).click();
    return [box, row];
  };
  const [reading, a] = await draft("ingestion-agent");
  await a.getByText(/Correo sin PDF: \d+ de \d+ datos/).waitFor();
  await shot("ingesta-por-formato", { of: reading, h: 1600 });
  const [sorting, b] = await draft("classification-agent");
  await b.getByText(/Documento médico: \d+ de \d+/).waitFor();
  await shot("clasificacion-por-tipo", { of: sorting, h: 1600 });
  const [property, c] = await draft("property-uw-agent", "0");
  await c.getByText(/No superad/i).first().waitFor();
  await shot("borrador-no-superado", { of: property, h: 1600 });
});

// Necesita la plataforma arrancada con MODEL_PLAYGROUND=true. Sin él se salta, y las imágenes se quedan como están.
await step("modelos", async () => {
  await as("admin.arch");
  await module("Gobierno IA");
  const box = panel("life-uw-agent");
  await box.getByRole("button", { name: "Nuevo borrador" }).waitFor();
  if (!(await box.getByRole("button", { name: "Probar otro modelo" }).count())) {
    console.log("  saltado: el modo de pruebas está apagado");
    return;
  }
  await box.getByRole("button", { name: "Probar otro modelo" }).click();
  await box.getByLabel("Modelo").selectOption("mock/inventor");
  await box.getByRole("button", { name: "Empezar la prueba" }).click();
  await box.getByText(/^En pruebas/).waitFor();
  const notice = page.getByText("Modo de pruebas.");
  await notice.waitFor();
  await box.getByRole("button", { name: "Probar otro modelo" }).click();
  await shot("modo-de-pruebas", { of: box, h: 1600 });
  await workbench("lucia.vida");
  await simulator.getByLabel("Rellenar con un ejemplo").selectOption("LIFE");
  await simulator.getByRole("button", { name: "Enviar correo" }).click();
  await open(await caseId("Correo"), /^Todos/);
  await main.getByText(/confirma los datos con el texto/).first().waitFor();
  await shot("modelo-inventor", { h: 1200 });
  await as("admin.arch");
  await module("Gobierno IA");
  await box.getByRole("button", { name: "Terminar la prueba" }).click();
  await notice.waitFor({ state: "detached" });
});

await step("kill-switch", async () => {
  await as("admin.arch");
  await module("Gobierno IA");
  const box = panel("property-uw-agent");
  await box.getByRole("button", { name: "Pausar" }).click();
  await box.getByText("En pausa").waitFor();
  await box.scrollIntoViewIfNeeded();
  await shot("gobierno-kill-switch", { of: main.locator("section[aria-label='Paso 2: Interpretación']"), h: 1600 });
  await workbench("carlos.qa");
  const id = await launch("Property auto-aprobable");
  await open(id, /^Equipo/);
  await main.getByText(/Kill Switch/).first().waitFor();
  await shot("kill-switch-cola");
  await module("Alertas");
  await main.getByText("property-uw-agent está en pausa").waitFor();
  await shot("alertas", { w: 1400, h: 500 });
  await as("nuria.gov");
  await module("Gobierno IA");
  await box.getByRole("button", { name: "Reactivar" }).click();
  await box.getByRole("button", { name: "Pausar" }).waitFor();
});

await step("permisos", async () => {
  await as("admin.arch");
  await page.goto(`${PORTAL}/policies`);
  await main.getByText("Alex Molina no tiene acceso a esta pantalla").waitFor();
  await shot("rol-sin-acceso", { w: 1300, h: 640 });
  await as("super.lectura");
  await module("Underwriter Workbench");
  await tab(/^Todos/);
  await main.locator("li:has(> button)", { hasText: "SOL-" }).filter({ hasText: "Pendiente de firma" }).last().click();
  await settle();
  await shot("superusuario", { sim: true, w: 1700, h: 960 });
  await module("Usuarios");
  await main.locator("tr", { hasText: "Ana García" }).waitFor();
  await shot("usuarios", { h: 1100 });
});

await step("tecnica", async () => {
  await workbench("super.lectura");
  const id = await launch("Property auto-aprobable");
  await answerOffer(id);
  await tab(/^Todos/);
  await item(id).getByText("Pendiente de firma").waitFor();
  const temporal = await context.newPage();
  await temporal.goto(`http://localhost:8233/namespaces/uw-property/workflows/${id}`);
  await temporal.getByText("BRK-").first().waitFor({ timeout: 20_000 });
  await temporal.waitForTimeout(2000);
  await shot("temporal", { target: temporal, h: 1100 });
  await temporal.close();

  const jaeger = await context.newPage();
  const found = await (await jaeger.goto("http://localhost:16686/api/traces?service=gateway&limit=100&lookback=1h")).json();
  const services = (t) => new Set(t.spans.map((s) => t.processes[s.processID].serviceName)).size;
  const richest = found.data.sort((a, b) => services(b) - services(a) || b.spans.length - a.spans.length)[0];
  await jaeger.goto(`http://localhost:16686/trace/${richest.traceID}`);
  await jaeger.waitForTimeout(2500);
  await shot("jaeger", { target: jaeger, w: 1500, h: 850 });
  await jaeger.close();
});

// Solo si está encendido (make langfuse).
const LANGFUSE = "http://localhost:3001";
await step("langfuse", async () => {
  const viewer = await context.newPage();
  const up = await viewer.goto(`${LANGFUSE}/auth/sign-in`).catch(() => null);
  if (!up) {
    console.log("  Langfuse está apagado: se queda la captura anterior");
    return viewer.close();
  }
  await page.bringToFront();
  await as("laura.claims");
  await module("Claims y Finanzas");
  await mail("12_claim_otro_formato.pdf", "Atlas Correduría");
  const id = await caseId("Correo aceptado");
  await viewer.bringToFront();
  await viewer.locator("input[name=email]").fill("demo@aip.local");
  await viewer.locator("input[name=password]").fill("langfuse-dev-only");
  await viewer.getByRole("button", { name: /sign in/i }).first().click();
  await viewer.waitForURL(/organization|project/);
  await viewer.waitForTimeout(15_000); // lo que tarda la lectura en llegar a Langfuse
  const trace = createHash("sha256").update(id).digest("hex").slice(0, 32); // como en backend/aip/langfuse.py
  await viewer.goto(`${LANGFUSE}/project/aip/traces/${trace}`);
  await viewer.getByText("claims-agent").first().click();
  await viewer.getByText("Assistant").first().waitFor();
  await shot("langfuse", { target: viewer, w: 1500, h: 900 });

  // Después de make comparar.
  await viewer.goto(`${LANGFUSE}/project/aip/experiments`);
  const runs = viewer.locator("table [role=checkbox]");
  await runs.nth(3).waitFor();
  for (const i of [1, 2, 3]) await runs.nth(i).click();
  await viewer.getByRole("button", { name: "Compare", exact: true }).click();
  await viewer.waitForTimeout(5000);
  await shot("langfuse-comparar", { target: viewer, w: 2000, h: 900 });
  await viewer.close();
});

await step("aprendizaje", async () => {
  await as("carlos.qa");
  await module("Underwriter Workbench");
  const id = await launch("Property con dos capitales");
  await openAsResponsible(id);
  await button("Corregir").click();
  await main.getByLabel("Suma asegurada").fill("640000");
  await button("La IA lo leyó mal").click();
  await shot("corregir-con-motivo", { of: main.locator("section", { has: page.getByRole("group", { name: "Por qué lo corriges" }) }).last() });
  await button("Guardar y recalcular").click();
  await toast("Datos corregidos").waitFor();
  await as("carlos.qa");
  await module("Aprendizaje");
  await button("Buscar fallos repetidos").click();
  await toast("Fallos repetidos sin propuesta").waitFor();
  const fault = main.locator("section", { has: page.getByRole("heading", { name: /«Suma total a cubrir»/ }) }).last();
  await fault.getByRole("button", { name: "Pedir una propuesta" }).click();
  await fault.getByRole("button", { name: "Examinar" }).click();
  await fault.getByText(/Con el cambio acierta (\d+) de \1 /).waitFor();
  await clearToasts();
  await shot("aprendizaje", { of: fault, w: 1300 });
  await as("marta.senior");
  await fault.getByRole("button", { name: "Aprobar", exact: true }).click();
  await fault.getByText("En los 30 días anteriores").waitFor();
  await clearToasts();
  await shot("aprendizaje-en-vigor", { of: fault });
});

// Con todo lo anterior ya hecho, para que haya algo que resumir.
await step("resumen", async () => {
  for (const [username, area, name] of [
    ["carlos.qa", "Suscripción", "resumen-suscripcion"],
    ["rosa.claims", "Siniestros", "resumen-siniestros"],
    ["pablo.finance", "Finanzas", "resumen-finanzas"],
  ]) {
    await as(username);
    await module("Resumen del área");
    await main.getByRole("heading", { name: `Resumen de ${area}` }).waitFor();
    await settle();
    await shot(name, { full: true, w: 1400, h: 900 });
  }
});

await step("integraciones", async () => {
  await as("marta.senior");
  await module("Underwriter Workbench");
  const id = await launch("Property auto-aprobable");
  await answerOffer(id);
  await simulator.locator("li", { hasText: "POL-" }).filter({ hasNotText: "POL-2026-1003" }).getByRole("button", { name: "Firmar", exact: true }).first().click();
  await toast("firmada en el PAS").waitFor();
  await module("Integraciones");
  await main.getByText("Lotes", { exact: true }).waitFor();
  await button("Ejecutar batch EIAC ahora").click();
  await toast("Lotes creados").waitFor();
  await clearToasts();
  await main.locator("tbody tr").nth(1).waitFor();
  await shot("integraciones", { w: 1400, h: 900 });
});

// Al final: borra datos y deja en la auditoría todo lo anterior.
await step("privacidad", async () => {
  await as("admin.arch");
  await module("Gobierno IA");
  await tab("Auditoría");
  await main.locator("tbody tr").nth(5).waitFor();
  await shot("auditoria");
  await tab("Privacidad");
  await main.getByRole("button", { name: "Borrar datos", disabled: false }).first().click();
  await button("Confirmar borrado").click();
  await main.getByText("Ilegible: la clave se destruyó").first().waitFor();
  await shot("derecho-al-olvido", { h: 800 });
});

await browser.close();
for (const f of failures) console.error(`\n${f}`);
process.exit(failures.length ? 1 : 0);
