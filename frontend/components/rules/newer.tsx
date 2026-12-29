"use client";

import { useState } from "react";
import { useAction, useApi, useSession } from "@/lib/session";
import type { CaseDetail } from "@/lib/types";
import { isSenior, useMyLimit } from "../team";
import { Button, Panel } from "../ui";
import { INPUT, Labelled } from "./inputs";
import type { Catalogue } from "./model";

/** Un expediente pendiente conserva las reglas con las que entró hasta que alguien lo pasa a las que rigen. */
export function NewerRules({ c, reload }: { c: CaseDetail; reload: () => void }) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const [reason, setReason] = useState("");
  const limit = useMyLimit(c.kind === "LIFE" ? "LIFE" : c.kind === "PROPERTY" ? "PROPERTY" : null);
  const asks = isSenior(user) && c.status === "PENDING_REVIEW" && !!c.rules_version;
  const catalogue = useApi<Catalogue>(asks ? "/rules" : null, 15000);
  const active = catalogue.data?.active;
  if (!asks || !limit || !active || active === c.rules_version) return null;

  return (
    <Panel title="Reglas">
      <div className="space-y-2 p-4 text-sm">
        <p>
          Este expediente usa las reglas {c.rules_version} y ahora rigen las {active}. Al cambiarlas se recalcula y las firmas
          que tuviera dejan de valer.
        </p>
        <Labelled label="Motivo para usar las reglas en vigor">
          <input maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} className={INPUT} />
        </Labelled>
        <Button
          disabled={busy || !reason.trim()}
          onClick={() =>
            run(async () => {
              await call(`/cases/${c.id}/rules`, "POST", { reason });
              setReason("");
              setTimeout(reload, 800);
              return `${c.id} usa las reglas en vigor`;
            })
          }
        >
          Usar las reglas en vigor
        </Button>
      </div>
    </Panel>
  );
}
