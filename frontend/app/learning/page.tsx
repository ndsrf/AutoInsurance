"use client";

import { CorrectionList } from "@/components/learning/corrections";
import { GroupCard } from "@/components/learning/group";
import type { Correction, Group, Overview } from "@/components/learning/model";
import type { Catalogue } from "@/components/rules/model";
import { Button, Empty, ErrorNote, PageTitle, Panel } from "@/components/ui";
import { num } from "@/lib/format";
import { isReadOnly, useAction, useApi, useSession } from "@/lib/session";

export default function Page() {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const { data, error, reload } = useApi<Overview>("/learning", 5000);
  // Dice quién puede aprobar cada ramo.
  const catalogue = useApi<Catalogue>("/rules", 30000);
  const groups = data?.groups.filter((g) => g.status !== "DISMISSED") ?? [];
  const dismissed = data?.groups.filter((g) => g.status === "DISMISSED") ?? [];
  const loose = data?.ungrouped ?? [];
  const teaching = loose.filter((c) => c.teaches);
  const others = loose.filter((c) => !c.teaches);

  const find = () =>
    run(async () => {
      const r = await call<Overview>("/learning/groups", "POST");
      await reload();
      const found = r.groups.filter((g) => g.status === "READY" || g.status === "COLLECTING").length;
      return found ? `Fallos repetidos sin propuesta: ${num(found)}` : "No hay fallos repetidos nuevos";
    });

  const card = (g: Group) => (
    <GroupCard key={g.id} group={g} catalogue={catalogue.data} enoughAfter={data?.enough_after ?? 0} reload={reload} />
  );

  const list = (title: string, rows: Correction[]) =>
    rows.length > 0 && (
      <div>
        <h3 className="border-b border-line bg-canvas px-4 py-1.5 text-sm font-semibold">
          {title} ({num(rows.length)})
        </h3>
        <CorrectionList rows={rows} onSaid={reload} />
      </div>
    );

  return (
    <div className="min-w-0 space-y-4">
      <PageTitle title="Aprendizaje">
        {!isReadOnly(user) && (
          <Button variant="primary" disabled={busy} onClick={find}>
            {busy ? "Trabajando…" : "Buscar fallos repetidos"}
          </Button>
        )}
      </PageTitle>
      <p className="max-w-3xl text-sm text-muted">
        Cuando las personas corrigen varias veces el mismo dato, la IA propone un cambio pequeño. Se examina con documentos que
        no ha visto, lo aprueba otra persona y después se vigila si el dato se corrige menos.
      </p>
      {data?.simulated && (
        <p className="rounded-md bg-warn-soft px-4 py-2.5 text-sm text-warn">
          La IA simulada enseña el recorrido. Para saber si las propuestas son buenas hace falta un modelo real.
        </p>
      )}
      {error && <ErrorNote>{error}</ErrorNote>}
      {!data && !error && <Empty>Cargando…</Empty>}
      {data && groups.length === 0 && (
        <Panel>
          <Empty>
            Todavía no hay fallos repetidos. Hacen falta {num(data.minimum)} correcciones del mismo fallo, hechas por al menos{" "}
            {num(data.people)} personas. Cuando corrijas un dato, di que la IA lo leyó mal y después pulsa «Buscar fallos
            repetidos».
          </Empty>
        </Panel>
      )}
      {groups.map(card)}
      {loose.length > 0 && (
        <Panel title="Correcciones sin agrupar">
          {list("Sirven para aprender", teaching)}
          {list("No sirven para aprender", others)}
        </Panel>
      )}
      {dismissed.length > 0 && (
        <details>
          <summary className="cursor-pointer text-sm font-semibold text-brand">
            Fallos descartados ({num(dismissed.length)})
          </summary>
          <div className="mt-3 space-y-4">{dismissed.map(card)}</div>
        </details>
      )}
    </div>
  );
}
