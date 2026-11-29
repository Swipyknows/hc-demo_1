"""Experiment comparison on the benchmark (project specification, section 7).

  A  Basic LLM debugging: one LLM call with the bug report, expected output and main.c.
     No runtime evidence, GDB, documentation or retries. The proposed patch is applied once.
  B  Complete agentic system: the agent with QEMU, GDB, RAG, iterative tools and runtime
     verification (patches auto-approved).

Both are judged by the same hidden evaluator.

Usage:  python -m evaluator.experiments [--exp A|B] [bug_001 ...]
Writes results/experiments.json (summary + one record per run) and results/experiments.csv.
Re-running a case replaces its previous result.
"""
import csv
import json
import os
import sys
import time

from agent.runlog import load_env, quiet_libraries, save_run

load_env()
quiet_libraries()

from agent import console as c
from agent.agent import run_agent
from agent.llm import litellm_chat, parse_json_reply
from agent.prompts import BASELINE_SYSTEM, baseline_prompt
from evaluator.benchmark import list_cases, load_case
from evaluator.hidden_check import evaluate
from evaluator.metrics import rag_relevant, root_cause_correct, summarize
from tools.target import Target

RESULTS_JSON = "results/experiments.json"
RESULTS_CSV = "results/experiments.csv"
CSV_FIELDS = ["experiment", "case", "category", "root_cause_correct", "compiled",
              "runtime_correct", "fix_success", "verdict", "seconds", "steps", "fix_attempts",
              "rag_queries", "rag_relevant", "error", "root_cause"]


def _score(rec, workspace, patched):
    """Hidden evaluation + metrics, shared by both experiments. Returns the evaluation."""
    ev = evaluate(workspace, rec["case"])
    rec["verdict"], rec["uart"] = ev["verdict"], ev["uart"]
    rec["compiled"] = patched and ev["build"] == "SUCCESS"
    rec["runtime_correct"] = patched and ev["verdict"] == "PASS"
    rec["root_cause_correct"] = root_cause_correct(rec.get("root_cause"), rec["case"])
    rec["fix_success"] = rec["runtime_correct"] and rec["root_cause_correct"]
    return {k: ev[k] for k in ("verdict", "build", "status", "uart", "reason")}


def run_a(case):
    """Experiment A: single-shot LLM, no tools."""
    cid, t0 = case["id"], time.time()
    rec = {"experiment": "A", "case": cid, "category": case.get("category"), "steps": 1,
           "fix_attempts": 1, "rag_queries": 0, "rag_relevant": None, "root_cause": ""}
    t = Target(f"fw/{cid}", f"workspaces/expA_{cid}")
    source = open(os.path.join(t.ws, "main.c")).read()
    reply = litellm_chat([{"role": "system", "content": BASELINE_SYSTEM},
                          {"role": "user", "content": baseline_prompt(
                              case["bug_report"], case["expected_output"], source)}],
                         None)["content"]
    patched = False
    try:
        fix = parse_json_reply(reply)
        rec["root_cause"] = str(fix.get("root_cause", ""))
        diff, new_text = t.make_patch("main.c", fix.get("old_text", ""), fix.get("new_text", ""))
        t.apply_patch("main.c", new_text, diff)
        rec["patch"], patched = diff, True
    except (ValueError, AttributeError) as e:
        rec["patch_error"] = str(e)
    rec["seconds"] = round(time.time() - t0, 1)        # debugging time, not evaluation
    _score(rec, t.ws, patched)
    return rec


