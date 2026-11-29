"""Usage:  python3 run_demo.py [bug_XXX] [--auto] [--no-rag]

MODEL and GEMINI_API_KEY are read from the environment or from .env (see .env.example).
Set NO_COLOR=1 for plain output.
"""
import json
import os
import sys
import time
import warnings

if os.path.exists(".env"):                     # minimal .env loader; real env vars win
    for line in open(".env"):
        k, sep, v = line.strip().partition("=")
        if sep and not k.startswith("#"):
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

# Keep the terminal readable: no model-loading progress bars or library warnings
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
warnings.filterwarnings("ignore")

from agent import console as c
from agent.agent import run_agent
from agent.llm import litellm_chat
from evaluator.benchmark import load_case
from evaluator.hidden_check import evaluate
from rag.retriever import load_retriever
from tools.target import NO_FAULT, Target

args = [a for a in sys.argv[1:] if not a.startswith("--")]
AUTO = "--auto" in sys.argv
case = load_case(args[0] if args else "bug_005")
BUG = case["bug_report"]
EXPECTED = case["expected_output"]


def approve(diff):
    if AUTO:
        return True
    c.rule("PATCH REVIEW", "yellow")
    c.block(diff, max_lines=60)
    answer = input("\n  " + c.style("Apply this patch? [y/N] ", "yellow", "bold"))
    return answer.strip().lower() == "y"


def save_run(record):
    """Store one demo run as results/runs/<case>_<timestamp>.json."""
    os.makedirs("results/runs", exist_ok=True)
    path = f"results/runs/{case['id']}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    try:
        record["trace"] = [json.loads(l) for l in open("trace.jsonl")]
    except (OSError, ValueError):
        record["trace"] = []
    json.dump(record, open(path, "w"), indent=2)
    return path


def show_summary(res, ev):
    c.rule("AGENT RESULT")
    c.field("Outcome", res["outcome"], c.status_color(res["outcome"]))
    attempts = res["fix_attempts"]
    c.field("Effort", f"{res['steps']} steps {c.DOT} {attempts} fix attempt{'s' * (attempts != 1)}"
                      f" {c.DOT} {res['seconds']}s")
    c.field("Root cause", res["root_cause"] or "(none stated)")
    if retriever is not None:
        q = res["rag_queries"]
        auto = sum(1 for x in q if x.get("auto"))
        c.field("Docs", f"{len(q)} documentation quer{'y' if len(q) == 1 else 'ies'}"
                        f" ({auto} automatic)")
    if res["patch"]:
        print()
        c.block(res["patch"], indent=2, max_lines=40)

    c.rule("HIDDEN EVALUATOR")
    print("  " + c.style("UART output", "dim"))
    c.block(ev["uart"] or "(no output)", colorize=None)
    fixed = ev["verdict"] == "PASS"
    execution = "SUCCESS" if ev["status"] == NO_FAULT else ev["status"] or "N/A"
    print()
    for label, value in (("BUILD", ev["build"]), ("EXECUTION", execution),
                         ("BUG STATUS", "FIXED" if fixed else "NOT FIXED"),
                         ("EVALUATION", "PASS" if fixed else "FAIL")):
        print("  " + c.style(f"{label}:".ljust(LABEL_W), "bold")
              + c.style(value, "bold", c.status_color(value)))
    if not fixed:
        c.field("Reason", ev["reason"], "yellow")


LABEL_W = 12

c.rule("EMBEDDED DEBUGGING COPILOT", "magenta")
c.field("Case", f"{case['id']} ({case.get('category', 'uncategorised')})")
c.field("Bug report", BUG)
c.field("Expected", f"  {c.ARROW}  ".join(EXPECTED))
c.field("Model", os.environ.get("MODEL", "(MODEL not set)"))
if c.COLOR:
    print("  " + c.style(f"Loading the documentation index{c.MORE}", "dim"), end="\r", flush=True)
retriever = None if "--no-rag" in sys.argv else load_retriever()
if c.COLOR:
    print("\033[2K", end="")
c.field("RAG", "on" if retriever else "off", "green" if retriever else "yellow")
c.field("Patches", "auto-approved (--auto)" if AUTO else "need your approval",
        "yellow" if AUTO else None)

record = {"case": case["id"], "model": os.environ.get("MODEL"), "bug_report": BUG,
          "expected_output": EXPECTED, "rag": retriever is not None,
          "started": time.strftime("%Y-%m-%d %H:%M:%S")}
t0 = time.time()
t = Target(f"fw/{case['id']}")
try:
    res = run_agent(t, litellm_chat, BUG, EXPECTED, approve=approve, retriever=retriever)
except Exception as e:                # record failed runs too (e.g. API errors)
    record.update(error=f"{type(e).__name__}: {e}", seconds=round(time.time() - t0, 1))
    path = save_run(record)
    c.rule("RUN FAILED", "red")
    c.field("Error", record["error"], "red")
    c.field("Saved", path)
    raise
finally:
    t.stop()          # always clean up, even if the LLM call crashes

ev = evaluate(t.ws, case["id"])
show_summary(res, ev)
record.update(agent=res, seconds=round(time.time() - t0, 1),
              evaluation={k: ev[k] for k in ("verdict", "build", "status", "uart", "reason")})
path = save_run(record)
print()
c.field("Saved", path, "dim")
print()
