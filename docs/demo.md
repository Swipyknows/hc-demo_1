# Final demonstration

Scenario: unregistered function-pointer callback (`bug_001`). Run inside WSL/Ubuntu from
the repository root. `.env` must contain `MODEL` and `GEMINI_API_KEY`.

1. **Show the bug:** `uv run python -m tools.gdb_session bug_001`. Only `boot ok` is
   printed, and the run ends in a HardFault with `INVSTATE`.
2. **Run the agent:** `uv run python run_demo.py bug_001`.
   - OBSERVE: the build succeeds, QEMU reports `HARDFAULT`, and fault documentation is retrieved.
   - AGENT LOOP: GDB shows `rx_callback = 0x0`, and the agent proposes `rx_callback = on_rx;`.
   - Approve the patch with `y`.
   - The final verdict is `BUILD: SUCCESS`, `EXECUTION: SUCCESS`, `BUG STATUS: FIXED`,
     `EVALUATION: PASS`.
3. **Dashboard:** `uv run streamlit run dashboard/app.py`. Open the run you just made, then
   the **Experiments** tab.

If the network or API is unavailable, show a saved run in the dashboard instead.
