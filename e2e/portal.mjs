// Recorre en un navegador el guion del README y guarda capturas en data/evidence.
// Falla si un paso no llega a su resultado o si la página lanza algún error.
import { chromium } from "playwright";

const PORTAL = "http://localhost:3000";
const OUT = process.env.EVIDENCE_DIR ?? "/evidence";
const rules = process.env.HOST_RULES;

const browser = await chromium.launch({ args: rules ? [`--host-resolver-rules=${rules}`] : [] });
const context = await browser.newContext({
  viewport: { width: 1600, height: 1000 },
  deviceScaleFactor: 2,
  locale: "es-ES",
});
const page = await context.newPage();
page.setDefaultTimeout(20_000);

const failures = [];
let current = "";
page.on("pageerror", (e) => failures.push(`${current}: error en la página: ${e.message}`));

const main = page.locator("main");
const simulator = page.getByRole("complementary", { name: "Simulador Demo" });
// Por su rótulo exacto: «Contesta a» sale delante si hay peticiones, y sus opciones también contienen «de».
const from = simulator.locator("label", { has: page.getByText("De", { exact: true }) }).locator("select");
const toast = (text) => page.locator("[aria-live] p", { hasText: text }).last();
const button = (name) => main.getByRole("button", { name }).first();
const row = (id) => main.locator("tr", { hasText: id }).first();
// Solo las filas de la lista: el historial de al lado también nombra el expediente.
const item = (id) => main.locator("li:has(> button)", { hasText: id });
const module = (name) =>
  page.getByRole("navigation", { name: "Módulos" }).getByRole("link", { name: new RegExp(`^${name}`) }).click(); // puede llevar contador
