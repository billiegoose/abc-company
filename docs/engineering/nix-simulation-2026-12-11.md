# Nix simulation and HDL capture — 2026-12-11

Task #83. The registered `tests/uart-text-capture` fixture uses the maintained
Nix simulation compiler, reusable as-written elaboration, Verilator compilation,
and a separate capture check. The pinned Verilator parser allows up to one
million preprocessor tokens per line because the unchanged generated ROM
concatenation exceeds its default 40,000-token limit. Board implementation and physical qualification
are **not applicable**. No physical equipment is used by these stages.

## Entry points and identities

On the designated Intel Mac, use the shared offline Linux execution adapter:

```sh
./fpga build .#checks.x86_64-linux.uart-text-hdl-capture
./fpga qualify --target tests/uart-text-capture
```

Linux Nix also exposes `.#tests--uart-text-capture`,
`.#tests--uart-text-capture--elaborate`, and
`.#tests--uart-text-capture--simulator`. The last output contains
`bin/simulator`; it uses the existing monitor's `VGA_MONITOR_STREAM`,
`VGA_MONITOR_FORMAT`, and `VGA_MONITOR_FRAMES` variables. UART stimulus uses
`FPGATOOL_SIM_UART_FILE` and `FPGATOOL_SIM_UART_BAUD`; execution can be bounded by
`FPGATOOL_SIM_CYCLES`. Host execution must retain the normal storage guard.
The executable is Linux software, not a native macOS binary.

The check sends the unchanged 339-byte `anana-readme-example.txt` fixture at
115200 baud using the existing 8-N-1 driver with an additional idle stop period.
It receives four complete 1920×1080 frames with stimulus, then four without it.
Every control frame must be black; the stimulated fourth frame must have more
than one color and a positive pixel difference from the control. This is
**not an exact rendered-text comparison**. The evidence tests deliberately
accept a single changed pixel to preserve that distinction.

`verification.json` records compiler revision/NAR and patch identities,
immutable source and tool paths, generated RTL, driver and executable hashes,
stimulus identity, baud and cycle controls, pixel metrics, and hashes of every
capture, numbered frame, final frame and diagnostic file. Named qualification
copies and verifies this evidence and retains the Nix execution receipt.
Fixture and verification changes do not invalidate the reusable simulator;
identical immutable compilation inputs reuse their Nix output.

## Interactive and project simulation

`./fpga sim SOURCE` keeps native host compilation and monitor presentation,
while elaboration uses `fpgaSimulation.x86_64-linux` with an explicit immutable
snapshot of the design's local Python/assets and shared examples. Both the
registered fixture and development inputs use `nix/packages/simulation.nix`,
`pipelinec-simulation`, the pinned simulation shell and `simulation/elaborate.py`.
There is no compiler checkout or bitstream build in this HDL path. Native
compiler versions, HDL/input bytes, custom driver and monitor bytes identify
the host executable cache independently of its export directory.

Frame and cycle limits, optional UART input, screenshot export, live ffplay,
and the native `--sim-backend python` workflow remain available. `--vga-mode`
remains a Python backend option; the HDL monitor recovers timing from sync.
The native Python backend and project test runners still prepare their patched
Python simulation runtime; they do not invoke FPGA bitstream compilation.

The raster frame, lease, scene-reload and font-reload verifiers retain their
existing stimuli and assertions. Their custom drivers now compile and execute
inside the shared admitted operation and participate in the executable cache
identity. The runtime scene-reload check retains its exact pixel/write/ownership
assertions, separate from the weaker UART fixture check. Its staged generated
Python and binary assets are explicit inputs to the same Nix elaboration stage.

The retained runtime raster elaboration exceeded the default 4 GiB memory
limit during Yosys flattening (confirmed by the guest kernel's cgroup OOM
record). The retained raster HDL verifiers select the bounded `simulation` execution
profile: 7 GiB memory, no swap, the existing read-only/network boundary and
768 MiB temporary filesystem, at least 7 GiB guest memory available before a
cold writer, and at least 2 GiB remaining enforced store quota. This reserves
headroom for HDL output rather than the full raster implementation graph's
8 GiB store minimum. The registered UART check and ordinary interactive HDL commands keep the default profile.
Neither profile changes compiler inputs or hardware semantics.

## Validation

- Raster native suites: 172 base and 9 maintained-overlay tests passed, zero skips.
- Runtime exact HDL: unchanged digest control and four actual replacements passed;
  24,414 ordered asset writes, 21 exact admitted frames, 2 startup black frames,
  and 47,692,800 verified active pixels, no faults. The font had 1,024 cold writes,
  one publication and no post-boot active/staging writes.
- HDL and native Python CLI backends each captured a 640×480 frame and exported
  a screenshot. Python used explicit VGA mode; HDL reused its compilation cache.
  A deliberately insufficient HDL cycle bound failed before capture.
- Host capture/cache/replay tests: 12 passed. Execution adapter tests: 32 passed,
  including rejection of insufficient simulation store or memory before writing.

- Final host regression suite: 121 tests passed (simulation, registry, recipes,
  CLI, Nix execution/development and qualification).
- Pinned simulation shell: 11 portable capture/cache tests passed. Registry and
  qualification replay tests use the host's provisioned Nix library; the generic
  test container does not contain that library.
- Warm runtime resolution reused both the same Nix elaboration derivation and
  native executable. Elaboration NAR: `sha256-bj+J2o/QXhCoo1VT5NbeO4kxY2QGEAONM3iX7quw+e8=`
  (156,099,312 bytes). Native executable SHA-256:
  `0e0ed369c31933fb02f7f2534d2690cf5e4db89420f23218a90af22cd98654ac`.

Named qualification and retained evidence identities are recorded below after
closeout.
