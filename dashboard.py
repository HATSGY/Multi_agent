import hmac
import logging
import os

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from app.analysis import OPTIONAL, REQUIRED, DataError, prepare
from app.graph import build

load_dotenv()

st.set_page_config(page_title="Ops Crew", layout="wide")
st.title("Ops Crew: why did sales change?")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
password = os.getenv("APP_PASSWORD")
if password:
    typed = st.text_input("Password", type="password")
    if not hmac.compare_digest(typed.encode(), password.encode()):
        st.stop()
file = st.file_uploader("Sales file (CSV or Excel)", type=["csv", "xlsx"])
if not file:
    st.stop()
try:
    raw = pd.read_csv(file) if file.name.lower().endswith("csv") else pd.read_excel(file)
except Exception:
    st.error("Could not read this file. Save it as a UTF-8 CSV or .xlsx and retry.")
    st.stop()

options = ["(none)"] + list(raw.columns)
mapping = {}
for box, field in zip(st.columns(6), REQUIRED + OPTIONAL):
    guess = next((i for i, c in enumerate(options) if str(c).lower() == field), 0)
    mapping[field] = box.selectbox(field, options, index=guess)
question = st.text_input("Your question", "Why did revenue change, and what should we do?")

dayfirst = st.checkbox("Dates are written day first (31/12/2026)", value=True)
if st.button("Run analysis", type="primary"):
    try:
        df, notes = prepare(raw, mapping, dayfirst)
        with st.status("Agents working") as status:
            result = build().invoke({"question": question, "df": df, "notes": notes})
            status.update(label="Finished", state="complete")
        st.markdown(result["report"])
        st.download_button("Download report", result["report"], "report.md")
        with st.expander("Agent log and token use"):
            st.table(result["trace"])
            st.write("Total tokens:", result.get("tokens", 0))
    except DataError as e:
        st.error(str(e))
    except Exception:
        logging.exception("Analysis failed")
        st.error("The analysis failed. Check the column mapping and the server log.")
