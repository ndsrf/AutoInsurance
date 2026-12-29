"use client";

import { useState } from "react";
import { ApiError, useSession } from "@/lib/session";
import { Button, Panel } from "../ui";
import { INPUT, Labelled, Problems } from "./inputs";
import type { FullVersion } from "./model";

export function Importer({ onImported }: { onImported: (version: string) => Promise<void> }) {
  const { call, notify } = useSession();
  const [files, setFiles] = useState<File[]>([]);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  // Al cambiar la clave se vacían los selectores de fichero.
  const [round, setRound] = useState(0);

  const pick = (list: FileList | null) => {
    setProblems([]);
    setFiles(Array.from(list ?? []).filter((f) => /\.(ya?ml|zip)$/i.test(f.name)));
  };

  const send = async () => {
    setBusy(true);
    setProblems([]);
    try {
      const body = new FormData();
      // De una carpeta interesa la ruta: cada sección va en la suya.
      for (const f of files) body.append("file", f, f.webkitRelativePath || f.name);
      body.append("notes", notes);
      const saved = await call<FullVersion>("/rules/import", "POST", body);
      setFiles([]);
      setNotes("");
      setRound(round + 1);
      notify(`Borrador ${saved.version} creado a partir de los ficheros`);
      await onImported(saved.version);
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) setProblems(e.details);
      else notify((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel title="Importar ficheros">
      <div className="space-y-3 p-4 text-sm">
        <p className="text-muted">Varios ficheros YAML, la carpeta de la compañía o un zip como el que se descarga.</p>
        <div key={round} className="grid gap-3 sm:grid-cols-2">
          <Labelled label="Ficheros YAML o zip">
            <input type="file" multiple accept=".yaml,.yml,.zip" onChange={(e) => pick(e.target.files)} className={INPUT} />
          </Labelled>
          <Labelled label="O una carpeta">
            <input type="file" ref={(el) => el?.setAttribute("webkitdirectory", "")} onChange={(e) => pick(e.target.files)} className={INPUT} />
          </Labelled>
        </div>
        <Labelled label="Notas de la importación">
          <input maxLength={500} value={notes} onChange={(e) => setNotes(e.target.value)} className={INPUT} />
        </Labelled>
        <Problems list={problems} />
        <Button disabled={busy || files.length === 0} onClick={send}>
          Importar como borrador
        </Button>
      </div>
    </Panel>
  );
}
