"use client";

import { Badge, Button, Panel } from "../ui";
import { decimal, type Content } from "./model";

const pairs = (codes: Record<string, string>) => Object.entries(codes).map(([k, v]) => `${k}: ${v}`).join("; ") || "Ninguno";

/** Las Integraciones de unas reglas: con qué sistemas ajenos se habla y los códigos de EIAC. */
export function LinkCards({ content, onRemove }: { content: Content; onRemove?: (id: string) => void }) {
  const { eiac, lista } = content.integraciones!;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">
        Servicios que traducen entre el formato de un bróker o de otro sistema y el de la plataforma. No deciden nada. Los envíos se ven en
        la pantalla Integraciones, y los códigos de EIAC se cambian con el fichero integraciones.yaml.
      </p>
      {eiac && (
        <Panel title="Códigos de EIAC">
          <Rows
            rows={[
              ["Clave de la aseguradora", eiac.entidad],
              ["Mediadores", pairs(eiac.mediadores)],
              ["Brókeres sin EIAC", eiac.sin_eiac?.join(", ") || "Ninguno"],
              ["Ramos de la DGSFP", pairs(eiac.ramos)],
              ["Clases de cargo", pairs(eiac.cargos)],
              ["Tipologías de siniestro", pairs(eiac.tipologias)],
            ]}
          />
        </Panel>
      )}
      {lista.map((x) => (
        <Panel key={x.id} title={x.nombre} aside={onRemove && <Button onClick={() => onRemove(x.id)}>Quitar la integración</Button>}>
          <Rows
            rows={[
              ["Qué hace", x.descripcion],
              ["Dirección", { entrada: "Entrada", salida: "Salida", ambas: "Entrada y salida" }[x.direccion]],
              ["Dirección del servicio", <code key="url" className="break-all">{x.url}</code>],
              ["Contraseña", x.clave ? `La guarda el servidor, en INTEGRATION_KEY_${x.id.toUpperCase()}` : "No pide"],
              ["Qué se le envía", x.eventos.join(", ") || "Nada"],
              ["De qué brókeres", x.brokers.join(", ") || <Badge key="all" tone="warn">De todos</Badge>],
              ["Espera como mucho", `${decimal(x.segundos)} segundos`],
              ["Código", x.id],
            ]}
          />
        </Panel>
      ))}
    </div>
  );
}

const Rows = ({ rows }: { rows: [string, React.ReactNode][] }) => (
  <dl className="divide-y divide-line text-sm">
    {rows.map(([label, value]) => (
      <div key={label} className="flex flex-wrap justify-between gap-x-4 px-4 py-2">
        <dt className="text-muted">{label}</dt>
        <dd className="font-medium break-words">{value}</dd>
      </div>
    ))}
  </dl>
);
