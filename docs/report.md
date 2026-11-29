# Project Report: Agentic AI-Based Hardware-Aware Embedded C Debugging Copilot

## 1. Goal

Build an AI system that finds, fixes and verifies bugs in Embedded C firmware by running the
firmware in a simulated microcontroller, rather than only reading the code. Everything runs
in software: ARM GCC, QEMU (STM32F205 / Cortex-M3), GDB, Gemini through LiteLLM, and a RAG
knowledge base of ARM and ST manuals.

## 2. System

The architecture diagrams are in [architecture.md](architecture.md).

| Component | Implementation |
|-----------|----------------|
| Firmware and simulator | `fw/` (shared startup, linker script, 10 bug cases), ARM GCC, QEMU `netduino2` |
| Debugging tools | `tools/target.py`: build, run, UART capture, sandboxed GDB, decoded fault registers, patching |
| AI agent | `agent/`: one Gemini agent with 9 tools; Observe → Analyze → Debug → Fix → Verify |
| Hardware-aware RAG | `rag/`: PyMuPDF → chunks → Sentence Transformers → ChromaDB (2,075 chunks from 5 manuals) |
| Evaluation and dashboard | `evaluator/` (hidden evaluator, experiments, metrics), `dashboard/app.py` (Streamlit) |

**Safety:**
- The agent can use only its 9 tools. GDB commands that reach the host (`shell`, `python`,
  `$_shell()`, file I/O) are rejected.
- Only `main.c` can be edited, and the user approves every patch.
- Each run is limited to 25 steps and 3 fix attempts.
- The hidden evaluator rebuilds the firmware from a clean copy.

## 3. Benchmark

The benchmark has 10 seeded bugs, one per category in the specification. Each reproduces in
QEMU and is fixed by its hidden reference patch (`python -m evaluator.benchmark`: 10/10 valid).

| Case | Category | Symptom |
|------|----------|---------|
| bug_001 | Pointer error | HardFault (INVSTATE) after `boot ok` |
| bug_002 | Memory error | `log corrupt` |
| bug_003 | Register error | `tick timeout` |
| bug_004 | UART error | No serial output |
| bug_005 | Interrupt error | Unhandled SysTick exception |
| bug_006 | Bit manipulation | Wrong LED/buzzer state |
| bug_007 | Buffer error | Corrupted FIFO data |
| bug_008 | Initialization error | HardFault (DIVBYZERO) |
| bug_009 | Control-flow error | Infinite loop |
| bug_010 | Timing error | `sensor timeout` |

## 4. Experiments

- **Experiment A, basic LLM:** one Gemini call with the bug report, expected output and
  `main.c`. It returns a root cause and one patch, with no tools, runtime data or retries.
- **Experiment B, agentic system:** the full agent with QEMU, GDB, RAG, iterative tools and
  runtime verification.

Both used the same model (`gemini-3.1-flash-lite`), the same 10 cases, one run per case, and
the same hidden evaluator.

### Results

| Metric | Exp A: basic LLM | Exp B: agentic system |
|--------|-----------------:|----------------------:|
| Root-cause accuracy | 90% | **100%** |
| Fix success rate | 90% | **100%** |
| Compilation success | 90% | **100%** |
| Runtime correctness | 90% | **100%** |
| Average debugging time | **26.2 s** | 85.1 s |
| RAG retrieval accuracy | n/a | 100% (4 of 4 runs that retrieved documents) |

| Case | A | B (steps) |
|------|---|-----------|
| bug_001 | FAIL (malformed reply, no patch) | PASS (4) |
| bug_002 | PASS | PASS (13) |
| bug_003 | PASS | PASS (7) |
| bug_004 | PASS | PASS (3) |
| bug_005 | PASS | PASS (10) |
| bug_006 | PASS | PASS (3) |
| bug_007 | PASS | PASS (4) |
| bug_008 | PASS | PASS (4) |
| bug_009 | PASS | PASS (10) |
| bug_010 | PASS | PASS (4) |

The raw data is in `results/experiments.json` and `results/experiments.csv`. Every B run is
viewable step by step in the dashboard.

### Metric definitions

- **Root-cause accuracy:** the stated root cause contains one of the case's hidden keywords,
  meaning the faulty identifier or the defect mechanism.
- **Fix success:** the hidden evaluator passes and the root cause is correct.
- **Compilation success:** a patch was produced, applied and compiled.
- **Runtime correctness:** the hidden evaluator passes (no fault or hang, and the expected UART
  lines appear in order).
- **Debugging time:** wall-clock time of the debugger itself, excluding evaluation.
- **RAG retrieval accuracy:** a retrieved chunk contains a hidden documentation keyword for
  that case (for example `INVSTATE` for bug_001).

## 5. Discussion

- **The agent was more reliable.** It fixed every case, and each fix was checked in QEMU
  before it finished. The baseline cannot check its own answer. In an earlier trial its
  bug_001 patch failed to compile, and in the final run its reply was malformed.
- **Runtime evidence decides the hardware bugs.** For bug_001, GDB showed
  `rx_callback = 0x0`, which pinpoints the NULL callback. In one earlier baseline trial,
  reading the source alone led the LLM to blame the UART instead.
- **RAG helped on faults.** Every faulting run retrieved relevant manual pages, for example
  the CFSR INVSTATE and DIVBYZERO descriptions, and 4 of 4 retrievals were relevant.
- **Cost.** The agent is slower (85 s vs. 26 s on average) because it builds, runs and
  inspects the firmware several times.

## 6. Limitations

- **The benchmark is source-visible.** Every bug can be seen in `main.c`, so a strong LLM can
  often fix it without running anything. Harder cases, such as a wrong register address that
  only the datasheet or GDB reveals, would separate the two systems more.
- **Small sample.** There was one run per case on 10 cases, and LLM output varies between
  runs, so a 10-point difference is one case.
- **Root-cause scoring is keyword-based.** Three keyword lists were extended after a first
  scoring pass missed correct answers worded differently ("sample count", "NOT of the
  mask", "boundary condition"). The rules apply equally to A and B.
- **Timing depends on the network.** API stalls on a slow connection inflated some times
  (for example A on bug_004 took 117 s).

## 7. How to reproduce

```bash
uv sync && uv run python -m rag.ingestion
uv run python -m evaluator.benchmark        # 10/10 cases valid
uv run python -m evaluator.experiments      # Experiment A and B
uv run streamlit run dashboard/app.py       # view results
uv run pytest                               # tests
```
