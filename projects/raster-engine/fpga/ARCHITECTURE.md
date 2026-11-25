# FPGA raster-engine — minimal implementation diagram

Current **RY03 dynamic RECT + TEXT** target, Basys 3 / XC7A35T. Host software
lays out text and assigns active lanes; FPGA rasterizes square rectangles and
positioned 1-bit glyphs. Fixed palette; no framebuffer, linked list, rounded
corners or antialiasing.

```mermaid
flowchart TB
    H["Host compiler → SPI flash<br/>Y events + compressed glyphs + palette"]
    L["Boot/reload SPI loader<br/>Header, bounds, 32-bit byte-sum checks"]
    M["Scene BRAM<br/>Events: 4096 × 80 bits<br/>Y pointers: 2048 × 16 bits<br/>Packed font: 2048 × 16 bits"]
    Y["Y producer: build row n+1<br/>64 × 69-bit active descriptors in LUT RAM<br/>Refresh 64 lanes: one per 3 clocks<br/>Sweep 1920 pixels: one per clock"]
    C["64 parallel RECT/glyph lanes<br/>Local boundary counters + 21-bit mask shift<br/>Registered visibility → coverage<br/>6 registered max-layer stages → run encoder"]
    B["Ping-pong X BRAM<br/>2 × 2048 × 18 bits<br/>Write row n+1 while reading row n"]
    X["X consumer: execute row n<br/>Synchronous prefetch → 8 × 18-bit FIFO<br/>Endpoint compare: up to 1 run/clock"]
    P["64 × 12-bit palette in LUT RAM<br/>Registered index → synchronous lookup<br/>RGB444 + equally delayed sync → VGA"]
    H --> L --> M --> Y --> C
    C -->|"exclusive end X: 11 bits; layer: 6 bits"| B
    B --> X --> P
    L -. palette writes .-> P
```

Implementation constraints that preserve resource use:

- **Clock / schedule:** two cascaded MMCMs convert 100 MHz to 148.5 MHz;
  all rendering, RAM ports and SPI logic share that clock (SPI SCK 4.95 MHz).
  VGA is 1920 × 1080 at 60 Hz, total 2200 × 1125. One sequential Y worker
  gets 2200 clocks per row; row 0 starts in vertical blank. Swap at X=1928,
  after flushing X reads at 1920. Commit after the final write; row/epoch tags
  prevent partial or stale publication. Errors blank output while sync runs.
- **Composition:** each of 64 lanes stores two 11-bit countdowns, a 6-bit
  layer, a solid bit and a 21-bit shift register, plus advance/visibility and
  6-bit coverage registers. Highest covered layer wins (63 two-input 6-bit
  max units in six pipeline stages); layer 0 is background. Emit a run on
  layer change and a final endpoint 1920. X words use 17 payload bits plus
  one reserved zero bit.
- **Memory mapping:** fixed capacities regardless of scene occupancy;
  synchronous reads, one-clock BRAM latency. Events use ten 4096 × 8 banks
  (**10 RAMB36**); pointers and font each use two 2048 × 8 banks
  (**2 RAMB18 each**). Font stores 9-bit row IDs in 16-bit words and up to
  512 packed 21-bit patterns; two read ports decode a row every three clocks.
  Each X buffer uses separate 2048 × 8/8/2 banks (**6 RAMB18 total**).
  Keep payload off parity pins and avoid native BRAM cascades.
- **Board support:** retain loader validation, scheduler/scanout checks,
  fault latches, write/checksum counters, maximum-job timer and 115200-baud
  UART diagnostics when comparing whole-design utilization.

Recorded mapped baseline: **9,963 LUTs, 5,675 FFs, 533 CARRY4, 1 DSP48E1,
10 RAMB36 + 10 RAMB18 (15 full blocks), 2 MMCMs, 4 BUFGCTRL**.
Routed pixel clock: 154.01 MHz against 148.5 MHz required. These are reference
counts, not an exact prediction for another HDL/toolchain.

Sources: [scene integration](scene_top.py), [scene memories](scene_memory.py),
[Y producer](scene_y.py), [compositor](compositor.py),
[buffer scheduler](pingpong.py), [X scanout](scanout.py),
[packed font](packed_font.py). Baseline: local
`fpga/build/font-verification.json` (ignored build artifact).
