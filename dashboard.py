import hmac
import logging
import os

import streamlit as st
from dotenv import load_dotenv

from app.adapter import day_first, guess, read_file
from app.analysis import DataError
from app.graph import build
from app.ui import cards, header

load_dotenv()
st.set_page_config(page_title="Ops Crew", page_icon="⚡", layout="wide")
header()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

password = os.getenv("APP_PASSWORD")
with st.sidebar:
    st.subheader("Workspace")
    if password:
        typed = st.text_input("Password", type="password")
        if not hmac.compare_digest(typed.encode(), password.encode()):
            st.info("Enter the password to continue.")
            st.stop()
    file = st.file_uploader("Sales file (CSV or Excel)", type=["csv", "xlsx"])

slot = st.empty()
status: dict = {}
if not file:
    cards(slot, status)
    st.info("Upload a sales file in the sidebar to start.")
    st.stop()
try:
    key = (file.name, file.size)
    if st.session_state.get("file_key") != key:
        with st.spinner("Reading file. Large Excel files can take minutes."):
            st.session_state.update(file_key=key, raw=read_file(file))
    raw = st.session_state["raw"]
except Exception:
    st.error("Could not read this file. Save it as a UTF-8 CSV or .xlsx and retry.")
    st.stop()

found = guess(raw.columns)
ready = found["date"] is not None and (
    found["revenue"] is not None or (found["units"] is not None and found["price"] is not None))
with st.sidebar:
    options = ["(none)"] + list(raw.columns)
    mapping = {}
    with st.expander("Column mapping", expanded=not ready):
        for field, column in found.items():
            mapping[field] = st.selectbox(field, options,
                                          index=options.index(column) if column else 0)
    default = day_first(raw[mapping["date"]]) if mapping["date"] != "(none)" else True
    dayfirst = st.checkbox("Dates are day first (31/12/2026)", value=default)

question = st.text_input("Ask your crew", "Why did revenue change, and what should we do?")
signature = (file.name, file.size, tuple(mapping.values()), question, dayfirst)

if st.button("🚀 Run analysis", type="primary"):
    st.session_state.pop("run", None)
    try:
        state = {"question": question, "raw": raw, "mapping": mapping, "dayfirst": dayfirst}
        status = {"data_engineer": "run"}
        cards(slot, status)
        for update in build().stream(dict(state), stream_mode="updates"):
            for node, out in update.items():
                state.update(out)
                node = node.removesuffix("_agent")
                step = out["trace"][-1]["status"]
                status[node] = {"done": "done", "skipped": "skip", "failed": "fail"}[step]
                if node == "reviewer" and not out["approved"]:
                    retry = state["attempts"] < 3 and not out.get("final")
                    status.update({"strategist": "run"} if retry else {"reviewer": "fail"})
            cards(slot, status)
        st.session_state["run"] = (signature, state, status)
    except DataError as e:
        st.error(str(e))
    except Exception:
        logging.exception("Analysis failed")
        st.error("The analysis failed. Check the column mapping and the server log.")

saved = st.session_state.get("run")
if not saved or saved[0] != signature:
    cards(slot, status)
    st.stop()

_, result, status = saved
cards(slot, status)
df = result["df"]
monthly = df.groupby(df["date"].dt.strftime("%Y-%m"))["revenue"].sum()
now, before = monthly.iloc[-1], monthly.iloc[-2]

a, b, c, d = st.columns(4)
a.metric(f"Revenue {monthly.index[-1]}", f"{now:,.0f}", f"{now - before:,.0f}")
b.metric(f"Revenue {monthly.index[-2]}", f"{before:,.0f}")
c.metric("Gemini tokens", f"{result.get('tokens', 0):,}")
d.metric("Strategy by", "Gemini" if result["mode"] == "Gemini" else "Rules")

overview, outlook, report, log = st.tabs(
    ["📈 Overview", "🔮 Outlook", "📄 Report", "🧾 Agent log"])
with outlook:
    info = result["analytics"]
    st.write(info["trend"])
    st.write(info["seasonality"])
    if info["forecast"]:
        st.metric("Next month forecast", f"{info['forecast']['next']:,.0f}",
                  help=f"Model: {info['forecast']['model']}")
        st.caption("Backtest of each model (lower error is better)")
        st.dataframe(info["forecast"]["scores"], hide_index=True)
    else:
        st.info("A forecast needs at least 6 months of data.")
    for title, key in (("Regions", "regions"), ("Products", "products")):
        st.subheader(title)
        st.dataframe(info[key], hide_index=True)
    for line in info["correlations"]:
        st.write(line)
with overview:
    st.subheader("Revenue by month")
    st.area_chart(monthly, color="#38bdf8")
    last_two = df[df["date"].dt.strftime("%Y-%m").isin(monthly.index[-2:])]
    for column, dim, color in zip(st.columns(2), ("region", "product"), ("#a78bfa", "#34d399")):
        table = last_two.pivot_table(index=dim, columns=last_two["date"].dt.strftime("%Y-%m"),
                                     values="revenue", aggfunc="sum", fill_value=0)
        with column:
            st.subheader(f"Change by {dim}")
            change = table.iloc[:, -1] - table.iloc[:, -2]
            st.bar_chart(change.loc[change.abs().nlargest(10).index], color=color)
with report:
    st.markdown(result["report"])
    st.download_button("⬇️ Download report", result["report"], "report.md")
with log:
    st.dataframe(result["trace"], hide_index=True)
