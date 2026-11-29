"""Streamlit dashboard: displays saved debugging runs and the experiment comparison.

Run from the repository root:   uv run streamlit run dashboard/app.py
Runs are created by run_demo.py (results/runs/) and evaluator.experiments
(results/experiments.json).
"""
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)                                    # all project paths are repo-relative

import pandas as pd
import streamlit as st

from agent.runlog import list_runs
from evaluator.benchmark import load_case

st.set_page_config(page_title="Embedded Debugging Copilot", layout="wide")
GOOD = {"OK", "SUCCESS", "NO_FAULT", "PASS", "FIXED"}


def badge(value):
    return f":green[**{value}**]" if value in GOOD else f":red[**{value}**]"


def field(report, key):
    m = re.search(rf"^{re.escape(key)}:\s*(.*)$", report or "", re.M)
    return m.group(1).strip() if m else ""


def show_run(r):
    case = load_case(r["case"])
    trace = r.get("trace", [])
    agent = r.get("agent") or {}
    ev = r.get("evaluation") or {}
    observe = next((e["result"] for e in trace if e["step"] == 0 and e["tool"] == "analyze"), "")

    c1, c2 = st.columns([3, 2])
    c1.markdown("#### Bug description")
    c1.info(case["bug_report"])
    c2.markdown("#### Expected output")
    c2.code("\n".join(case["expected_output"]), language="text")
    with st.expander("Firmware source (main.c)"):
        st.code(open(os.path.join("fw", case["id"], "main.c")).read(), language="c")
    if r.get("error"):
        st.error(r["error"])

    st.markdown("### Compilation and runtime")
    a, b = st.columns(2)
    a.markdown(f"**Build:** {badge(field(observe, 'BUILD') or '?')}")
    b.markdown(f"**Run status:** {badge(field(observe, 'RUN STATUS') or '?')}")
    uart = field(observe, "UART OUTPUT")
    try:
        uart = ast.literal_eval(uart) if uart else ""
    except (ValueError, SyntaxError):
        pass
    a.markdown("**UART output**")
    a.code(uart or "(no output)", language="text")
    b.markdown("**GDB debugging information**")
    gdb = "\n".join(l for l in observe.splitlines() if l.startswith(("FAULT:", "CPU HALTED")))
    bt = observe.split("BACKTRACE:\n", 1)[1].split("SOURCE AROUND")[0] if "BACKTRACE:" in observe else ""
    b.code((gdb + "\n\n" + bt).strip() or "(none)", language="text")
    gdb_steps = [e for e in trace if e["tool"] in ("gdb_command", "fault_registers")]
    if gdb_steps:
        with st.expander(f"GDB commands run by the agent ({len(gdb_steps)})"):
            for e in gdb_steps:
                st.code(f"(gdb) {e['args'].get('command', e['tool'])}\n{e['result'][:1500]}",
                        language="text")

    st.markdown("### AI diagnosis")
    st.success(agent.get("root_cause") or "(no root cause stated)")
    docs = [q["query"] for q in agent.get("rag_queries", [])]
    if docs:
        st.caption("Documentation searched: " + "; ".join(docs))
    with st.expander(f"Agent steps ({len([e for e in trace if e['step'] > 0])})"):
        for e in trace:
            if e["step"] > 0:
                st.markdown(f"**[{e['step']}] {e['tool']}** {json.dumps(e['args'])[:150]}")

    st.markdown("### Suggested patch")
    st.code(agent.get("patch") or "(no patch)", language="diff")

    st.markdown("### Verification (hidden evaluator)")
    if ev:
        fixed = ev.get("verdict") == "PASS"
        status = ev.get("status", "NO_FAULT" if fixed else None)
        cols = st.columns(4)
        cols[0].markdown(f"**BUILD**  \n{badge(ev.get('build', 'SUCCESS' if fixed else '?'))}")
        cols[1].markdown(f"**EXECUTION**  \n{badge('SUCCESS' if status == 'NO_FAULT' else status or 'N/A')}")
        cols[2].markdown(f"**BUG STATUS**  \n{badge('FIXED' if fixed else 'NOT FIXED')}")
        cols[3].markdown(f"**EVALUATION**  \n{badge('PASS' if fixed else 'FAIL')}")
        st.code(ev.get("uart") or "(no output)", language="text")
        if not fixed:
            st.error(ev.get("reason", ""))


def runs_tab():
    files = list_runs()
    if not files:
        st.info("No runs yet. Run: `uv run python run_demo.py bug_001`")
        return
    path = st.selectbox("Run", files, format_func=os.path.basename)
    show_run(json.load(open(path)))


def experiments_tab():
    try:
        data = json.load(open("results/experiments.json"))
    except (OSError, ValueError):
        st.info("No results yet. Run: `uv run python -m evaluator.experiments`")
        return
    s = data["summary"]
    st.caption(f"Model `{data.get('model')}` · {data.get('generated')} · "
               "A = one LLM call with bug report + source · "
               "B = agent with QEMU, GDB, RAG and verification")
    metrics = {"Root-cause accuracy": "root_cause_accuracy",
               "Fix success rate": "fix_success_rate",
               "Compilation success": "compilation_success",
               "Runtime correctness": "runtime_correctness",
               "RAG retrieval accuracy": "rag_retrieval_accuracy"}
    table = pd.DataFrame({f"Exp {e}": {m: s[e].get(k) for m, k in metrics.items()} for e in s})
    st.bar_chart(table.fillna(0), stack=False, horizontal=True)
    shown = table.map(lambda v: "n/a" if pd.isna(v) else f"{v:.0%}")
    shown.loc["Avg debugging time"] = [f"{s[e]['avg_seconds']}s" for e in s]
    st.dataframe(shown, width="stretch")
    runs = pd.DataFrame(data["runs"])
    cols = ["experiment", "case", "category", "verdict", "root_cause_correct", "fix_success",
            "seconds", "steps", "root_cause"]
    st.dataframe(runs[[c for c in cols if c in runs]], width="stretch", hide_index=True)


st.title("Embedded C Debugging Copilot")
tab1, tab2 = st.tabs(["Debugging runs", "Experiments"])
with tab1:
    runs_tab()
with tab2:
    experiments_tab()
