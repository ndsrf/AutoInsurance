"use client";

import { useState } from "react";
import { ApiError, useSession } from "@/lib/session";
import { Badge, Button, Panel } from "../ui";
import { INPUT, Labelled, Problems } from "./inputs";
import { decimal, linesUsing, type Content, type Tool } from "./model";

const TYPE: Record<Tool["devuelve"][number]["tipo"], string> = {
  numero: "número",
  dinero: "importe",
  proporcion: "proporción",
  si_no: "sí o no",
  opcion: "opciones",
};

/** Las Herramientas de unas reglas: a qué servicio se llama, qué se le envía y qué contesta. */
export function ToolCards({ content, onRemove }: { content: Content; onRemove?: (id: string) => void }) {
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">
        Servicios propios de la compañía. Aportan datos a los criterios y a la prima, y no deciden nada. Si uno no contesta bien, el
        expediente lo ve una persona.
      </p>
      {content.herramientas?.lista.map((t) => (
        <Panel
          key={t.id}
          title={t.nombre}
          aside={onRemove && <Button onClick={() => onRemove(t.id)}>Quitar la herramienta</Button>}
        >
          <dl className="divide-y divide-line text-sm">
            {[
              ["Qué dice", t.descripcion],
              ["Dirección del servicio", <code key="url" className="break-all">{t.url}</code>],
              ["Contraseña", t.clave ? `La guarda el servidor, en TOOL_KEY_${t.id.toUpperCase()}` : "No pide"],
              ["Qué se le envía", t.recibe.map((x) => x.nombre).join(", ")],
              ["Qué contesta", t.devuelve.map((x) => `${x.etiqueta} (${x.valores.length ? x.valores.join(", ") : TYPE[x.tipo]})`).join("; ")],
              ["Espera como mucho", `${decimal(t.segundos)} segundos`],
              ["Si no le consta", t.si_no_consta === "revisar" ? "Lo ve una persona" : "Se sigue sin ese dato"],
              ["Ramos que la usan", linesUsing(content, t.id).map((x) => x.nombre).join(", ") || <Badge key="none" tone="warn">Ninguno todavía</Badge>],
              ["Código", t.id],
            ].map(([label, value]) => (
              <div key={String(label)} className="flex flex-wrap justify-between gap-x-4 px-4 py-2">
                <dt className="text-muted">{label}</dt>
                <dd className="font-medium break-words">{value}</dd>
              </div>
            ))}
          </dl>
        </Panel>
      ))}
    </div>
  );
}

/** Se añade con el fichero que ha preparado quien la programa. */
export function AddTool({ onAdd }: { onAdd: (tool: Tool) => void }) {
  const { call, notify } = useSession();
  const [open, setOpen] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  if (!open) return <Button onClick={() => setOpen(true)}>Añadir una herramienta</Button>;

  const read = async (file?: File) => {
    if (!file) return;
    setProblems([]);
    try {
      const body = new FormData();
      body.append("file", file);
      const tool = await call<Tool>("/rules/tool", "POST", body);
      onAdd(tool);
      setOpen(false);
      notify(`${tool.nombre}, añadida. Elige en la ficha de cada ramo con qué campo se consulta`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) setProblems(e.details);
      else notify((e as Error).message, "bad");
    }
  };
  return (
    <div role="group" aria-label="Añadir una herramienta" className="space-y-2">
      <div className="flex flex-wrap items-end gap-2">
        <Labelled label="Fichero de la herramienta" hint="El herramienta.yaml que la describe. Cómo se hace: herramientas/README.md.">
          <input type="file" accept=".yaml,.yml" onChange={(e) => { read(e.target.files?.[0]); e.target.value = ""; }} className={INPUT} />
        </Labelled>
        <Button onClick={() => setOpen(false)}>Cancelar</Button>
      </div>
      <Problems list={problems} />
    </div>
  );
}
