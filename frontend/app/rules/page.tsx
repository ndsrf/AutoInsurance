"use client";

import { useSearchParams } from "next/navigation";
import { useState } from "react";
import type { Source } from "@/components/rules/editor";
import { Editor } from "@/components/rules/editor";
import { INPUT, Labelled } from "@/components/rules/inputs";
import { ManualTab } from "@/components/rules/manual";
import { SERVICES, STATUS_LABEL, canEditRules, isLineClaims, lineOf, lookupsOf, sectionOf, sectionsOf, type Catalogue, type FullVersion, type SectionKey } from "@/components/rules/model";
import { VersionsTab } from "@/components/rules/versions";
import { LinkCards } from "@/components/rules/links";
import { ToolCards } from "@/components/rules/tools";
import { SectionView } from "@/components/rules/view";
import { Badge, Button, Empty, ErrorNote, PageTitle, Panel, Tabs } from "@/components/ui";
import { mayLeave } from "@/lib/guard";
import { useApi, useSession } from "@/lib/session";

type Tab = "rules" | "versions" | "manual";

export default function Page() {
  const { user } = useSession();
  // Al cambiar de persona se empieza de cero.
  return <Rules key={user.username} />;
}

function Rules() {
  const { user } = useSession();
  const editor = canEditRules(user);
  const { data, error, reload } = useApi<Catalogue>("/rules", 6000);
  const asked = useSearchParams().get("version");
  const [tab, setTab] = useState<Tab>(asked ? "versions" : "rules");
  const [section, setSection] = useState<SectionKey | null>(null);
  const [version, setVersion] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(asked);
  const [editing, setEditing] = useState<Source | null>(null);

  const open = async (v: string) => {
    await reload();
    setSelected(v);
    setEditing(null);
    setTab("versions");
  };

  return (
    <div className="min-w-0 space-y-4">
      <div>
        <PageTitle title="Reglas" />
        {data && (
          <p className="text-sm">
            <span className="font-semibold">{data.company.name}</span>. En vigor: {data.active}.
          </p>
        )}
        {!editor && <p className="mt-1 text-sm text-warn">Solo puedes consultar.</p>}
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
      {!data && !error && <Empty>Cargando…</Empty>}
      {data && editing ? (
        <Editor source={editing} catalogue={data} onSaved={(v) => open(v.version)} onClose={() => setEditing(null)} />
      ) : (
        data && (
          <>
            <Tabs
              value={tab}
              onChange={(t) => mayLeave() && setTab(t)}
              options={[
                { id: "rules", label: "Reglas" },
                { id: "versions", label: "Versiones" },
                ...(editor ? [{ id: "manual" as const, label: "Desde un manual" }] : []),
              ]}
            />
            {tab === "rules" && (
              <RulesTab
                catalogue={data}
                section={section}
                onSection={setSection}
                version={version ?? data.active}
                onVersion={setVersion}
                onEdit={editor ? setEditing : undefined}
              />
            )}
            {tab === "versions" && (
              <VersionsTab catalogue={data} selected={selected} onSelect={setSelected} reload={reload} onEdit={setEditing} />
            )}
            {tab === "manual" && <ManualTab catalogue={data} onDraft={open} />}
          </>
        )
      )}
    </div>
  );
}

function RulesTab({
  catalogue,
  section,
  onSection,
  version,
  onVersion,
  onEdit,
}: {
  catalogue: Catalogue;
  section: SectionKey | null;
  onSection: (s: SectionKey) => void;
  version: string;
  onVersion: (v: string) => void;
  onEdit?: (source: Source) => void;
}) {
  const { data: v, error } = useApi<FullVersion>(`/rules/versions/${version}`, 10000);
  const sections = v ? sectionsOf(v.content, catalogue) : catalogue.sections;
  // Al entrar no hay ninguna elegida, y la versión elegida puede no tener ese ramo.
  const info = sections.find((s) => s.key === section) ?? sections[0];
  const summary = catalogue.versions.find((x) => x.version === version);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-wrap items-end gap-3">
          <Labelled label="Versión que se enseña">
            <select value={version} onChange={(e) => onVersion(e.target.value)} className={INPUT}>
              {catalogue.versions.map((x) => (
                <option key={x.version} value={x.version}>
                  {x.version} ({STATUS_LABEL[x.status][0].toLowerCase()})
                </option>
              ))}
            </select>
          </Labelled>
          {summary && summary.status !== "active" && <Badge tone="warn">No es la que rige</Badge>}
        </div>
        {onEdit && v && (
          <Button
            variant="primary"
            onClick={() =>
              onEdit({
                content: v.content,
                draft: v.status === "draft" ? v.version : undefined,
                from: v.version,
                notes: v.status === "draft" ? v.notes : "",
                section: info.key,
              })
            }
          >
            Cambiar las reglas
          </Button>
        )}
      </div>
      <Tabs value={info.key} onChange={onSection} options={sections.map((s) => ({ id: s.key, label: s.label }))} />
      {error && <ErrorNote>{error}</ErrorNote>}
      {!v && !error && (
        <Panel>
          <Empty>Cargando…</Empty>
        </Panel>
      )}
      {v && info.key === "herramientas" && <ToolCards content={v.content} />}
      {v && info.key === "integraciones" && <LinkCards content={v.content} />}
      {v && !SERVICES.includes(info.key) && (
        <SectionView
          section={sectionOf(v.content, info.key)}
          info={info}
          line={isLineClaims(info.key) ? undefined : lineOf(v.content, info.key)}
          lookups={lookupsOf(v.content, catalogue.new_line.lookups)}
        />
      )}
    </div>
  );
}
