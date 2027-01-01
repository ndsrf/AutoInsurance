"use client";

import { useSession } from "@/lib/session";
import { Button } from "../ui";

/** Un JSON o un XML, con copiar y descargar. */
export function Code({ text, label, file }: { text: string; label: string; file: string }) {
  const { notify } = useSession();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      notify(`${label}, copiado`);
    } catch {
      notify("El navegador no deja copiar. Descárgalo", "bad");
    }
  };
  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: file.endsWith(".xml") ? "application/xml" : "application/json" }));
    Object.assign(document.createElement("a"), { href: url, download: file }).click();
    URL.revokeObjectURL(url);
  };
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2">
        <h3 className="text-sm font-semibold">{label}</h3>
        <span className="flex gap-2">
          <Button onClick={copy}>Copiar</Button>
          <Button onClick={download}>Descargar</Button>
        </span>
      </div>
      <pre
        role="region"
        aria-label={label}
        tabIndex={0}
        className="max-h-[32rem] overflow-auto border-t border-line bg-canvas px-4 py-3 text-xs leading-relaxed"
      >
        {text}
      </pre>
    </div>
  );
}
