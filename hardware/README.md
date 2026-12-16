# Compiler-visible FPGA hardware

- `python/hardware/`: reusable Pypeline hardware IP, retaining the `hardware.*` module names.
- `python/*_component.py`: standalone compiler entries for typed reusable components.
- `boards/basys3/`: typed board definition, physical XDC constraints and `python/fpgatool_board/` board package.
- `components/`: typed component definitions and RTL sources.

Complete demonstration designs remain under `platform/fpgatool/examples/` for compatibility with existing source-oriented CLI commands. They import the hardware libraries rather than own them. Explicit compiler source manifests select individual files across these roots; adding an unrelated library file does not expand a production closure. Historical receipts retain their original paths.
