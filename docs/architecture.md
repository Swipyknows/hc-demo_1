# Architecture

## System overview

```mermaid
flowchart LR
    U["User: firmware + bug report<br/>+ expected output"]
    subgraph SIM["Firmware and simulator"]
        GCC["ARM GCC"] --> QEMU["QEMU netduino2<br/>STM32F205 / Cortex-M3"]
    end
    subgraph TOOLS["Debugging tools (tools/target.py)"]
        GDB["GDB via pygdbmi<br/>registers, backtrace, fault registers"]
        PATCH["Patch main.c<br/>(human approval)"]
    end
    AGENT["AI agent (agent/)<br/>Gemini via LiteLLM"]
    RAG[("RAG: ChromaDB<br/>ARM / ST manuals")]
    EVAL["Hidden evaluator"]
    DASH["Streamlit dashboard"]

    U --> AGENT
    AGENT -- build / run --> GCC
    QEMU -- UART --> AGENT
    QEMU <--> GDB --> AGENT
    AGENT -- retrieve_docs --> RAG
    AGENT -- apply_patch --> PATCH
    AGENT -- final main.c --> EVAL --> DASH
```

The agent can only call its 9 tools. GDB commands that reach the host shell or files are
rejected. Only `main.c` can be changed, and every patch needs human approval. The hidden
evaluator rebuilds the firmware in a fresh workspace.

## Agent loop

```mermaid
flowchart TD
    A["Bug report"] --> B["Observe: read source, build,<br/>run in QEMU, collect UART + fault info"]
    B --> F{"Fault?"} -- yes --> R["Retrieve fault documentation"] --> L
    F -- no --> L["LLM analysis"]
    L --> M{"More evidence needed?"}
    M -- yes --> T["GDB / RAG / source tools"] --> L
    M -- no --> P["Generate patch"] --> H{"User approves?"}
    H -- no --> L
    H -- yes --> V["Rebuild, rerun, verify"]
    V -- failed, attempts left --> L
    V -- passed --> E["Hidden evaluator: PASS / FAIL"]
```

Limits: 25 steps and 3 fix attempts per run.

## RAG pipeline

```mermaid
flowchart LR
    PDF["PDF manuals"] --> X["PyMuPDF text extraction"] --> C["1000-char chunks"]
    C --> E["Sentence Transformers<br/>all-MiniLM-L6-v2"] --> D[("ChromaDB")]
    Q["Query, e.g. 'CFSR INVSTATE'"] --> D --> S["Similarity search<br/>+ exact-term re-rank"] --> O["Top 4 chunks to the agent"]
```
