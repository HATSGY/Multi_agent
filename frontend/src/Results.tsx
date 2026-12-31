import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip,
  XAxis, YAxis
} from "recharts";
import { useState } from "react";
import { downloadFile, Run } from "./api";

const KPIS = ["REV_CUR", "REV_CHANGE", "REV_PCT", "PROFIT_CUR"];

type Props = { run: Run; busy: boolean; canDecide: boolean;
  onDecide: (decision: "approved" | "rejected", comment: string) => void };

export default function Results({ run, busy, canDecide, onDecide }: Props) {
  const [comment, setComment] = useState("");
  const r = run.result;
  if (!r) return (
    <section className="card error">
      <p>Run {run.status}: {run.error}</p>
      {run.steps.map((s, i) => <p key={i}>{s.agent} · {s.status} {s.error}</p>)}
    </section>
  );
  const monthly = r.analytics.monthly ?? [];
  // the report is Markdown: show just the recommendations section as text
  const advice = r.report.split("## Recommendations")[1]?.split("\n## ")[0]
    .replace(/\*\*|^- /gm, "").trim().split("\n") ?? [];

  function download() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([r!.report], { type: "text/markdown" }));
    link.download = `report-${run.id}.md`;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  return (
    <>
      <div className="grid">
        {KPIS.filter((k) => r.facts[k]).map((k) => (
          <div className="card" key={k}><small>{r.facts[k].label}</small><h2>{r.facts[k].value}</h2></div>
        ))}
        {r.analytics.forecast && (
          <div className="card"><small>Next month forecast ({r.analytics.forecast.model})</small>
            <h2>{Math.round(r.analytics.forecast.next).toLocaleString()}</h2></div>
        )}
      </div>
      <section className="card">
        <h2>Revenue and profit by month</h2>
        <ResponsiveContainer height={260}>
          <LineChart data={monthly}>
            <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
            <XAxis dataKey="month" /><YAxis width={80} /><Tooltip /><Legend />
            <Line dataKey="revenue" stroke="#38bdf8" />
            <Line dataKey="profit" stroke="#34d399" />
          </LineChart>
        </ResponsiveContainer>
        <p>{r.analytics.trend} {r.analytics.seasonality}</p>
        {r.analytics.year_on_year && <p>
          Year on year against {r.analytics.year_on_year.compared_with}:{" "}
          {Math.round(r.analytics.year_on_year.change).toLocaleString()}
          {r.analytics.year_on_year.pct != null && ` (${r.analytics.year_on_year.pct.toFixed(1)}%)`}
        </p>}
        {r.analytics.change_point && <p>
          Lasting shift from {r.analytics.change_point.month}:{" "}
          {r.analytics.change_point.pct.toFixed(1)}% in average monthly revenue.
        </p>}
      </section>
      <section className="card">
        <h2>Revenue by region, latest month</h2>
        <ResponsiveContainer height={220}>
          <BarChart data={r.analytics.regions}>
            <XAxis dataKey="region" /><YAxis width={80} /><Tooltip />
            <Bar dataKey="revenue" fill="#818cf8" />
          </BarChart>
        </ResponsiveContainer>
      </section>
      {r.customers && <section className="card">
        <h2>Customers, {r.customers.month}</h2>
        <table><tbody>{r.customers.segments.map((s) => (
          <tr key={s.segment}><td>{s.segment}{s.segment === "lapsed" && " (previous month revenue)"}</td>
            <td>{s.customers}</td><td>{Math.round(s.revenue).toLocaleString()}</td></tr>
        ))}</tbody></table>
        {r.customers.top_fifth_share != null &&
          <p>Top fifth of customers: {r.customers.top_fifth_share}% of revenue.</p>}
      </section>}
      {r.quality && <section className="card">
        <h2>Data quality: {r.quality.score}/100</h2>
        {Object.entries(r.quality.penalties).map(([why, points]) => (
          <p key={why}>{why}: -{points}</p>
        ))}
      </section>}
      <section className="card">
        <h2>Anomalies</h2>
        {r.anomalies.length === 0 && <p>None flagged.</p>}
        {r.anomalies.map((a) => (
          <p key={a.segment}><b className="error">{a.severity}</b> {a.segment}: {a.reason}</p>
        ))}
      </section>
      <section className="card">
        <h2>Recommendations</h2>
        <p><span className={r.approved ? "ok" : "error"}>{r.approved ? "Passed review" : "Not approved"}</span>
          {" "}· {r.mode} · {r.review}</p>
        {r.recommendations
          ? r.recommendations.map((d, i) => <article key={i}>
              <h3>{d.action}</h3>
              <p><b>Priority:</b> {d.priority} · <b>Confidence:</b> {d.confidence}</p>
              <p><b>Problem:</b> {d.problem}</p>
              <p><b>Evidence:</b> {d.evidence.join("; ")}</p>
              <p><b>Business impact:</b> {d.impact}</p>
              <p><b>Expected outcome:</b> {d.expected_outcome}</p>
              <p><b>Risks:</b> {d.risks.join(" ")}</p>
              <p><b>How to check:</b> {d.verification}</p>
              <small>{d.confidence_basis}</small>
            </article>)
          : advice.map((line, i) => <p key={i}>{line}</p>) /* runs saved before this change */}
        {!!r.recommendations?.length && <button className="ghost no-print"
          onClick={() => downloadFile(`/runs/${run.id}/recommendations.csv`, `run-${run.id}.csv`)
            .catch((e: Error) => alert(e.message))}>Download CSV</button>}
        {run.decision === "pending" && !canDecide && <p>Waiting for an admin to review.</p>}
        {run.decision === "pending" && canDecide && <div className="no-print">
          <p>Review the evidence, then record your decision. It cannot be changed.</p>
          <input placeholder="Comment (optional)" maxLength={500} value={comment}
            onChange={(e) => setComment(e.target.value)} />
          <button disabled={busy} onClick={() => onDecide("approved", comment)}>Approve</button>
          <button disabled={busy} className="ghost"
            onClick={() => onDecide("rejected", comment)}>Reject</button>
        </div>}
        {(run.decision === "approved" || run.decision === "rejected") &&
          <p className={run.decision === "approved" ? "ok" : "error"}>
            {run.decision === "approved" ? "Approved" : "Rejected"} by an admin
            {run.decision_comment && `: ${run.decision_comment}`}</p>}
        <h3>Evidence</h3>
        <table><tbody>{Object.entries(r.facts).map(([id, f]) => (
          <tr key={id}><td>{id}</td><td>{f.label}</td><td>{f.value}</td></tr>
        ))}</tbody></table>
      </section>
      {r.sources && <section className="card">
        <h2>Research sources</h2>
        {r.sources.length === 0 && <p>{r.research_note}</p>}
        {r.sources.map((s) => (
          <p key={s.url}>{s.fact_id}:{" "}
            <a href={s.url} target="_blank" rel="noopener noreferrer">{s.title}</a>{" "}
            <small>{s.domain} · published {s.published ?? "date not stated"} · retrieved {s.retrieved}
              {" "}· {s.relevance}</small></p>
        ))}
        {r.sources.length > 0 && <p><small>Matched by name only. Not verified, not used in the
          recommendations, and not proof of cause.</small></p>}
      </section>}
      <section className="card">
        <h2>Agent timeline</h2>
        {run.steps.map((s, i) => (
          <p key={i}><span className={s.status === "failed" ? "error" : "ok"}>●</span>{" "}
            {s.agent.replace("_", " ")} · {s.status} · {s.seconds.toFixed(2)}s
            {s.tokens > 0 && ` · ${s.tokens} tokens`} {s.error}
            {s.detail && <small> — {s.detail}</small>}</p>
        ))}
        <p>{run.tokens} tokens{run.cost != null && ` · about $${run.cost.toFixed(4)}`}</p>
      </section>
      <div className="no-print">
        <button onClick={() => window.print()}>Print / save as PDF</button>{" "}
        <button className="ghost" onClick={download}>Download full report</button>
      </div>
    </>
  );
}
