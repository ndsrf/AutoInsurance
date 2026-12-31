import { day, eur } from "@/lib/format";
import type { Billing } from "@/lib/types";

/** Lo que se paga por todo el contrato, con cada impuesto y recargo aparte. */
export const billingRows = (b: Billing): [string, string][] => [
  ["Prima neta del contrato", eur(b.net)],
  ...(b.fractioning ? ([[`Recargo por pago ${b.frequency}`, eur(b.fractioning)]] as [string, string][]) : []),
  ...b.taxes.map(([name, amount]): [string, string] => [name, eur(amount)]),
  ["Total a pagar", eur(b.total)],
  ["Forma de pago", `${b.frequency[0].toUpperCase()}${b.frequency.slice(1)}, ${b.receipts.length === 1 ? "un recibo" : `${b.receipts.length} recibos`}`],
];

/** Cuándo se cobra cada recibo. Con `paid`, también si ya está cobrado. */
export function Receipts({ b, paid = false }: { b: Billing; paid?: boolean }) {
  return (
    <ol>
      {b.receipts.map((r) => (
        <li key={r.number} className="flex flex-wrap justify-between gap-x-4">
          <span>
            {r.number}. {day(r.due)}
            {paid && <span className="text-muted"> · {r.paid_at ? "cobrado" : "pendiente"}</span>}
          </span>
          <span>{eur(r.total)}</span>
        </li>
      ))}
    </ol>
  );
}
