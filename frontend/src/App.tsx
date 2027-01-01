import { FormEvent, lazy, Suspense, useEffect, useRef, useState } from "react";
import Account from "./Account";
import { api, Dataset, Me, Metrics, Run, RunSummary } from "./api";
import Performance from "./Performance";
// the charts are the largest library, so they load only when a run is opened
const Results = lazy(() => import("./Results"));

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
      await api("/auth/login", { method: "POST", body });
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
  const [monthDone, setMonthDone] = useState(false);
  // the same key is sent again if a request fails, so a retry cannot start a second run
  const pending = useRef({ request: "", key: "" });
  const [history, setHistory] = useState<RunSummary[]>([]);
  const [busy, setBusy] = useState("");
  const [metrics, setMetrics] = useState<Metrics>();
  const [error, setError] = useState("");
  const [page, setPage] = useState(location.hash.slice(1));
  const [loaded, setLoaded] = useState(false);
  const runId = page.startsWith("run-") ? Number(page.slice(4)) : 0;

  useEffect(() => {
    const move = () => { setPage(location.hash.slice(1)); setError(""); };
    addEventListener("hashchange", move);
    return () => removeEventListener("hashchange", move);
  }, []);
  // opens the run named in the address, and follows it while it is still working
  useEffect(() => {
    if (!runId) return;
    let stopped = false;
    let timer = 0;
    const load = async () => {
      try {
        const next = await api<Run>(`/runs/${runId}`);
        if (stopped) return;
        setRun(next);
        if (next.status === "queued" || next.status === "running") timer = window.setTimeout(load, 2000);
      } catch (err) {
        if (!stopped) setError((err as Error).message);
      }
    };
    load();
    return () => { stopped = true; clearTimeout(timer); };
  }, [runId]);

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
    attempt("", async () => { setMe(await api<Me>("/me")); await loadHistory(); setLoaded(true); });
  }, []);

  const upload = (file: File) => attempt("Uploading…", async () => {
    const body = new FormData();
    body.append("file", file);
    setData(undefined);
    setRun(undefined);
    setMonthDone(false);
    setData(await api<Dataset>("/datasets", { method: "POST", body }));
  });
  const analyse = () => attempt("Agents are working…", async () => {
    const body = JSON.stringify({ question, mapping: data!.mapping,
      dayfirst: order ? order === "dmy" : null, last_month_complete: monthDone });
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
    location.hash = `run-${result.id}`;
    await loadHistory();
  });

  const list = (runs: RunSummary[]) => runs.length === 0
    ? <p>No analyses yet. <a href="#new">Start one</a>.</p>
    : <div className="scroll"><table>
        <thead><tr><th>Run</th><th>Question</th><th>Status</th><th>Created</th></tr></thead>
        <tbody>{runs.map((r) => (
          <tr key={r.id}><td><a href={`#run-${r.id}`}>#{r.id}</a></td><td>{r.question}</td>
            <td className={r.status === "failed" ? "error" : ""}>{r.status}</td>
            <td>{new Date(r.created_at).toLocaleString()}</td></tr>
        ))}</tbody>
      </table></div>;
  const link = (to: string, label: string) =>
    <a href={`#${to}`} aria-current={page === to ? "page" : undefined}>{label}</a>;

  return (
    <div className="shell">
      <aside>
        <h2>BI Crew</h2>
        <nav aria-label="Main">
          {link("", "Dashboard")}
          {me && me.role !== "viewer" && link("new", "New analysis")}
          {link("runs", "Runs and reports")}
          {link("account", "Account")}
        </nav>
        <button onClick={async () => {
          await api("/auth/logout", { method: "POST" }).catch(() => null);
          location.href = location.pathname;
        }}>Sign out</button>
      </aside>
      <main>
        {!loaded && !error && <p role="status">Loading…</p>}
        {page !== "new" && error && <p className="error" role="alert">{error}</p>}
        {page === "" && loaded && <>
          <section className="card"><h2>Recent runs</h2>{list(history.slice(0, 5))}</section>
          {metrics && metrics.runs > 0 && <Performance m={metrics} />}
        </>}
        {page === "runs" && loaded && <section className="card">
          <h2>Runs and reports</h2>{list(history)}
        </section>}
        {page === "new" && me && me.role !== "viewer" && <section className="card no-print">
          <h2>New analysis</h2>
          <input type="file" aria-label="Sales file" accept=".csv,.xlsx,.parquet" disabled={!!busy}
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
            <label>
              <input type="checkbox" checked={monthDone} onChange={(e) => setMonthDone(e.target.checked)} />
              {" "}The last month is complete, even if the data ends before month end
            </label>
            <input aria-label="Question" value={question} maxLength={500} onChange={(e) => setQuestion(e.target.value)} />
            <button disabled={!!busy || !question} onClick={analyse}>Run agents</button>
          </>}
          {busy && <p role="status">{busy}</p>}
          {error && <p className="error" role="alert">{error}</p>}
        </section>}
        {runId > 0 && run?.id !== runId && !error && <p role="status">Loading run…</p>}
        {runId > 0 && run?.id === runId && <Suspense fallback={<p role="status">Loading report…</p>}><Results key={run.id} run={run} busy={!!busy} canDecide={me?.role === "admin"}
          onDecide={(decision, comment) => attempt("Saving…", async () =>
            setRun(await api<Run>(`/runs/${run.id}/decision`,
              { method: "POST", body: JSON.stringify({ decision, comment }) })))} /></Suspense>}
        {page === "account" && me && <Account me={me} onDeleted={() => { setRun(undefined); setData(undefined);
          attempt("", loadHistory); }} />}
      </main>
    </div>
  );
}

export default function App() {
  const [signedIn, setSignedIn] = useState<boolean>();
  useEffect(() => {
    api("/me").then(() => setSignedIn(true), () => setSignedIn(false));
  }, []);
  if (signedIn === undefined) return <p role="status">Loading…</p>;
  return signedIn ? <Workspace /> : <Login onDone={() => setSignedIn(true)} />;
}
