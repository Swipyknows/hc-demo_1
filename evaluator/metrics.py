"""Evaluation metrics for the experiment comparison (Experiment A vs. B).

Per run:
  root_cause_correct  the stated root cause mentions at least one of the case's hidden
                      root_cause_keywords (the faulty variable, register, macro or function)
  compiled            a patch was produced, applied to main.c and the firmware builds
  runtime_correct     the hidden evaluator passes (no fault/hang, expected UART lines in
                      order, no forbidden output)
  fix_success         runtime_correct AND root_cause_correct (fixed for the right reason)
  rag_relevant        at least one retrieved chunk contains one of the case's hidden
                      doc_keywords (None when nothing was retrieved or no hardware
                      documentation applies to the case)
"""
from evaluator.hidden_check import load_hidden


def root_cause_correct(text, case_id):
    """Keywords with capitals (identifiers like Systick_Handler) match case-sensitively;
    all-lowercase keywords (phrases like 'off-by-one') match case-insensitively."""
    text = text or ""
    return any((k in text) if k != k.lower() else (k in text.lower())
               for k in load_hidden(case_id)["root_cause_keywords"])


def rag_relevant(rag_queries, case_id):
    kws = [k.lower() for k in load_hidden(case_id).get("doc_keywords", [])]
    hits = [h for q in rag_queries or [] for h in q.get("hits", [])]
    if not kws or not hits:
        return None
    return any(k in h.get("text", "").lower() for h in hits for k in kws)


def _rate(values):
    values = [v for v in values if v is not None]
    return round(sum(map(bool, values)) / len(values), 3) if values else None


def summarize(runs):
    """Aggregate metrics for one experiment's runs."""
    secs = [r["seconds"] for r in runs if r.get("seconds") is not None]
    return {
        "runs": len(runs),
        "errors": sum(1 for r in runs if r.get("error")),
        "root_cause_accuracy": _rate(r["root_cause_correct"] for r in runs),
        "fix_success_rate": _rate(r["fix_success"] for r in runs),
        "compilation_success": _rate(r["compiled"] for r in runs),
        "runtime_correctness": _rate(r["runtime_correct"] for r in runs),
        "avg_seconds": round(sum(secs) / len(secs), 1) if secs else None,
        "rag_retrieval_accuracy": _rate(r.get("rag_relevant") for r in runs),
    }
