import { Metrics } from "./api";

export default function Performance({ m }: { m: Metrics }) {
  return (
    <section className="card no-print">
      <h2>Performance</h2>
      <p>{m.runs} runs · {m.runs ? Math.round((m.succeeded / m.runs) * 100) : 0}% succeeded ·{" "}
        {m.tokens} tokens{m.cost != null && ` · about $${m.cost.toFixed(4)}`}</p>
      <div className="scroll">
        <table>
          <thead><tr><th>Agent</th><th>Calls</th><th>Failed</th><th>Average</th><th>Tokens</th></tr></thead>
          <tbody>{m.agents.map((a) => (
            <tr key={a.agent}><td>{a.agent.replace("_", " ")}</td><td>{a.calls}</td>
              <td>{a.failed}</td><td>{a.avg_seconds.toFixed(2)}s</td><td>{a.tokens}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </section>
  );
}
