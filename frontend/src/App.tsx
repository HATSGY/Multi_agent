import { FormEvent, useEffect, useRef, useState } from "react";
import Account from "./Account";
import { api, Dataset, Me, Metrics, Run, RunSummary, token } from "./api";
import Performance from "./Performance";
import Results from "./Results";

function Login({ onDone }: { onDone: () => void }) {
  const [error, setError] = useState("");
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const register = (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "register";
    setError("");
    try {
      if (register)
        await api("/auth/register", { method: "POST", body: JSON.stringify(Object.fromEntries(data)) });
      const body = new URLSearchParams(data as unknown as Record<string, string>);
      const res = await api<{ access_token: string }>("/auth/login", { method: "POST", body });
      token.set(res.access_token);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
  }
  return (
    <form className="card login" onSubmit={submit}>
      <h1>BI Operations Crew</h1>
      <input name="username" placeholder="Username" required minLength={3} />
      <input name="password" type="password" placeholder="Password (8+ characters)" required minLength={8} />
      <button value="login">Sign in</button>
      <button value="register" className="ghost">Create account</button>
      {error && <p className="error">{error}</p>}
    </form>
  );
}

function Workspace() {
  const [me, setMe] = useState<Me>();
  const [data, setData] = useState<Dataset>();
  const [question, setQuestion] = useState("Why did sales change?");
  const [run, setRun] = useState<Run>();
  const [order, setOrder] = useState("");
  // the same key is sent again if a request fails, so a retry cannot start a second run
  const pending = useRef({ request: "", key: "" });
  const [history, setHistory] = useState<RunSummary[]>([]);
  const [busy, setBusy] = useState("");
  const [metrics, setMetrics] = useState<Metrics>();
  const [error, setError] = useState("");

  const loadHistory = async () => {
    setHistory(await api<RunSummary[]>("/runs"));
    setMetrics(await api<Metrics>("/metrics"));
  };

  async function attempt(label: string, work: () => Promise<void>) {
    setBusy(label);
    setError("");
    try {
      await work();
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy("");
  }
  useEffect(() => {
    attempt("", async () => { setMe(await api<Me>("/me")); await loadHistory(); });
  }, []);

  const upload = (file: File) => attempt("Uploading…", async () => {
    const body = new FormData();
    body.append("file", file);
    setData(undefined);
    setRun(undefined);
    setData(await api<Dataset>("/datasets", { method: "POST", body }));
  });
  const analyse = () => attempt("Agents are working…", async () => {
    const body = JSON.stringify({ question, mapping: data!.mapping,
      dayfirst: order ? order === "dmy" : null });
    const request = `${data!.id}:${body}`;
    if (pending.current.request !== request)
      pending.current = { request, key: `${Date.now()}-${Math.random().toString(36).slice(2)}` };
    const headers = { "Idempotency-Key": pending.current.key };
    let result = await api<Run>(`/datasets/${data!.id}/runs`, { method: "POST", body, headers });
    // with a worker the run is queued, so wait for it (about ten minutes at most)
    for (let i = 0; i < 400 && (result.status === "queued" || result.status === "running"); i++) {
      setBusy(result.status === "queued" ? "Waiting for a worker…" : "Agents are working…");
      await new Promise((done) => setTimeout(done, 1500));
      result = await api<Run>(`/runs/${result.id}`);
    }
    // keep the key while the first request is still running on the server
    if (result.status === "done" || result.status === "failed") pending.current = { request: "", key: "" };
    setRun(result);
    await loadHistory();
  });

  return (
    <div className="shell">
      <aside>
        <h2>BI Crew</h2>
        <h3>Past runs</h3>
        {history.map((r) => (
          <button key={r.id} className="ghost" disabled={!!busy}
            onClick={() => attempt("Loading…", async () => setRun(await api<Run>(`/runs/${r.id}`)))}>
            #{r.id} {r.question} · {r.status}
          </button>
        ))}
        <button onClick={() => { token.clear(); location.reload(); }}>Sign out</button>
      </aside>
      <main>
        {me?.role === "viewer" && <p>You can read this organisation's reports.</p>}
        {(!me || me.role === "viewer") && error && <p className="error">{error}</p>}
        {me && me.role !== "viewer" && <section className="card no-print">
          <h2>New analysis</h2>
          <input type="file" accept=".csv,.xlsx,.parquet" disabled={!!busy}
            onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          {data && <>
            <p>{data.rows} rows. Check the column mapping:</p>
            <div className="grid">
              {Object.entries(data.mapping).map(([field, column]) => (
                <label key={field}>{field}
                  <select value={column ?? ""} onChange={(e) =>
                    setData({ ...data, mapping: { ...data.mapping, [field]: e.target.value || null } })}>
                    <option value="">—</option>
                    {data.columns.map((c) => <option key={c}>{c}</option>)}
                  </select>
                </label>
              ))}
            </div>
            <div className="scroll">
              <table>
                <thead><tr>{data.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                <tbody>{data.preview.map((row, i) => (
                  <tr key={i}>{data.columns.map((c) => <td key={c}>{String(row[c] ?? "")}</td>)}</tr>
                ))}</tbody>
              </table>
            </div>
            <label>Date order
              <select value={order} onChange={(e) => setOrder(e.target.value)}>
                <option value="">Detect</option>
                <option value="dmy">Day / month / year</option>
                <option value="mdy">Month / day / year</option>
              </select>
            </label>
            <input value={question} maxLength={500} onChange={(e) => setQuestion(e.target.value)} />
            <button disabled={!!busy || !question} onClick={analyse}>Run agents</button>
          </>}
          {busy && <p>{busy}</p>}
          {error && <p className="error">{error}</p>}
        </section>}
        {run && <Results key={run.id} run={run} busy={!!busy} canDecide={me?.role === "admin"}
          onDecide={(decision, comment) => attempt("Saving…", async () =>
            setRun(await api<Run>(`/runs/${run.id}/decision`,
              { method: "POST", body: JSON.stringify({ decision, comment }) })))} />}
        {metrics && metrics.runs > 0 && <Performance m={metrics} />}
        {me && <Account me={me} onDeleted={() => { setRun(undefined); setData(undefined);
          attempt("", loadHistory); }} />}
      </main>
    </div>
  );
}

export default function App() {
  const [signedIn, setSignedIn] = useState(!!token.get());
  return signedIn ? <Workspace /> : <Login onDone={() => setSignedIn(true)} />;
}
