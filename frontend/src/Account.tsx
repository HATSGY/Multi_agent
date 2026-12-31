import { FormEvent, useEffect, useState } from "react";
import { api, Me, Member, Role, StoredFile, token } from "./api";

const ROLES: Role[] = ["viewer", "analyst", "admin"];

export default function Account({ me, onDeleted }: { me: Me; onDeleted: () => void }) {
  const [files, setFiles] = useState<StoredFile[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [message, setMessage] = useState("");

  const load = async () => {
    if (me.role !== "admin") return;
    setMembers(await api<Member[]>("/members?limit=100"));
    setFiles(await api<StoredFile[]>("/datasets?limit=100"));
  };
  const attempt = async (work: () => Promise<void>) => {
    setMessage("");
    try { await work(); } catch (err) { setMessage((err as Error).message); }
  };
  useEffect(() => { attempt(load); }, []);

  const submit = (work: (values: Record<string, string>) => Promise<void>) =>
    (e: FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      const form = e.currentTarget;
      const values = Object.fromEntries(new FormData(form)) as Record<string, string>;
      attempt(async () => { await work(values); form.reset(); });
    };
  const change = (id: number, body: object) => attempt(async () => {
    await api(`/members/${id}`, { method: "PATCH", body: JSON.stringify(body) });
    await load();
  });

  const remove = (file: StoredFile) => {
    if (!confirm(`Delete ${file.filename} and every report made from it? This cannot be undone.`))
      return;
    attempt(async () => {
      await api(`/datasets/${file.id}`, { method: "DELETE" });
      await load();
      onDeleted();
    });
  };

  return (
    <section className="card no-print">
      <h2>{me.organisation}</h2>
      <p>Signed in as {me.username} ({me.role})</p>
      {me.role === "admin" && <>
        <h3>Members</h3>
        <table><tbody>{members.map((m) => (
          <tr key={m.id}>
            <td>{m.username}{!m.active && " (removed)"}</td>
            <td><select value={m.role} disabled={m.id === me.id}
              onChange={(e) => change(m.id, { role: e.target.value })}>
              {ROLES.map((r) => <option key={r}>{r}</option>)}
            </select></td>
            <td>{m.id !== me.id && <button className="ghost"
              onClick={() => change(m.id, { active: !m.active })}>
              {m.active ? "Remove" : "Restore"}</button>}</td>
          </tr>
        ))}</tbody></table>
        <form onSubmit={submit(async (values) => {
          await api("/members", { method: "POST", body: JSON.stringify(values) });
          await load();
        })}>
          <input name="username" placeholder="New member username" required minLength={3} />
          <input name="password" type="password" placeholder="Temporary password" required minLength={8} />
          <select name="role">{ROLES.map((r) => <option key={r}>{r}</option>)}</select>
          <button>Add member</button>
        </form>
        <h3>Uploaded files</h3>
        <button className="ghost" onClick={() => attempt(load)}>Refresh</button>
        <table><tbody>{files.map((f) => (
          <tr key={f.id}>
            <td>{f.filename}</td>
            <td>{new Date(f.created_at).toLocaleDateString()}</td>
            <td><button className="ghost" onClick={() => remove(f)}>Delete</button></td>
          </tr>
        ))}</tbody></table>
      </>}
      <form onSubmit={submit(async (values) => {
        const res = await api<{ access_token: string }>("/me/password",
          { method: "POST", body: JSON.stringify(values) });
        token.set(res.access_token);
        setMessage("Password changed");
      })}>
        <input name="current" type="password" placeholder="Current password" required />
        <input name="new" type="password" placeholder="New password (8+ characters)" required minLength={8} />
        <button className="ghost">Change password</button>
      </form>
      {message && <p>{message}</p>}
    </section>
  );
}
