"""Shared helpers for every entry point (CLI demo, dashboard, experiments):
environment loading, quiet library output, and saving runs as JSON.
"""
import json
import os
import time
import warnings

RUNS_DIR = "results/runs"


def load_env(path=".env"):
    """Minimal .env loader (MODEL, GEMINI_API_KEY); real environment variables win."""
    if os.path.exists(path):
        for line in open(path):
            k, sep, v = line.strip().partition("=")
            if sep and not k.startswith("#"):
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def quiet_libraries():
    """No model-loading progress bars or library warnings in the terminal."""
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")   # no network fetch at import
    warnings.filterwarnings("ignore")


def read_trace(trace_path):
    try:
        return [json.loads(l) for l in open(trace_path)]
    except (OSError, ValueError):
        return []


def save_run(record, case_id, trace_path=None):
    """Store one agent run as results/runs/<case>_<timestamp>.json; returns the path."""
    os.makedirs(RUNS_DIR, exist_ok=True)
    path = os.path.join(RUNS_DIR, f"{case_id}_{time.strftime('%Y%m%d_%H%M%S')}.json")
    if trace_path:
        record["trace"] = read_trace(trace_path)
    json.dump(record, open(path, "w"), indent=2)
    return path


def list_runs():
    """Saved run files, newest first."""
    if not os.path.isdir(RUNS_DIR):
        return []
    return sorted((os.path.join(RUNS_DIR, f) for f in os.listdir(RUNS_DIR) if f.endswith(".json")),
                  key=os.path.getmtime, reverse=True)
