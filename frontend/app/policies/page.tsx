"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Row } from "@/components/case";
import { Timeline } from "@/components/history";
import { Receipts, billingRows } from "@/components/billing";
import { linkTo } from "@/components/integrations/model";
import { Cell, Empty, ErrorNote, PageTitle, Panel, StatusBadge, Table } from "@/components/ui";
import { KIND, eur, show, when } from "@/lib/format";
import { useApi } from "@/lib/session";
import type { Policy, PolicyHistory } from "@/lib/types";

export default function Page() {
  return (
    <Suspense fallback={<p className="text-muted">Cargando…</p>}>
      <Policies />
    </Suspense>
  );
}

function Policies() {
  const router = useRouter();
  const wanted = useSearchParams().get("id");
  const [text, setText] = useState("");
  const { data, error } = useApi<Policy[]>("/pas/policies", 5000);
  const needle = text.trim().toLowerCase();
  const rows = data?.filter((p) => `${p.id} ${p.internal_ref} ${p.holder_name}`.toLowerCase().includes(needle));
  const selected = wanted ?? rows?.[0]?.id ?? null;

  return (
    <>
      <PageTitle title="Pólizas" />
      <div className="grid gap-4 xl:grid-cols-[17rem_minmax(0,1fr)]">
        <Panel className="self-start">
          <label className="block border-b border-line px-3 py-2 text-sm text-muted">
            Buscar por número o tomador
            <input
              type="search"
              value={text}
              onChange={(e) => setText(e.target.value)}
              className="mt-1 w-full rounded-md border border-line bg-surface px-2 py-1 text-ink"
            />
          </label>
          {error && <ErrorNote>{error}</ErrorNote>}
          {!data && !error && <Empty>Cargando…</Empty>}
          {rows?.length === 0 && <Empty>Ninguna póliza coincide.</Empty>}
          <ul className="max-h-72 divide-y divide-line overflow-y-auto xl:max-h-[75vh]">
            {rows?.map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  aria-pressed={p.id === selected}
                  onClick={() => router.replace(`/policies?id=${encodeURIComponent(p.id)}`, { scroll: false })}
                  className={`w-full px-3 py-2.5 text-left text-sm ${
                    p.id === selected ? "bg-brand-soft" : "hover:bg-canvas"
                  }`}
                >
                  <span className="block truncate font-semibold">{p.holder_name}</span>
                  <span className="mt-0.5 flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                    {p.id}
                    <StatusBadge status={p.status} />
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>
        {selected ? <Detail key={selected} id={selected} /> : <Panel><Empty>Elige una póliza.</Empty></Panel>}
      </div>
    </>
  );
}

function Detail({ id }: { id: string }) {
  const { data, error } = useApi<PolicyHistory>(`/policies/${encodeURIComponent(id)}/history`);
  if (error) return <ErrorNote>{error}</ErrorNote>;
  if (!data) return <Panel><Empty>Cargando…</Empty></Panel>;
  const { policy: p, cases } = data;

  return (
    <section aria-label={`Póliza ${id}`} className="min-w-0 space-y-4">
      <Panel>
        <div className="px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold">{p.holder_name}</h2>
            <StatusBadge status={p.status} />
            <Link href={linkTo(p.id)} className="ml-auto text-sm font-semibold text-brand hover:underline">
              Ver CDR / EIAC
            </Link>
          </div>
          <p className="mt-1 text-sm text-muted">
            {p.id} · {KIND[p.lob]} · {p.broker_id}
          </p>
        </div>
        <dl className="border-t border-line py-2">
          <Row label="Referencia externa">{p.id}</Row>
          <Row label="Referencia interna del PAS">{p.internal_ref}</Row>
          <Row label="Vigencia">
            {show(p.effective_from)} a {show(p.effective_to)}
          </Row>
          <Row label="Prima anual">{eur(p.premium)}</Row>
          <Row label="Franquicia">{eur(p.deductible)}</Row>
          {p.insured_name && <Row label="Persona asegurada">{p.insured_name}</Row>}
          {p.beneficiaries && <Row label="Beneficiarios">{p.beneficiaries}</Row>}
          {p.iban && <Row label="Domiciliación">{p.iban}</Row>}
          <Row label="Firmada">{p.signed_at ? when(p.signed_at) : "Sin firmar"}</Row>
        </dl>
      </Panel>
      {p.billing && (
        <Panel title="Recibos del periodo">
          <dl className="py-2">
            {billingRows(p.billing).map(([label, value]) => (
              <Row key={label} label={label}>
                {value}
              </Row>
            ))}
          </dl>
          <div className="border-t border-line px-4 py-3 text-sm">
            <Receipts b={p.billing} paid />
          </div>
        </Panel>
      )}
      <Timeline history={data} across />
      <Panel title="Expedientes de la póliza">
        {cases.length === 0 ? (
          <Empty>Ningún expediente que tu rol pueda ver.</Empty>
        ) : (
          <Table head={["Expediente", "Tipo", "Importe", "Estado", "Entrada"]}>
            {cases.map((c) => (
              <tr key={c.id}>
                <Cell className="whitespace-nowrap">{c.id}</Cell>
                <Cell>{KIND[c.kind]}</Cell>
                <Cell className="whitespace-nowrap">{eur(c.amount)}</Cell>
                <Cell>
                  <StatusBadge status={c.status} />
                </Cell>
                <Cell className="whitespace-nowrap">{when(c.created_at)}</Cell>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
    </section>
  );
}
