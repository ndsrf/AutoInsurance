// Dibuja cada .mmd como imagen: GitHub no siempre consigue dibujar los diagramas, sobre todo en el móvil.
import { readdir, readFile, writeFile } from "node:fs/promises";
import { chromium } from "playwright";

const DIR = process.env.DIAGRAMAS ?? "/diagramas";
const SCALE = 2;

const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: SCALE });
await page.setContent('<body style="margin:0;background:#fff"></body>');
await page.addScriptTag({ path: "node_modules/mermaid/dist/mermaid.min.js" });

for (const file of (await readdir(DIR)).filter((f) => f.endsWith(".mmd")).sort()) {
  const source = await readFile(`${DIR}/${file}`, "utf8");
  const size = await page.evaluate(async (text) => {
    mermaid.initialize({ startOnLoad: false, flowchart: { useMaxWidth: false } });
    document.body.innerHTML = (await mermaid.render("diagrama", text)).svg;
    const { width, height } = document.querySelector("svg").getBoundingClientRect();
    return { width: Math.ceil(width), height: Math.ceil(height) };
  }, source);
  await page.setViewportSize(size);
  const png = await page.screenshot();
  const converter = await browser.newPage();
  const webp = await converter.evaluate(async (src) => {
    const image = new Image();
    image.src = src;
    await image.decode();
    const canvas = Object.assign(document.createElement("canvas"), { width: image.width, height: image.height });
    canvas.getContext("2d").drawImage(image, 0, 0);
    return canvas.toDataURL("image/webp", 0.9).split(",")[1];
  }, `data:image/png;base64,${png.toString("base64")}`);
  await converter.close();
  const name = file.replace(".mmd", ".webp");
  await writeFile(`${DIR}/${name}`, Buffer.from(webp, "base64"));
  console.log(`  ${name}  ${size.width}x${size.height}`);
}
await browser.close();
