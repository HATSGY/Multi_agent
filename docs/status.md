# Status against the specification (31 December 2026)

Checks on `main`: 165 tests pass, 94% line coverage of `app/`, Ruff and MyPy pass, frontend
builds, `npm audit` clean, `pip-audit` clean apart from one named pillow exception.

| Criterion | State |
|---|---|
| Six agents, typed contracts, routing, human approval | Done |
| Dataset validation; KPI and anomaly tests | Done, on synthetic data |
| Traceable research and evidence-linked recommendations | Done; live Tavily not verified |
| Reviewer | Partial: code checks caught 6 of 10 bad cases written by the rules' author |
| Organisations, roles, tenant isolation, migrations | Done; isolation is in application code |
| Reports | Partial: Markdown and CSV; PDF only via browser printing |
| Execution trace, tokens, cost | Per-agent table; cost only if prices are configured |
| CI | Tests, frontend, Docker smoke test, security scans |
| Security | Hardened; no independent review; results stored unencrypted |
| HTTPS deployment | Written, never run on a real domain |

## Not built
OpenTelemetry, Prometheus, Grafana; evaluation dashboard; separate anomaly, research and
recommendation screens; browser end-to-end tests; object storage; dataset versions; separate
KPI, anomaly, report and feedback tables; shared rate limiter.

## Not verified
Live Gemini quality for the current prompts, live Tavily, the new screens in a real browser by
the author of these changes. `docs/dashboard.png` shows an earlier screen.

## Next, in order of value
1. Deploy once on a real domain and rehearse restore there.
2. Have someone else write 30 reviewer cases and re-measure.
3. Run the live Gemini evaluation on real, anonymised sales files.
4. Browser tests for upload, approve and delete.
