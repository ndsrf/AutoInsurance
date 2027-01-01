"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { CdrTab } from "@/components/integrations/cdr";
import { ConnectorsTab } from "@/components/integrations/connectors";
import { EiacTab } from "@/components/integrations/eiac";
import { PageTitle, Tabs } from "@/components/ui";
import { useSession } from "@/lib/session";

type Tab = "eiac" | "cdr" | "connectors";

export default function Page() {
  return (
    <Suspense fallback={<p className="text-muted">Cargando…</p>}>
      <Integrations />
    </Suspense>
  );
}

function Integrations() {
  const router = useRouter();
  const params = useSearchParams();
  const { user } = useSession();
  // Gobierno IA ve los conectores, no los datos de clientes que pasan por ellos.
  const sees = user.screens.includes("/policies");
  const tabs: { id: Tab; label: string }[] = [
    ...(sees ? [{ id: "eiac" as const, label: "EIAC / CIMA" }] : []),
    { id: "cdr", label: "Estándar ACORD / CDR" },
    { id: "connectors", label: "Conectores HTTP" },
  ];
  const tab = tabs.find((t) => t.id === params.get("tab"))?.id ?? (sees ? "eiac" : "connectors");
  const about = params.get("ref") ?? "";
  const go = (next: Tab, ref = about) =>
    router.replace(`/integrations?${new URLSearchParams({ tab: next, ...(ref && { ref }) })}`, { scroll: false });

  return (
    <>
      <PageTitle title="Integraciones" />
      <Tabs value={tab} onChange={(t) => go(t)} options={tabs} />
      <div className="pt-4">
        {tab === "eiac" && <EiacTab about={about} onClear={() => go("eiac", "")} />}
        {tab === "cdr" && <CdrTab key={about} about={about} onPick={(ref) => go("cdr", ref)} sees={sees} />}
        {tab === "connectors" && <ConnectorsTab />}
      </div>
    </>
  );
}