def run_b(case, retriever):
    """Experiment B: the full agent (auto-approved patches)."""
    cid, t0 = case["id"], time.time()
    trace = f"workspaces/expB_{cid}_trace.jsonl"
    t = Target(f"fw/{cid}", f"workspaces/expB_{cid}")
    try:
        res = run_agent(t, litellm_chat, case["bug_report"], case["expected_output"],
                        retriever=retriever, trace=trace, verbose=False)
    finally:
        t.stop()
    rec = {"experiment": "B", "case": cid, "category": case.get("category"),
           "root_cause": res["root_cause"], "outcome": res["outcome"], "steps": res["steps"],
           "fix_attempts": res["fix_attempts"], "patch": res["patch"],
           "rag_queries": len(res["rag_queries"]),
           "rag_relevant": rag_relevant(res["rag_queries"], cid),
           "seconds": round(time.time() - t0, 1)}
    ev = _score(rec, t.ws, bool(res["patch"]))
    run = {"case": cid, "experiment": "B", "model": os.environ.get("MODEL"),
           "bug_report": case["bug_report"], "expected_output": case["expected_output"],
           "rag": retriever is not None, "agent": res, "seconds": rec["seconds"],
           "evaluation": ev}
    rec["run_file"] = save_run(run, cid, trace)          # viewable in the dashboard
    return rec


def write_results(runs):
    runs = sorted(runs, key=lambda r: (r["experiment"], r["case"]))
    out = {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "model": os.environ.get("MODEL"),
           "summary": {e: summarize([r for r in runs if r["experiment"] == e])
                       for e in sorted({r["experiment"] for r in runs})},
           "runs": runs}
    os.makedirs("results", exist_ok=True)
    json.dump(out, open(RESULTS_JSON, "w"), indent=2)
    with open(RESULTS_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, CSV_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(runs)
    return out


def print_summary(summary):
    c.rule("EXPERIMENT COMPARISON")
    exps = sorted(summary)
    print("  " + "Metric".ljust(24) + "".join(f"Exp {e}".rjust(10) for e in exps))
    for label, key in [("Root-cause accuracy", "root_cause_accuracy"),
                       ("Fix success rate", "fix_success_rate"),
                       ("Compilation success", "compilation_success"),
                       ("Runtime correctness", "runtime_correctness"),
                       ("Avg debugging time", "avg_seconds"),
                       ("RAG retrieval accuracy", "rag_retrieval_accuracy")]:
        cells = [summary[e].get(key) for e in exps]
        cells = ["n/a" if v is None else f"{v}s" if key == "avg_seconds" else f"{v:.0%}"
                 for v in cells]
        print("  " + label.ljust(24) + "".join(x.rjust(10) for x in cells))


def main(argv):
    exps = [argv[argv.index("--exp") + 1].upper()] if "--exp" in argv else ["A", "B"]
    cases = [a for a in argv if a.startswith("bug_")] or list_cases()
    retriever = None
    if "B" in exps:
        from rag.retriever import load_retriever
        retriever = load_retriever()

    try:
        runs = json.load(open(RESULTS_JSON))["runs"]
    except (OSError, ValueError, KeyError):
        runs = []
    out = None
    for exp in exps:
        c.rule(f"EXPERIMENT {exp}: " + ("basic LLM" if exp == "A" else "agentic system"))
        for cid in cases:
            case = load_case(cid)
            print(f"  {cid}  ", end="", flush=True)
            try:
                rec = run_a(case) if exp == "A" else run_b(case, retriever)
            except Exception as e:                       # keep going; record the failure
                rec = {"experiment": exp, "case": cid, "category": case.get("category"),
                       "error": f"{type(e).__name__}: {e}", "root_cause": "",
                       "root_cause_correct": False, "compiled": False,
                       "runtime_correct": False, "fix_success": False, "verdict": "ERROR",
                       "seconds": None, "rag_relevant": None}
            runs = [r for r in runs if (r["experiment"], r["case"]) != (exp, cid)] + [rec]
            out = write_results(runs)                     # save after every case
            print(c.style(rec["verdict"].ljust(11), "bold", c.status_color(rec["verdict"]))
                  + f"root cause {'correct' if rec['root_cause_correct'] else 'wrong'}"
                  + f"  {rec.get('seconds')}s" + (f"  {rec['error'][:80]}" if rec.get("error") else ""))
    print_summary(out["summary"])
    print(f"\n  Saved {RESULTS_JSON} and {RESULTS_CSV}")


if __name__ == "__main__":
    main(sys.argv[1:])
