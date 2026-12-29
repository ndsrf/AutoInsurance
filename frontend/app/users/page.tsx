"use client";

import { useState } from "react";
import { Badge, Button, Cell, Empty, ErrorNote, PageTitle, Panel, Table } from "@/components/ui";
import { num, when } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";

/** Los perfiles y sus roles están en `backend/aip/security/access.py`. */
const PROFILES = {
  underwriter: { label: "Suscripción", about: "Decide expedientes de Property y Life hasta su límite." },
  senior_underwriter: {
    label: "Suscripción sénior",
    about: "Además reasigna expedientes, cambia las reglas y revisa la calidad.",
  },
  claims_handler: { label: "Siniestros", about: "Tramita siniestros hasta su límite." },
  senior_claims: {
    label: "Siniestros sénior",
    about: "Además escribe y aprueba las reglas de siniestros y pasa un siniestro abierto a las nuevas.",
  },
  finance: { label: "Finanzas", about: "Firma pagos y concilia primas hasta su límite." },
  senior_finance: { label: "Finanzas sénior", about: "Además escribe y aprueba las reglas de pagos y de primas." },
  ai_governance: { label: "Gobierno IA", about: "Supervisa los agentes y fija los límites. No ve expedientes." },
  superuser: { label: "Superusuario", about: "Lo ve todo y gestiona usuarios. No decide expedientes." },
};
type Profile = keyof typeof PROFILES;

interface Account {
  username: string;
  name: string;
  title: string;
  profile: Profile | null;
  open_cases: number;
  without_limits: boolean;
  deleted_at: string | null;
}

const input = "mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5";
const profileName = (p: Profile | null) => (p ? PROFILES[p].label : "Otro");

/** `ana.garcia` a partir de «Ana García López». */
const suggest = (name: string) =>
  name
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter(Boolean)
    .slice(0, 2)
    .join(".")
    .slice(0, 40);

export default function Users() {
  const { user, call, refresh } = useSession();
  const { busy, run } = useAction();
  const { data, error, reload } = useApi<Account[]>("/users", 5000);
  const [editing, setEditing] = useState<Account | "new" | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const active = data?.filter((u) => !u.deleted_at) ?? [];
  const deleted = data?.filter((u) => u.deleted_at) ?? [];

  const saved = async () => {
    await Promise.all([reload(), refresh()]);
  };
  const remove = (u: Account) =>
    run(async () => {
      await call(`/users/${u.username}`, "DELETE");
      setRemoving(null);
      await saved();
      return `${u.name} ya no tiene acceso`;
    });
  const restore = (u: Account) =>
    run(async () => {
      await call(`/users/${u.username}/restore`, "POST");
      await saved();
      return `${u.name} vuelve a tener acceso`;
    });

  return (
    <div className="min-w-0 space-y-4">
      <div>
        <PageTitle title="Usuarios">
          <Button variant="primary" onClick={() => setEditing("new")}>
            Añadir usuario
          </Button>
        </PageTitle>
        <p className="max-w-3xl text-sm text-muted">
          Quién puede entrar y con qué perfil. Un cambio vale al momento, también para quien tenga la sesión abierta. Los
          límites los fija Gobierno IA en «Equipo».
        </p>
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
      {editing && (
        <AccountForm
          key={editing === "new" ? "new" : editing.username}
          account={editing === "new" ? null : editing}
          own={editing !== "new" && editing.username === user.username}
          close={() => setEditing(null)}
          saved={saved}
        />
      )}
      {!data && !error && <Empty>Cargando…</Empty>}
      {data && (
        <Panel title={`Con acceso (${num(active.length)})`}>
          <Table head={["Persona", "Usuario", "Perfil", "Expedientes", ""]}>
            {active.map((u) => (
              <tr key={u.username}>
                <Cell>
                  <span className="font-semibold">{u.name}</span>
                  <span className="block text-xs text-muted">{u.title}</span>
                </Cell>
                <Cell className="whitespace-nowrap">{u.username}</Cell>
                <Cell>
                  <span className="flex flex-wrap items-center gap-2">
                    {profileName(u.profile)}
                    {u.without_limits && <Badge tone="warn">Sin límites</Badge>}
                  </span>
                </Cell>
                <Cell>{u.open_cases ? num(u.open_cases) : "–"}</Cell>
                <Cell>
                  <span className="flex flex-wrap items-center justify-end gap-3">
                    {removing === u.username ? (
                      <>
                        <Button variant="danger" disabled={busy} onClick={() => remove(u)}>
                          Confirmar borrado
                        </Button>
                        <Button onClick={() => setRemoving(null)}>Cancelar</Button>
                      </>
                    ) : (
                      <>
                        <Button variant="quiet" aria-label={`Editar a ${u.name}`} onClick={() => setEditing(u)}>
                          Editar
                        </Button>
                        {u.username !== user.username && (
                          <Button
                            variant="quiet"
                            aria-label={`Borrar a ${u.name}`}
                            onClick={() => setRemoving(u.username)}
                          >
                            Borrar
                          </Button>
                        )}
                      </>
                    )}
                  </span>
                </Cell>
              </tr>
            ))}
          </Table>
          <p className="border-t border-line px-4 py-2 text-xs text-muted">
            «Sin límites»: todavía no puede decidir nada. No se puede borrar a quien tiene expedientes pendientes: antes,
            un sénior los reasigna.
          </p>
        </Panel>
      )}
      {deleted.length > 0 && (
        <Panel title={`Borrados (${num(deleted.length)})`}>
          <Table head={["Persona", "Usuario", "Perfil", "Borrado", ""]}>
            {deleted.map((u) => (
              <tr key={u.username}>
                <Cell>
                  <span className="font-semibold">{u.name}</span>
                  <span className="block text-xs text-muted">{u.title}</span>
                </Cell>
                <Cell className="whitespace-nowrap">{u.username}</Cell>
                <Cell>{profileName(u.profile)}</Cell>
                <Cell className="whitespace-nowrap">{when(u.deleted_at)}</Cell>
                <Cell className="text-right">
                  <Button
                    variant="quiet"
                    disabled={busy}
                    aria-label={`Recuperar a ${u.name}`}
                    onClick={() => restore(u)}
                  >
                    Recuperar
                  </Button>
                </Cell>
              </tr>
            ))}
          </Table>
          <p className="border-t border-line px-4 py-2 text-xs text-muted">
            No pueden entrar, pero lo que hicieron sigue a su nombre. Al recuperarlos vuelven con sus límites.
          </p>
        </Panel>
      )}
    </div>
  );
}