const as = async (username) => {
  await page.getByRole("combobox", { name: /^Usuario/ }).selectOption(username);
  await page.waitForLoadState("networkidle").catch(() => {});
};
const shot = async (name) => {
  await page.evaluate(() => scrollTo(0, 0));
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: true });
};
const caseId = async (text) => {
  const notice = toast(text);
  const id = (await notice.innerText()).match(/[A-Z]{3}-\d{4}-\d+/)?.[0];
  await page.locator("[aria-live] > div", { hasText: text }).last().getByRole("button", { name: "Cerrar aviso" }).click();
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
// Abre un expediente como la persona que lo lleva. El propio portal dice quién es.
const openAsResponsible = async (id) => {
  const mine = main.getByRole("tab", { name: /^Mi cola/ });
  await main.getByRole("tab", { name: /^Equipo/ }).click();
  await item(id).click();
  await main.getByText(`${id} · `).waitFor(); // el detalle, no la fila de la lista
  const decision = main.locator("section", { has: page.getByRole("heading", { name: /^Decisión/ }) });
  await decision.waitFor();
  const other = decision.getByText(/no puede decidir aquí|Ya has firmado/);
  if (await other.count()) {
    await decision.getByRole("button").first().click();
    await other.waitFor({ state: "detached" });
  }
  await mine.click();
  await item(id).click();
};
const gone = (locator) => locator.waitFor({ state: "detached" });

async function step(name, run) {
  current = name;
  const started = Date.now();
  try {
    await run();
    console.log(`OK     ${name} (${((Date.now() - started) / 1000).toFixed(1)} s)`);
  } catch (e) {
    failures.push(`${name}: ${e.message.split("\n").slice(0, 3).join(" ")}`);
    console.log(`FALLO  ${name}`);
    await shot(`fallo-${failures.length}`);
  }
}

await page.goto(PORTAL);
await as("ana.underwriter");
let issued;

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

await step("Correo de un bróker: oferta automática, otra franquicia, aceptada y firmada", async () => {
  await mail("01_property_auto_aprobable.pdf", "Norte Brokers");
  issued = await caseId("Correo aceptado");
  await main.getByText("Todos", { exact: true }).first().click();
  await item(issued).getByText("Oferta enviada").waitFor();
  await item(issued).click();
  await main.getByText("Riesgo dentro de apetito y datos verificados").waitFor();
  await main.getByRole("heading", { name: "Oferta 1" }).waitFor();
  await shot("01-correo-auto-aprobado");
  await answerOffer(issued, "Prefiere 500 € de franquicia");
  await main.getByRole("heading", { name: "Oferta 2" }).waitFor();
  await main.getByText("Ofertas anteriores").click();
  await main.getByText(/«Preferimos la franquicia de 500 euros/).waitFor();
  await shot("38-oferta-con-otra-franquicia");
  await answerOffer(issued, "Acepta", 2);
  await item(issued).getByText("Pendiente de firma").waitFor();
  // La 1003 se queda sin firmar: la necesita el siniestro que se rechaza por eso.
  const unsigned = simulator.locator("li", { hasText: "POL-" }).filter({ hasNotText: "POL-2026-1003" });
  await unsigned.getByRole("button", { name: "Firmar", exact: true }).first().click();
  await toast("firmada en el PAS").waitFor();
});

await step("Una condición no emite la póliza: la ve quien lleva el expediente, que registra la aceptación", async () => {
  const id = await launch("Property auto-aprobable");
  await answerOffer(id, "Pone una condición");
  await openAsResponsible(id);
  await main.getByText(/pone una condición/).first().waitFor();
  await shot("39-oferta-con-condicion");
  await main.getByLabel("Cómo lo sabes").fill("Le explico que el robo ya está cubierto y acepta");
  await button("El bróker acepta").click();
  await toast("Aceptación registrada").waitFor();
  await gone(item(id));
  await main.getByText("Todos", { exact: true }).first().click();
  await item(id).getByText("Pendiente de firma").waitFor();
  await as("ana.underwriter");
});

await step("Un cambio de la lista de Reglas: otra oferta sin que la vea una persona", async () => {
  const id = await launch("Property auto-aprobable");
  await main.getByText("Todos", { exact: true }).first().click();
  await item(id).getByText("Oferta enviada").waitFor();
  await item(id).click();
  await main.getByText("Si pide uno de estos cambios, recibe otra oferta").waitFor();
  await answerOffer(id, "Quita Cristales");
  await main.getByRole("heading", { name: "Oferta 2" }).waitFor();
  await main.getByText("Incendio, Agua, Robo", { exact: true }).waitFor();
  await main.getByText("Ofertas anteriores").click();
  await shot("41-oferta-con-un-cambio-del-broker");
  await answerOffer(id, "Acepta", 2);
  await item(id).getByText("Pendiente de firma").waitFor();
});

await step("Un correo suplantado y un remitente desconocido se rechazan", async () => {
  await simulator.getByLabel("Suplantado").check();
  await mail("01_property_auto_aprobable.pdf");
  await toast("falla DMARC").waitFor();
  await simulator.getByLabel("Suplantado").uncheck();
  await mail("01_property_auto_aprobable.pdf", "Remitente desconocido");
  await toast("no es un bróker registrado").waitFor();
  await from.selectOption({ label: "Atlas Correduría" });
});

await step("Preguntas al expediente: contesta con citas y no decide", async () => {
  const id = await launch("Life con un dato sin contestar");
  await main.getByRole("tab", { name: /^Esperando/ }).click();
  await item(id).click();
  const panel = main.locator("section", { has: page.getByRole("heading", { name: /^Pregunta a la IA/ }) }).last();
  await panel.getByRole("button", { name: "¿Qué falta?" }).click();
  const missing = panel.getByRole("article", { name: "¿Qué falta?" });
  await missing.getByText(/^Falta un dato imprescindible/).first().waitFor();
  await panel.getByLabel("Tu pregunta").fill("¿Debería aprobarlo?");
  await panel.getByRole("button", { name: "Preguntar", exact: true }).click();
  await panel.getByText("Eso lo decides tú").waitFor();
  await shot("39-preguntas");
  // Sigue en «Esperando»: preguntar no lo ha movido.
  await item(id).waitFor();
  await main.getByText("Esperando al bróker").first().waitFor();
});

await step("Confianza baja: la suscriptora corrige y aprueba", async () => {
  await mail("02_property_baja_confianza.pdf");
  const id = await caseId("Correo aceptado");
  await openAsResponsible(id);
  await button("Corregir datos").waitFor();
  await shot("02-confianza-baja");
  await button("Corregir datos").click();
  await main.getByLabel("Material de cubierta").fill("Hormigón");
  await button(/Guardar/).click();
  await main.getByText("Corregido a mano").waitFor();
  await button("Aprobar").click();
  await gone(item(id));
});

await step("Solicitud escrita en el correo, sin PDF: se lee en dos pasos y la confirma su responsable", async () => {
  await simulator.getByLabel("Rellenar con un ejemplo").selectOption("PROPERTY");
  const body = simulator.getByLabel("Texto del correo");
  // Un cliente nuevo: si ya tuviera otra solicitud abierta, el correo iría a «Correos sin asignar».
  const nif = `B${Date.now().toString().slice(-8)}`;
  await body.fill(`${(await body.inputValue()).replace(/[A-Z]\d{8}/, nif)}\n\nGracias por la rapidez.`);
  await simulator.scrollIntoViewIfNeeded();
  await shot("18-correo-sin-pdf");
  await simulator.getByRole("button", { name: "Enviar correo" }).click();
  const id = await caseId("Correo aceptado");
  await openAsResponsible(id);
  await main.getByText(/Llegó solo por correo, sin PDF/).first().waitFor();
  await main.getByText(/Ingesta: .*Interpretación: /).waitFor();
  await shot("19-lectura-de-un-correo");
  await button("Aprobar").click();
  await gone(item(id));
});

await step("Alta suma: dos firmas de personas distintas", async () => {
  const id = await launch("Property de alta suma (4 ojos)");
  await openAsResponsible(id);
  await button("Aprobar").click();
  await gone(item(id)); // pasa a la cola de otra persona
  await main.getByText("Ya has firmado").waitFor();
  await openAsResponsible(id);
  await button("Aprobar").click();
  await gone(item(id));
});

await step("Renovaciones: una sale sola, y cambiar condiciones o no renovar lo decide una persona", async () => {
  await as("ana.underwriter");
  await module("Renovaciones");
  const open = async (holder) => {
    await module("Renovaciones");
    const link = row(holder).getByRole("link", { name: /^Abrir REN-/ });
    const id = (await link.innerText()).replace("Abrir ", "");
    await link.click();
    await main.getByText(`${id} · `).waitFor();
    return id;
  };
  await row("Papelería Indautxu").getByText("Oferta enviada").waitFor(); // sin siniestros: nadie ha tenido que mirarla
  await row("Elena Robles").getByText("Esperando al bróker").waitFor(); // la póliza no guarda si fuma
  await shot("31-renovaciones");
  const changed = await open("Consultora Chamartín");
  await main.getByText("Siniestralidad del 79%").first().waitFor();
  await shot("32-renovacion-con-cambios");
  await openAsResponsible(changed);
  await button("Ofrecer la renovación").click();
  await gone(item(changed));
  await open("Consultora Chamartín");
  await main.getByRole("heading", { name: "Oferta 1" }).waitFor();
  await main.getByText("Ver el mensaje enviado").click();
  await main.getByText("La póliza no se renueva hasta que acepte").waitFor();
  await shot("33-renovacion-ofrecida");
  const ended = await open("Maderas Campillo");
  await openAsResponsible(ended);
  await button("Ofrecer la renovación").click();
  await toast("justifica por qué se renueva").waitFor();
  await main.getByLabel(/Justificación|Motivo/).first().fill("Tres siniestros en un año");
  await button(/^No renovar$/).click();
  await gone(item(ended));
  await module("Renovaciones");
  await row("Maderas Campillo").getByText("No se renueva").waitFor();
});

await step("QA: una discrepancia pasa a candidata del Golden Dataset", async () => {
  await as("carlos.qa");
  await simulator.getByLabel("Forzar muestra QA").check();
  const id = await launch("Property auto-aprobable");
  await simulator.getByLabel("Forzar muestra QA").uncheck();
  await answerOffer(id); // se inspecciona lo que se ha emitido
  await module("Inspección aleatoria");
  await button(`Inspeccionar ${id}`).click();
  await main.getByLabel("Discrepancia").check();
  await main.getByLabel("Categoría").selectOption("RATING");
  await main.getByLabel("Decisión correcta").selectOption("HUMAN_REVIEW");
  await main.locator("form textarea").fill(`Pedía inspección previa (${id})`);
  await shot("03-qa-sampling");
  await main.locator("form button[type=submit]").click();
  await main.locator("tr", { hasText: `Pedía inspección previa (${id})` }).waitFor();
});

await step("Golden Dataset: Carlos guarda un caso raro sin datos personales y luego lo retira", async () => {
  await as("carlos.qa");
  await module("Underwriter Workbench");
  const id = await launch("Property con confianza baja");
  await main.getByRole("tab", { name: /^Equipo/ }).click();
  await item(id).click();
  await button("Guardar en el Golden Dataset").click();
  const form = main.getByRole("form", { name: "Guardar en el Golden Dataset" });
  await form.getByLabel("Qué tiene de raro").fill("Cubierta renovada solo en parte");
  await form.getByLabel("Decisión que debería salir").selectOption("HUMAN_REVIEW");
  await form.getByRole("button", { name: "Ver cómo queda" }).click();
  await main.getByText("La versión activa ya acierta este caso").waitFor();
  const pages = await main.locator("mark").first().locator("xpath=ancestor::div[2]").innerText();
  if (/Frío|B29660062|Lumière/.test(pages)) throw new Error("El texto anonimizado lleva datos personales");
  await shot("16-guardar-caso");
  await main.getByLabel("He leído el texto").check();
  await button("Guardar caso").click();
  const saved = (await toast("guardado en el Golden Dataset").innerText()).match(/S\d+/)[0];
  await module("Inspección aleatoria");
  await button(`Ver ${saved}`).click();
  await shot("17-casos-guardados");
  await main.getByLabel("Motivo para retirarlo").fill("Prueba del recorrido");
  await button("Retirar y borrar").click();
  await gone(button(`Ver ${saved}`));
});

await step("Falta un dato: se pide solo, el bróker contesta y Ana confirma", async () => {
  await as("ana.underwriter");
  await module("Underwriter Workbench");
  const id = await launch("Life con un dato sin contestar");
  await main.getByText(/^Esperando/).first().click();
  await item(id).click();
  await main.getByText(/Petición automática/).waitFor();
  await shot("13-peticion-al-broker");
  await simulator.getByLabel("Contesta a").selectOption(id);
  await simulator.getByLabel("Texto del correo").fill("Fumador: No");
  await simulator.getByRole("button", { name: "Enviar correo" }).click();
  await caseId("Correo aceptado");
  await openAsResponsible(id);
  await main.getByText(/Respuesta del bróker: confirma/).first().waitFor();
  await shot("14-respuesta-del-broker");
  await button("Aprobar").click();
  await gone(item(id));
});

await step("Un correo sin referencia: se une por el DNI o lo asigna Ana", async () => {
  const dni = `${Date.now().toString().slice(-8)}K`;
  const write = async (text) => {
    await simulator.getByLabel("Asunto").fill("Datos de mi cliente");
    await simulator.getByLabel("Texto del correo").fill(text);
    await simulator.getByRole("button", { name: "Enviar correo" }).click();
  };
  await write(
    `Seguro de vida\nNuestra referencia: AT-${dni.slice(2, 7)}\nTomador: Marina Soler\nPersona asegurada: Marina Soler\nNIF/CIF: ${dni}\nEdad: 40\nProfesión: Docente\n` +
      "Índice de masa corporal: 22\nAntecedentes médicos: Ninguno\nCapital asegurado: 100.000 EUR",
  );
  const id = await caseId("Correo aceptado");
  await main.getByText("Todos", { exact: true }).first().click();
  await item(id).getByText("Marina Soler").waitFor(); // hasta que se lee, nadie sabe de qué cliente es
  await write(`Sobre mi cliente con DNI ${dni}: ya os llamo mañana.`);
  await toast("Correos sin asignar").waitFor();
  await module("Correos sin asignar");
  const mail = main.locator("section[aria-label^='Correo MAIL-']");
  await main.locator("button[aria-pressed]").last().click();
  await mail.getByText(`DNI ${dni}`).waitFor();
  await mail.getByText(id).waitFor();
  await shot("23-correos-sin-asignar");
  await mail.getByRole("button", { name: "Unir a este" }).click();
  await toast(`Correo unido a ${id}`).waitFor();
  await module("Pólizas");
  await main.getByText("Referencia interna del PAS").waitFor();
  await shot("24-referencias-de-la-poliza");
  await module("Underwriter Workbench");
});

await step("Varios documentos: el que falta sale del cuestionario, y dos solicitudes las reparte cada área", async () => {
  const add = (name) => simulator.getByLabel("Añadir otro documento").selectOption(name);
  // Los casos preparados eligen bróker al azar, y si el mismo cliente espera un dato con ese bróker, el correo va con
  // razón a «Correos sin asignar». Solo estorban las peticiones de Life: las de otros ramos son de empresas.
  // La renovación que espera un dato es de otra clienta, así que no cuenta.
  const mailbox = await (await page.waitForResponse((r) => r.url().endsWith("/sim/mailbox") && r.ok())).json();
  const free = ["Atlas Correduría", "Norte Brokers", "Mediación Sur"].find((name) => {
    const { address } = mailbox.senders.find((s) => s.name === name);
    return !mailbox.requests.some((r) => r.sender === address && r.labels.includes("Fumador") && !r.case_id.startsWith("REN-"));
  });
  if (!free) throw new Error("Todos los brókers tienen peticiones de Life abiertas: empieza con make reset");
  await mail("19_life_con_cuestionario.pdf", free); // el simulador ya le añade su cuestionario y las condiciones
  const id = await caseId("Correo aceptado");
  await openAsResponsible(id);
  const papers = main.getByRole("list", { name: "Documentos del expediente" });
  await papers.getByText(/^Aporta: /).waitFor();
  await papers.getByText("Se guarda, pero no se lee").waitFor();
  await papers.getByRole("button", { name: /Documento médico/ }).click();
  await page.waitForLoadState("networkidle").catch(() => {});
  await shot("25-varios-documentos");
  await main.locator("textarea").last().fill("Prueba del recorrido");
  await button("Rechazar").click();
  await gone(item(id));

  await as("super.lectura"); // el simulador completo, para adjuntar documentos de dos áreas
  await simulator.getByLabel("PDF adjunto").selectOption("19_life_con_cuestionario.pdf");
  await add("06_claim_normal.pdf");
  await simulator.getByRole("button", { name: "Enviar correo" }).click();
  await toast("Correos sin asignar").waitFor();
  const confirm = async (who, mine, theirs) => {
    await as(who);
    await module("Correos sin asignar");
    await main.locator("button[aria-pressed]", { hasText: "solicitudes distintas" }).last().click();
    await main.getByLabel(`Destino de ${mine}`).waitFor();
    if (await main.getByText(theirs).count()) throw new Error(`${who} ve ${theirs}`);
    await page.waitForLoadState("networkidle").catch(() => {});
    await shot(`26-repartir-${who.split(".")[0]}`);
    await button("Confirmar el reparto").click();
    await toast("Documentos repartidos").waitFor();
  };
  await confirm("ana.underwriter", "19b_cuestionario_medico.pdf", "06_claim_normal.pdf");
  await confirm("laura.claims", "06_claim_normal.pdf", "19b_cuestionario_medico.pdf");
  await as("ana.underwriter");
  await module("Underwriter Workbench");
});

await step("El dato está con otras palabras: Ana lo ve en el documento", async () => {
  const id = await launch("Life con un dato escrito en otro sitio");
  await openAsResponsible(id);
  await main.getByRole("heading", { name: "Datos que faltan" }).waitFor();
  await button("Ver en el documento").click();
  await shot("15-dato-en-otro-sitio");
  await main.getByLabel("Fumador", { exact: true }).selectOption("no");
  await button("Guardar y recalcular").click();
  await gone(main.getByRole("heading", { name: "Datos que faltan" }));
  await button("Aprobar").click();
  await gone(item(id));
});

await step("Equipo: Life no llega a quien no tiene límite, y un sénior lo reasigna", async () => {
  await as("carlos.qa");
  await module("Equipo");
  await main.locator("tr", { hasText: "Carlos Ruiz" }).getByText("Sin autorización").first().waitFor();
  await shot("18-equipo");
  await module("Underwriter Workbench");
  const id = await launch("Life fuera de la edad de contratación");
  await main.getByRole("tab", { name: /^Equipo/ }).click();
  await item(id).click();
  await main.getByText(/Propuesta de rechazo/).first().waitFor();
  await main.getByText("Carlos Ruiz no puede decidir aquí").waitFor();
  if (await main.getByRole("button", { name: "Reasignar" }).count()) throw new Error("Carlos puede reasignar en Life");
  await as("marta.senior");
  await button("Reasignar").click();
  const form = main.getByRole("form", { name: "Reasignar expediente" });
  await form.getByLabel("Motivo").fill("Prueba del recorrido");
  await shot("19-reasignar");
  await form.getByRole("button", { name: "Guardar" }).click();
  await toast("reasignado").waitFor();
  await main.getByText("Reasignado a otra persona").waitFor();
  await openAsResponsible(id);
  await main.locator("textarea").last().fill("Edad fuera de contratación");
  await button("Rechazar").click();
  await gone(item(id));
});

await step("Gobierno IA quita y devuelve un límite", async () => {
  await as("admin.arch");
  await module("Equipo");
  const form = main.getByRole("form", { name: "Cambiar un límite" });
  const set = async (amount, reason) => {
    await form.getByLabel("Persona").selectOption("ana.underwriter");
    await form.getByLabel("Área").selectOption("LIFE");
    await form.getByLabel("Límite").fill(amount);
    await form.getByLabel("Motivo").fill(reason);
    await form.getByRole("button", { name: "Guardar límite" }).click();
  };
  const ana = main.locator("tr", { hasText: "Ana García" });
  await set("0", "Prueba del recorrido");
  await ana.getByText("Sin autorización").waitFor();
  await set("500.000", "Vuelta al límite anterior");
  await gone(ana.getByText("Sin autorización"));
});

await step("Siniestro de bajo importe pagado sin intervención", async () => {
  await as("laura.claims");
  await module("Claims y Finanzas");
  const id = await launch("Siniestro con pago automático");
  await row(id).getByText("Pagado").waitFor();
});

await step("Factura duplicada a SIU y póliza sin firmar rechazada", async () => {
  const fraud = await launch("Siniestro fraudulento (SIU)");
  const unsigned = await launch("Siniestro sobre póliza sin firmar");
  await row(unsigned).getByText("Rechazado").waitFor();
  await row(fraud).getByText(/SIU/).waitFor();
  await button(`Abrir ${fraud}`).click();
  await main.getByText(/ya presentada|duplicada/i).first().waitFor();
  await shot("04-siniestro-siu");
});

await step("Siniestro por encima del límite: Laura no lo aprueba, Hugo sí", async () => {
  const id = await launch("Siniestro a tramitador");
  await button(`Abrir ${id}`).click();
  await main.getByText(/Puedes aprobar hasta 5.000,00/).waitFor();
  if (await button("Aprobar").isEnabled()) throw new Error("Laura puede aprobar por encima de su límite");
  await shot("19-limite-siniestros");
  await button("Hugo Rivas").click();
  await button("Aprobar").click();
  await row(id).getByText(/Pago en curso|Pagado/).waitFor();
});

await step("Pago a 4 ojos con dos firmantes de Finanzas", async () => {
  const id = await launch("Siniestro con pago a 4 ojos");
  await as("david.finance1");
  await main.getByText(/^Pagos/).first().click();
  await row(id).getByText("0 de 2 firmas").waitFor();
  await row(id).getByRole("button").click();
  await button("Firmar pago").click();
  await main.getByText("Ya has firmado").waitFor();
  await shot("05-pago-4-ojos");
  await button("Elena Prat").click();
  await button("Firmar pago").click();
  await row(id).getByText("Pagado").waitFor();
});

await step("Historial de una póliza y de su siniestro", async () => {
  await main.getByText("Orden de pago creada desde el siniestro").waitFor();
  await main.getByText("Elena Prat").first().waitFor();
  await main.getByRole("link", { name: /Ver todo el historial de la póliza/ }).click();
  await main.getByRole("heading", { name: "Pólizas" }).waitFor();
  await as("super.lectura");
  await button(/^Persona \(/).click();
  await main.locator("ol li", { hasText: "Elena Prat" }).first().waitFor();
  await button(/^Todos \(/).click();
  await shot("12-historial-poliza");
  await as("david.finance1");
  await module("Claims y Finanzas");
  await main.getByText(/^Pagos/).first().click();
});

await step("El banco pierde la respuesta y no paga dos veces", async () => {
  await simulator.getByRole("button", { name: "Perder la próxima respuesta" }).click();
  const id = await launch("Siniestro con pago automático");
  const transfer = main.locator("tr", { hasText: "TRX-" }).filter({ hasText: id });
  await transfer.waitFor();
  if ((await transfer.count()) !== 1) throw new Error("hay más de una transferencia");
});

await step("Prima en tránsito confirmada y descuadre a Finanzas", async () => {
  await main.getByText(/^Primas/).first().click();
  const transit = await launch("Prima en tránsito");
  await row(transit).getByText("En tránsito").first().waitFor();
  const amount = (await row(transit).innerText()).match(/[\d.]+,\d{2}/)[0];
  const credit = simulator.locator("li", { hasText: amount });
  await credit.getByRole("button", { name: "Confirmar", exact: true }).click();
  await row(transit).getByText("Cobro confirmado").waitFor();
  const mismatch = await launch("Prima con descuadre (-150 EUR)");
  await row(mismatch).getByText("Descuadre").waitFor();
  await row(mismatch).getByRole("button").click();
  await shot("06-prima-descuadre");
});

await step("Kill Switch: Property pasa a cola humana al instante", async () => {
  await as("admin.arch");
  await module("Gobierno IA");
  const panel = main.locator("section", { hasText: "property-uw-agent" }).last();
  await panel.getByRole("button", { name: "Pausar" }).click();
  await panel.getByText("En pausa").waitFor();
  await shot("07-kill-switch");
  await as("carlos.qa");
  const id = await launch("Property auto-aprobable");
  await module("Underwriter Workbench");
  await main.getByRole("tab", { name: /^Equipo/ }).click();
  await item(id).getByText(/Kill Switch/).waitFor();
  await as("nuria.gov");
  await module("Gobierno IA");
  await panel.getByRole("button", { name: "Reactivar" }).click();
  await panel.getByRole("button", { name: "Pausar" }).waitFor();
});

await step("La Ingesta se evalúa por separado, formato a formato", async () => {
  await as("admin.arch");
  await module("Gobierno IA");
  const panel = main.locator("section", { hasText: "ingestion-agent" }).last();
  await panel.getByRole("button", { name: "Nuevo borrador" }).click();
  await panel.getByLabel("Notas del cambio").fill("Prueba del recorrido");
  await panel.getByRole("button", { name: "Crear borrador" }).click();
  const draft = panel.locator("tr", { hasText: "Borrador" }).first();
  await draft.getByRole("button", { name: "Evaluar" }).click();
  await draft.getByText(/Correo sin PDF: \d+ de \d+ datos/).waitFor();
  await shot("20-ingesta-por-formato");
});

await step("La Clasificación se evalúa tipo a tipo", async () => {
  const panel = main.locator("section", { hasText: "classification-agent" }).last();
  await panel.getByRole("button", { name: "Nuevo borrador" }).click();
  await panel.getByLabel("Notas del cambio").fill("Prueba del recorrido");
  await panel.getByRole("button", { name: "Crear borrador" }).click();
  const version = (await toast(/Borrador v\d+ creado/).innerText()).match(/v\d+/)[0];
  const draft = panel.locator("tr", { hasText: version }).first();
  await draft.getByRole("button", { name: "Evaluar" }).click();
  await draft.getByText(/Documento médico: \d+ de \d+/).waitFor();
  await shot("27-clasificacion-por-tipo");
});

await step("Reglas: se cambian con formularios, se prueban y las aprueba otra persona", async () => {
  const publish = async (change, notes, name) => {
    await as("carlos.qa");
    await module("Reglas");
    await main.getByRole("tab", { name: "Reglas", exact: true }).click();
    await button("Cambiar las reglas").click();
    const editor = main.getByRole("form", { name: "Editor de reglas" });
    await change(editor);
    await editor.getByRole("button", { name: "Probar los casos" }).click();
    await toast(/^Coinciden/).waitFor();
    if (name) await shot(name);
    await editor.getByLabel("Notas del cambio").fill(notes);
    await editor.getByRole("button", { name: "Guardar borrador" }).click();
    const version = (await toast(/Borrador v\d+/).innerText()).match(/v\d+/)[0];
    const shown = async () => {
      await main.getByRole("tab", { name: "Versiones", exact: true }).click();
      await main.getByRole("button", { name: `Ver ${version}`, exact: true }).click();
    };
    await shown();
    await button("Evaluar").click();
    await main.getByRole("heading", { name: new RegExp(`Evaluación de ${version}`) }).waitFor();
    if (name) await shot(`${name}-evaluacion`);
    await as("marta.senior");
    await shown();
    await button("Aprobar").click();
    await main.locator("tr", { hasText: version }).first().getByText("En vigor").waitFor();
  };
  const franchise = (value) => async (editor) => {
    await editor.getByRole("tab", { name: "Property", exact: true }).click();
    await editor.getByLabel("Franquicia (EUR)").fill(value);
  };
  await as("carlos.qa");
  const open = await launch("Property con confianza baja");
  await publish(franchise("200"), "Franquicia de 200 EUR", "10-reglas-editor");
  // El expediente que ya estaba abierto conserva las suyas hasta que alguien con permiso lo cambia.
  await as("carlos.qa");
  await module("Underwriter Workbench");
  await main.getByRole("tab", { name: /^Equipo/ }).click();
  await item(open).click();
  await main.getByLabel("Motivo para usar las reglas en vigor").fill("El cliente pide la franquicia nueva");
  await shot("31-expediente-reglas-anteriores");
  await button("Usar las reglas en vigor").click();
  await main.getByText("Expediente pasado a otra versión de reglas").first().waitFor();
  await publish(franchise("150"), "Vuelta a los valores anteriores");
  await main.getByRole("tab", { name: "Reglas", exact: true }).click();
  await main.getByRole("tab", { name: "Property", exact: true }).click();
  await shot("29-reglas");
});

await step("Reglas: una herramienta se quita y se vuelve a añadir con su fichero", async () => {
  await as("carlos.qa");
  await module("Reglas");
  await main.getByRole("tab", { name: "Herramientas", exact: true }).click();
  await main.getByText("http://catastro:8010/consulta").waitFor();
  await shot("42-reglas-herramientas");
  await button("Cambiar las reglas").click();
  const editor = main.getByRole("form", { name: "Editor de reglas" });
  await editor.getByRole("button", { name: "Quitar la herramienta" }).click();
  await editor.getByRole("tab", { name: "Herramientas", exact: true }).waitFor({ state: "detached" });
  await editor.getByRole("button", { name: "Añadir una herramienta" }).click();
  const file = (text) => ({ name: "herramienta.yaml", mimeType: "text/yaml", buffer: Buffer.from(text) });
  const tool = `id: solvencia
nombre: Solvencia
descripcion: Puntuación de riesgo de una empresa
url: https://solvencia.example.com/consulta
clave: sí
recibe: {nif: texto}
devuelve:
  - {id: puntuacion_solvencia, etiqueta: Puntuación de solvencia, tipo: numero}
ejemplos:
  - envia: {nif: B12345674}
    responde: {puntuacion_solvencia: 72}
  - envia: {nif: B00000000}
`;
  const input = editor.getByLabel("Fichero de la herramienta");
  await input.setInputFiles(file(tool.replace("https", "http")));
  await editor.getByText(/la url empieza por https/).waitFor();
  await input.setInputFiles(file(tool));
  await editor.getByText("Ninguno todavía").waitFor();
  await editor.getByRole("tab", { name: "Property", exact: true }).click();
  await editor.getByLabel("Solvencia").selectOption({ label: "Con NIF del tomador" });
  await editor.getByRole("tab", { name: "Herramientas", exact: true }).click();
  await editor.getByText("Property", { exact: true }).last().waitFor();
  await shot("43-herramienta-nueva");
  // Nada se guarda: el servicio no existe.
  page.once("dialog", (d) => d.accept());
  await editor.getByRole("button", { name: "Cerrar el editor" }).click();
  await editor.waitFor({ state: "detached" });
});

await step("Reglas: se explica cómo se lee un campo, se prueba con un PDF y se evalúa", async () => {
  await as("carlos.qa");
  await module("Reglas");
  await main.getByRole("tab", { name: "Reglas", exact: true }).click();
  await button("Cambiar las reglas").click();
  const editor = main.getByRole("form", { name: "Editor de reglas" });
  await editor.getByRole("tab", { name: "Ciber", exact: true }).click();
  const field = editor.getByRole("listitem", { name: "Campo propio 2", exact: true });
  await field.getByText("Cómo lee la IA el campo 2").click();
  await field.getByLabel("También aparece como").fill("cifra de negocio");
  await field.getByLabel("Cómo leerlo").fill("La del último ejercicio cerrado.");
  const trial = editor.locator("section", { has: page.getByRole("heading", { name: "Probar lectura" }) }).last();
  await trial.getByLabel("Solicitud para probar (PDF)").setInputFiles(await cyberPdf());
  await trial.getByRole("button", { name: "Probar lectura" }).click();
  await trial.locator("tr", { hasText: "Facturación anual" }).getByText("1.200.000,00").waitFor();
  await trial.getByText("El lector simulado no tiene en cuenta: cómo leerlo en Facturación anual").waitFor();
  await shot("36-probar-lectura");
  await editor.getByLabel("Notas del cambio").fill("Cómo se lee la facturación");
  await editor.getByRole("button", { name: "Guardar borrador" }).click();
  // Por las notas y no por el aviso: puede quedar a la vista el del borrador del recorrido anterior.
  await main.getByRole("tab", { name: "Versiones", exact: true }).click();
  await main.locator("tr", { hasText: "Cómo se lee la facturación" }).first().getByRole("button", { name: /^Ver v\d+$/ }).click();
  await button("Evaluar").click();
  await main.getByText("Sin medir: cómo leerlo").waitFor();
  await main.getByText("el lector simulado no lee las indicaciones de Facturación anual").first().waitFor();
  await shot("37-indicaciones-evaluadas");
});

await step("Aprendizaje: lo que se corrige una y otra vez se arregla con dos personas y se puede quitar", async () => {
  await as("carlos.qa");
  await module("Underwriter Workbench");
  const id = await launch("Property con dos capitales");
  await openAsResponsible(id);
  await button("Corregir").click();
  await main.getByLabel("Suma asegurada").fill("640000");
  await button("La IA lo leyó mal").click();
  await shot("38-motivo-de-la-correccion");
  await button("Guardar y recalcular").click();
  await toast("Datos corregidos").waitFor();

  await as("carlos.qa");
  await module("Aprendizaje");
  await button("Buscar fallos repetidos").click();
  await toast("Fallos repetidos sin propuesta").waitFor();
  const fault = main.locator("section", { has: page.getByRole("heading", { name: /«Suma total a cubrir»/ }) }).last();
  const few = main.locator("section", { has: page.getByRole("heading", { name: /«Entrada en vigor»/ }) }).last();
  await few.getByText("Hay 3 de las 5 correcciones que hacen falta").waitFor();
  await fault.getByRole("button", { name: "Pedir una propuesta" }).click();
  await fault.getByText("El cambio que se propone").waitFor();
  await fault.getByRole("button", { name: "Examinar" }).click();
  await fault.getByText(/Con el cambio acierta (\d+) de \1 /).waitFor();
  await fault.getByText("4 ojos: aprueba una persona distinta").waitFor();
  await shot("39-aprendizaje");
  await as("marta.senior");
  await fault.getByRole("button", { name: "Aprobar", exact: true }).click();
  await fault.getByText("En los 30 días anteriores").waitFor();
  await shot("40-aprendizaje-en-vigor");
  await fault.getByRole("button", { name: "Quitar este cambio" }).click();
  const version = (await toast("creado sin este cambio").innerText()).match(/v\d+/)[0];
  const shown = async () => {
    await page.goto(`${PORTAL}/rules?version=${version}`);
    await main.getByRole("heading", { name: new RegExp(version) }).first().waitFor();
  };
  await page.waitForFunction(() => localStorage.getItem("aip-user") === "marta.senior"); // antes de recargar
  await shown();
  await button("Evaluar").click();
  await main.getByRole("heading", { name: new RegExp(`Evaluación de ${version}`) }).waitFor();
  await as("carlos.qa");
  await page.waitForFunction(() => localStorage.getItem("aip-user") === "carlos.qa");
  await shown();
  await button("Aprobar").click();
  await main.locator("tr", { hasText: version }).first().getByText("En vigor").waitFor();
  await module("Aprendizaje");
  await fault.getByText("Cambio quitado").waitFor();
});

await step("Ciber: se aprueba solo con sus consultas, y el siniestro se paga sin la franquicia", async () => {
  await as("ana.underwriter");
  await module("Underwriter Workbench");
  const id = await launch("Ciber auto-aprobable");
  await main.getByRole("tab", { name: /^Todos/ }).click();
  await item(id).click();
  await main.getByText("Filtraciones de credenciales conocidas").waitFor();
  await main.getByText("Prima calculada por reglas").waitFor();
  await shot("32-ciber");
  await as("laura.claims");
  await module("Claims y Finanzas");
  const claim = await launch("Siniestro de Ciber con su factura");
  await row(claim).getByText("Pagado").waitFor();
});

await step("Reglas: un ramo nuevo entero, creado con formularios y sin programar", async () => {
  const editor = main.getByRole("form", { name: "Editor de reglas" });
  // Con la etiqueta exacta, tenga o no una ayuda debajo.
  const control = (label) =>
    editor
      .locator("label", { has: page.locator(`span:text-is("${label}")`) })
      .locator("input, select")
      .or(editor.getByLabel(label, { exact: true }))
      .first();
  const set = (label, value) => control(label).fill(String(value));
  const pick = (label, value) => control(label).selectOption(value);
  const press = (name) => editor.getByRole("button", { name, exact: true }).click();
  const publish = async () => {
    await press("Guardar borrador");
    const version = (await toast(/Borrador v\d+/).innerText()).match(/v\d+/)[0];
    const shown = async () => {
      await main.getByRole("tab", { name: "Versiones", exact: true }).click();
      await main.getByRole("button", { name: `Ver ${version}`, exact: true }).click();
    };
    await shown();
    await button("Evaluar").click();
    await main.getByRole("heading", { name: new RegExp(`Evaluación de ${version}`) }).waitFor();
    for (const [who, name] of [["marta.senior", "Marta"], ["rosa.claims", "Rosa"]]) {
      await as(who);
      await module("Reglas");
      await shown();
      await button("Aprobar").click();
      await main.getByText(`Aprobado por ${name}`).waitFor();
    }
    await main.locator("tr", { hasText: version }).first().getByText("En vigor").waitFor();
  };
  await as("carlos.qa");
  await module("Reglas");
  await main.getByRole("tab", { name: "Reglas", exact: true }).click();
  await button("Cambiar las reglas").click();
  await press("Añadir un ramo");
  await set("Nombre del ramo nuevo", "Mascotas");
  await press("Añadir");
  await set("Qué cubre", "Gastos veterinarios y daños a terceros de un animal de compañía");
  await set("Títulos con los que se reconoce", "seguro para mi mascota");
  await press("Añadir campo");
  await set("Etiqueta del campo 1", "Vacunas al día");
  await pick("Tipo del campo 1", "si_no");
  await press("Añadir campo");
  await set("Etiqueta del campo 2", "Edad del animal");
  await pick("Tipo del campo 2", "numero");
  await press("Añadir criterio");
  await pick("Criterio 1, todas 1: dato", "vacunas_al_dia");
  await pick("Criterio 1, todas 1: valor", "no");
  await set("Motivo del criterio 1", "No tiene las vacunas al día");
  await press("Añadir paso");
  await set("Nombre del paso 1", "Edad del animal");
  await pick("Clase del paso 1", "tasa_por_mil");
  await pick("Dato del paso 1", "edad_del_animal");
  await set("Edad del animal: tramo 1, menor que", 8);
  await set("Edad del animal: tramo 1, vale", 20);
  await set("Edad del animal: resto", 35);
  await set("Prima mínima (EUR)", 60);
  await set("Recargo por cobertura añadida", 0.1);
  await set("Perfil medio desde", 1.2);
  await set("Perfil alto desde", 1.6);
  await set("Suma asegurada que se puede aprobar sin una persona (EUR)", 10000);
  await set("Dos firmas por encima de (EUR)", 30000);
  await set("Coberturas", "Veterinario, Daños a terceros");
  await set("Franquicia (EUR)", 50);
  await press("Añadir límite");
  await pick("Cobertura con límite 1", "Veterinario");
  await set("Límite de la cobertura 1", 1200);
  await press("Añadir caso");
  await set("Título del caso 1", "Perro joven y vacunado");
  await editor.getByText(/^Datos del caso 1/).click();
  await set("Suma asegurada (caso 1)", 5000);
  await pick("Vacunas al día (caso 1)", "sí");
  await set("Edad del animal (caso 1)", 3);
  await set("Prima esperada del caso 1", 100);
  // Cada criterio necesita un caso que lo pruebe: sin él, la evaluación no se supera.
  await press("Añadir caso");
  await set("Título del caso 2", "Sin vacunar");
  await pick("Decisión esperada del caso 2", "revisar");
  await editor.getByText(/^Datos del caso 2/).click();
  await set("Suma asegurada (caso 2)", 5000);
  await pick("Vacunas al día (caso 2)", "no");
  await set("Edad del animal (caso 2)", 3);
  await shot("33-ramo-nuevo");
  await editor.getByRole("tab", { name: "Siniestros de Mascotas" }).click();
  await set("Importe a pagar que se puede aprobar sin una persona (EUR)", 600);
  await press("Añadir tipo");
  await set("Tipo de siniestro 1", "veterinario");
  await pick("Cobertura del tipo 1", "Veterinario");
  await editor.getByLabel("Exigir factura en el tipo 1").check();
  await press("Añadir tipo");
  await set("Tipo de siniestro 2", "mordedura");
  await pick("Cobertura del tipo 2", "Daños a terceros");
  await press("Añadir caso");
  await set("Título del caso 1", "Consulta con factura");
  await editor.getByText(/^Datos del caso 1/).click();
  await set("Importe a pagar (caso 1)", 150);
  await press("Probar los casos");
  await toast(/^Coinciden/).waitFor();
  await shot("34-siniestros-del-ramo-nuevo");
  await publish();

  // Con el ramo en vigor, Gobierno IA dice quién puede decidirlo.
  await as("admin.arch");
  await module("Equipo");
  await main.getByRole("columnheader", { name: "Mascotas" }).waitFor();
  const limit = main.getByRole("form", { name: "Cambiar un límite" });
  await limit.getByLabel("Persona").selectOption("marta.senior");
  await limit.getByLabel("Área").selectOption("MASCOTAS");
  await limit.getByLabel(/^Límite/).fill("50000");
  await limit.getByLabel("Motivo").fill("Responsable del ramo nuevo");
  await limit.getByRole("button", { name: "Guardar límite" }).click();
  await toast("en Mascotas").waitFor();
  await shot("35-equipo-con-ramos");

  // Se retira para que el guion se pueda repetir. Ya lo aprueba quien tiene límite en él.
  await as("carlos.qa");
  await module("Reglas");
  await main.getByRole("tab", { name: "Reglas", exact: true }).click();
  await button("Cambiar las reglas").click();
  await editor.getByRole("tab", { name: "Mascotas", exact: true }).click();
  await press("Quitar el ramo");
  await publish();
});

await step("Reglas: la IA propone a partir de un manual y una persona elige", async () => {
  await main.getByRole("tab", { name: "Desde un manual", exact: true }).click();
  const text = "1. Multirriesgo Property\n\nLa franquicia general es de 180 euros. Los hoteles llevan una tasa del 1,75 por mil.\n";
  await main.getByLabel("Manual (PDF, TXT o MD)").setInputFiles({ name: "manual.md", mimeType: "text/markdown", buffer: Buffer.from(text) });
  await button("Leer el manual").click();
  await main.getByText("«Los hoteles llevan una tasa del 1,75 por mil.»").waitFor();
  await shot("30-reglas-manual");
  await button("Crear borrador con lo elegido").click();
  await toast(/Borrador v\d+/).waitFor();
  await as("admin.arch");
  await module("Gobierno IA");
});

await step("Lecturas: un formato distinto se compara con el PDF y se corrige", async () => {
  await as("laura.claims");
  await module("Lecturas");
  const id = await launch("Siniestro en otro formato");
  await item(id).getByRole("button").click();
  await main.getByText("Lo que se ha entendido").waitFor();
  await main.locator("h2", { hasText: "Logística Guadalhorce SL" }).waitFor();
  await main.getByRole("button", { name: /Importe reclamado/ }).click();
  await main.getByLabel("Importe reclamado está mal leído").check();
  await main.getByLabel("Valor correcto de Importe reclamado").fill("400,00 EUR");
  await page.waitForLoadState("networkidle").catch(() => {});
  await shot("11-lecturas");
  await button("Registrar 1 dato mal leído").click();
  await toast("Lectura revisada").waitFor();
  await main.getByText("Revisada por Laura Medina").waitFor();
  await main.getByText("Mal leído: Importe reclamado").first().waitFor();
  await as("admin.arch");
  await module("Gobierno IA");
});

await step("Cada persona ve solo lo suyo y el superusuario lo ve todo", async () => {
  const menu = async () => page.getByRole("navigation", { name: "Módulos" }).getByRole("link").allInnerTexts();
  const names = (await menu()).map((t) => t.replace(/\d+$/, "").trim());
  if (names.includes("Pólizas") || !names.includes("Gobierno IA")) throw new Error(`Menú de Alex: ${names}`);
  if (await simulator.count()) throw new Error("Alex ve el simulador");
  await shot("20-menu-de-alex");
  await page.goto(`${PORTAL}/policies`);
  await main.getByText("Alex Molina no tiene acceso a esta pantalla").waitFor();
  await shot("21-sin-acceso");
  await as("super.lectura");
  await main.getByRole("heading", { name: "Pólizas" }).waitFor();
  if ((await menu()).length !== 15) throw new Error("Al superusuario le faltan pantallas");
  await module("Underwriter Workbench");
  await main.getByText(/^Todos/).first().click();
  await item(issued).click();
  await main.getByText("Riesgo dentro de apetito y datos verificados").waitFor();
  await shot("22-superusuario");
  await module("Gobierno IA");
  await main.getByText("property-uw-agent").first().waitFor();
  if (await main.getByRole("button", { name: /Pausar|Nuevo borrador/ }).count()) throw new Error("Puede cambiar agentes");
});

await step("Usuarios: el superusuario da de alta, edita, borra y recupera a una persona", async () => {
  await as("super.lectura");
  await module("Usuarios");
  const username = `irene.gil${Date.now().toString().slice(-6)}`; // un usuario borrado no libera su nombre
  const person = main.locator("tr", { hasText: username });
  const listed = page.getByRole("combobox", { name: /^Usuario/ }).first().locator(`option[value="${username}"]`);
  await button("Añadir usuario").click();
  const form = main.getByRole("form");
  await form.getByLabel("Nombre").fill("Irene Gil");
  if ((await form.getByRole("textbox", { name: "Usuario" }).inputValue()) !== "irene.gil") throw new Error("No propone el usuario");
  await form.getByRole("textbox", { name: "Usuario" }).fill(username);
  await form.getByLabel("Puesto").fill("Suscriptora de Life");
  await shot("27-usuario-nuevo");
  await form.getByRole("button", { name: "Crear usuario" }).click();
  await person.getByText("Sin límites").waitFor();
  await person.getByRole("button", { name: "Editar" }).click();
  await form.getByLabel("Puesto").fill("Tramitadora");
  await form.getByLabel("Perfil").selectOption("claims_handler");
  await form.getByRole("button", { name: "Guardar cambios" }).click();
  await person.getByText("Siniestros").waitFor();
  await as(username); // entra con el perfil nuevo, en su primera pantalla
  await page.waitForURL("**/operations");
  await as("super.lectura");
  await module("Usuarios");
  await person.getByRole("button", { name: "Borrar" }).click();
  await person.getByRole("button", { name: "Confirmar borrado" }).click();
  await person.getByRole("button", { name: "Recuperar" }).waitFor();
  await listed.waitFor({ state: "detached" });
  await shot("28-usuarios");
  await person.getByRole("button", { name: "Recuperar" }).click();
  await person.getByRole("button", { name: "Borrar" }).click();
  await person.getByRole("button", { name: "Confirmar borrado" }).click();
  await person.getByRole("button", { name: "Recuperar" }).waitFor();
});

await step("Integraciones: el lote EIAC se ejecuta una vez, y la póliza se ve en CDR", async () => {
  await as("marta.senior");
  await module("Integraciones");
  await button("Ejecutar batch EIAC ahora").click();
  await toast("Lotes creados").waitFor();
  await button("Ejecutar batch EIAC ahora").click();
  await toast("No hay movimientos pendientes").waitFor();
  await main.locator("tr", { hasText: "Aceptado" }).first().getByRole("button", { name: /^Ver el lote/ }).click();
  await main.getByText("Ningún error.").waitFor();
  await main.getByRole("region", { name: "XML EIAC" }).getByText("<Version>7.1</Version>").waitFor();
  await shot("44-integraciones-eiac");
  await module("Pólizas");
  await main.getByRole("link", { name: "Ver CDR / EIAC" }).click();
  await main.getByRole("tab", { name: "Receipt" }).first().waitFor();
  await main.getByLabel("JSON que quieres comprobar").fill("{}");
  await button("Comprobar").click();
  await main.getByText("submission_id: falta").waitFor();
  await shot("45-integraciones-cdr");
  await as("admin.arch");
  await module("Integraciones");
  await main.getByRole("heading", { name: "Bróker de ejemplo" }).waitFor();
  if (await main.getByRole("tab", { name: /EIAC/ }).count()) throw new Error("Gobierno IA ve los lotes");
});

await step("Cada sénior empieza en el resumen de su área y abre desde él lo urgente", async () => {
  for (const [username, area, shown, name] of [
    ["carlos.qa", "Suscripción", "Por ramo", "29-resumen-suscripcion"],
    ["rosa.claims", "Siniestros", "Semáforo de fraude", "30-resumen-siniestros"],
    ["pablo.finance", "Finanzas", "Tope diario de pagos automáticos", "31-resumen-finanzas"],
  ]) {
    await as(username);
    await page.waitForFunction((name) => localStorage.getItem("aip-user") === name, username); // antes de recargar
    await page.goto(PORTAL);
    await page.waitForURL("**/dashboard");
    await main.getByRole("heading", { name: `Resumen de ${area}` }).waitFor();
    await main.getByText(shown).first().waitFor();
    await shot(name);
  }
  await as("carlos.qa");
  await main.getByRole("heading", { name: "Resumen de Suscripción" }).waitFor();
  const first = main.locator("section", { has: page.getByRole("heading", { name: "Lo más urgente" }) }).last().locator("li").first();
  const id = (await first.innerText()).match(/[A-Z]{3}-\d{4}-\d+/)[0];
  await first.getByRole("link").click();
  await page.waitForURL(`**/underwriting?case=${id}`);
  await main.getByText(`${id} · `).waitFor();
  await as("super.lectura");
  await module("Resumen del área");
  await main.getByLabel("Área").selectOption("CLAIMS");
  await main.getByRole("heading", { name: "Resumen de Siniestros" }).waitFor();
});

await step("Temporal UI descifra el historial con la sesión del portal", async () => {
  const temporal = await context.newPage();
  await temporal.goto(`http://localhost:8233/namespaces/uw-property/workflows/${issued}`);
  await temporal.getByText("BRK-NORTE").first().waitFor({ timeout: 20_000 });
  await temporal.screenshot({ path: `${OUT}/08-temporal-descifrado.png` });
  await temporal.close();
  await as("admin.arch");
});

await step("Crypto-shredding: el historial queda ilegible", async () => {
  await main.getByRole("tab", { name: "Privacidad" }).click();
  await main.getByRole("button", { name: "Borrar datos", disabled: false }).first().click();
  await button("Confirmar borrado").click();
  await main.getByText("Ilegible: la clave se destruyó").first().waitFor();
  await shot("09-crypto-shredding");
});

await step("Las pantallas caben en un móvil", async () => {
  await as("super.lectura");
  await page.setViewportSize({ width: 390, height: 844 });
  for (const path of ["/dashboard", "/underwriting", "/renewals", "/mails", "/team", "/policies", "/readings", "/qa", "/operations", "/rules", "/learning", "/governance", "/integrations", "/users"]) {
    await page.goto(PORTAL + path);
    await main.locator("h1").waitFor();
    await page.waitForTimeout(800);
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    if (width > 390) throw new Error(`${path} se desborda: ${width} px`);
  }
});

await browser.close();
for (const f of failures) console.error(`\n${f}`);
console.log(failures.length ? `\n${failures.length} fallos` : "\nRecorrido completo sin fallos. Capturas en data/evidence");
process.exit(failures.length ? 1 : 0);