function AccountForm({
  account,
  own,
  close,
  saved,
}: {
  account: Account | null;
  own: boolean;
  close: () => void;
  saved: () => Promise<void>;
}) {
  const { call } = useSession();
  const { busy, run } = useAction();
  const [name, setName] = useState(account?.name ?? "");
  const [typed, setTyped] = useState<string | null>(null);
  const [title, setTitle] = useState(account?.title ?? "");
  const [profile, setProfile] = useState<Profile>(account?.profile ?? "underwriter");
  const username = account?.username ?? typed ?? suggest(name);
  const heading = account ? `Editar a ${account.name}` : "Añadir usuario";

  const save = () =>
    run(async () => {
      const body = { name, title, profile };
      if (account) await call(`/users/${account.username}`, "PUT", body);
      else await call("/users", "POST", { ...body, username });
      close();
      await saved();
      return account ? `Cambios guardados: ${name}` : `${name} ya puede entrar`;
    });

  return (
    <Panel title={heading}>
      <form
        aria-label={heading}
        className="grid gap-3 p-4 text-sm sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <label>
          <span className="text-muted">Nombre</span>
          <input
            required
            autoFocus
            maxLength={80}
            value={name}
            onChange={(e) => setName(e.target.value)}
            className={input}
          />
        </label>
        <label>
          <span className="text-muted">Usuario{account && " (no se puede cambiar)"}</span>
          <input
            required
            disabled={!!account}
            maxLength={40}
            pattern="[a-z0-9]+([._\-][a-z0-9]+)*"
            title="Minúsculas sin tildes y números, separados por punto, guion o guion bajo"
            value={username}
            onChange={(e) => setTyped(e.target.value)}
            className={`${input} disabled:bg-canvas disabled:text-muted`}
          />
        </label>
        <label>
          <span className="text-muted">Puesto</span>
          <input
            required
            maxLength={80}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className={input}
          />
        </label>
        <label>
          <span className="text-muted">Perfil</span>
          <select
            value={profile}
            disabled={own}
            onChange={(e) => setProfile(e.target.value as Profile)}
            className={`${input} disabled:bg-canvas disabled:text-muted`}
          >
            {(Object.keys(PROFILES) as Profile[]).map((p) => (
              <option key={p} value={p}>
                {PROFILES[p].label}
              </option>
            ))}
          </select>
          <span className="mt-1 block text-xs text-muted">
            {own ? "Nadie cambia su propio perfil." : PROFILES[profile].about}
          </span>
        </label>
        <div className="flex gap-2 sm:col-span-2">
          <Button type="submit" variant="primary" disabled={busy || !name.trim() || !title.trim()}>
            {account ? "Guardar cambios" : "Crear usuario"}
          </Button>
          <Button onClick={close}>Cancelar</Button>
        </div>
      </form>
    </Panel>
  );
}
