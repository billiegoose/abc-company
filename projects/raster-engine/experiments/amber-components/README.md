# Amber Components Basys 3 checkpoint

> Retirement notice (2026-12-12): historical `build` and `firmware` actions and their board-specific switches are no longer supported. The recorded results below remain historical evidence. `prepare`, `simulate`, and `simulate-file` remain available for regression work. For maintained hardware use `./fpga build --target raster-engine/runtime` from the repository root.

The November 27 fixed-radius prototype uses a radius-8 ROM, two ordered
endpoint banks and an eight-record insertion window. The renderer builds
row N+1 while composing row N. Registering the sorter comparisons and VGA
coordinate decodes separated the critical paths. The endpoint banks have
independent write-data gates. A dual-clock packet RAM keeps the 74.25 MHz
renderer independent of 148.5 MHz VGA scanout.

Eligible corners use radius 8. The six demo shapes smaller than 16 pixels
on an axis keep square corners in this checkpoint. The scene and font are
built into the bitstream. The board sources in `fpga/` are staged as an
overlay for the shared renderer and retain the timing-qualified datapath.

From the workspace root, after `./setup raster-engine`:

```sh
python3 projects/raster-engine/experiments/amber-components/build.py simulate
python3 projects/raster-engine/experiments/amber-components/build.py build
```

Builds produce a timing-gated SRAM image under
`platform/fpgatool/build/basys3/amber_components_fixed_radius_checkpoint/`.
Use `--output` for a fresh build directory. It leaves earlier board images
and timing reports available for comparison. `--seed` selects the router
seed.

The reference build matched 2,073,600 RGB444 pixels in two-clock HDL
simulation. The host replay found 274 entrants, a peak of eight pending
records and a geometry bound of 308 renderer clocks per row. The pin audit
found 5,009 LUTs, 4,365 flip-flops, 10 RAMB36 and one RAMB18. Routed setup
margin was +1.50 ns at 148.5 MHz and +1.69 ns at 74.25 MHz. The timing tool
reported zero hold violations. The Basys 3 SRAM loader subsequently
reported DONE for the tested image with SHA-256
`f96fcc9a708952b63ad13a94dbf51046d26b0e761d7ebe36eebb91358fc22e11`.

## Original scene radii

Pass `--scene-radii` to `prepare`, `simulate` or `build` to use the original
Amber Components geometry. The scene compiler groups each rectangle side
by its top and bottom radii. Each solid endpoint carries the four-bit pair
index in the field that text endpoints use to identify glyph sources.
A dual-read ROM stores two-bit shrink and grow deltas. The successor
uses those deltas on the previous row's ordered endpoints and publishes
to the other bank.

The compiler checks every surviving endpoint against direct circle
evaluation on all 1,080 rows before admitting the scene. Amber Components'
12 nonzero radii form 16 pairs including the square pair. The largest
leftward movement is three pixels, peak frontier occupancy is eight, and
the geometry bound is 359 renderer clocks per row. The experiment accepts
up to 16 pairs, radii through 31 and deltas through three pixels. Curved
rectangles must fit inside the viewport.

```sh
python3 projects/raster-engine/experiments/amber-components/build.py simulate --scene-radii
python3 projects/raster-engine/experiments/amber-components/build.py build --scene-radii
```

The original-radius build matched all 2,073,600 RGB444 pixels in HDL
simulation. One RAMB18 holds the curve deltas. Routed setup margin was
+0.53 ns at 148.5 MHz and +3.25 ns at 74.25 MHz, with zero reported hold
violations.

## Writable curve BRAM checkpoint

The `--boot-curves` experiment isolates runtime curve memory writes from
flash and full-scene replacement. The original scene assets remain baked
into the bitstream. A configuration-initialized source emits all 1,024
two-bit curve entries into an initially zero-filled writable curve BRAM.
Rendering is not admitted until the last write has retired.

```sh
python3 projects/raster-engine/experiments/amber-components/build.py simulate --scene-radii --boot-curves --output amber_curve_boot_simulation
python3 projects/raster-engine/experiments/amber-components/build.py build --scene-radii --boot-curves --output amber_curve_boot_board --seed 1
```

Qualified November 28, 2026:

- Native tests verified ordered, exactly-once initialization before READY
  and read-first equivalence of the two-bit writable dual-port memory.
- Compiled two-clock HDL simulation matched all 2,073,600 RGB444 pixels.
- The coarse netlist contains a zero-initialized 1,024 x 2 memory with two
  read ports and one write port. The mapped destination occupies one
  RAMB18E1, with no parity-lane or cascade connections.
- Resources: 5,031 LUTs, 4,397 flip-flops, ten RAMB36 and two RAMB18.
- Placement seed 2 failed hold timing on a packet memory write path.
  Rerouting the same mapped netlist with seed 1 achieved 170.01 MHz pixel
  and 90.88 MHz renderer setup limits, with zero reported hold violations.
- Qualified bitstream: `amber_curve_boot_v3_seed1/amber-components-scene-radii-1080p60-basys3.bit`,
  SHA-256 `c9500c92a1a71da4818357a4c9a6c26e7f2ca9b731744d9e41c99780850583e7`.
- SRAM programming succeeded, and the operator visually confirmed the
  original rounded scene rendered correctly on the physical monitor.
  This is a visual hardware check, not a physical pixel-by-pixel capture.

The next experiment changes only the curve initialization source to flash.

## Flash-populated curve BRAM checkpoint

The `--flash-curves` experiment replaces only the curve initialization
source with a read of the existing RDC1 file at offset `0x1500`.
Endpoints, text descriptors, codepoints, palette and font remain baked in.
Every destination curve word is read back and compared with an independent
configuration-initialized reference before frame admission.

Qualified November 28, 2026:

- Three native flash loader tests and four readback verifier tests passed.
- Compiled HDL simulation using a file ROM matched all 2,073,600 pixels.
- Destination mapping: one zero-initialized 1024 x 2 RAMB18E1, two read
  ports, one write port, no parity-lane or cascade connections.
- Resources: 5,813 LUTs, 5,104 flip-flops, ten RAMB36 and two RAMB18.
- Placement seed 1: 208.99 MHz pixel and 88.42 MHz renderer setup limits;
  zero reported hold violations.
- Bitstream: `amber_flash_curves_v2/amber-components-scene-radii-1080p60-basys3.bit`,
  SHA-256 `c0132c15681a5c5c50cbb4d01fd5d9c93b5d6c0044b85eb3f1c31fcbe988dcfe`.
- Physical SRAM programming succeeded without changing the existing flash
  scene. The fault display remained blank, and the operator confirmed
  correct rendering on the monitor. Frame admission requires both flash
  transfer completion and successful destination BRAM readback.
- Physical verification is visual, not an exhaustive physical pixel capture.

## Boot-populated text descriptor checkpoint

The `--boot-descriptors` experiment preserves the existing nine byte-banked
64 x 8 descriptor memories, but initializes all 64 descriptors at runtime
from a configuration-initialized reference ROM. All 72 bits of every slot
are read back and compared before frame admission. Curves, endpoints,
codepoints, palette and font remain configuration-initialized.

Qualified November 28, 2026:

- Both native descriptor initialization and external-write rejection tests passed.
- Compiled HDL simulation matched all 2,073,600 RGB444 pixels.
- Coarse mapping confirmed nine zero-initialized 64 x 8 memories, each
  with one read and one write port. Mapped destination: 27 RAM64M primitives.
- Resources: 5217 LUTs, 4535 flip-flops, ten RAMB36 and two RAMB18.
- Seed 1: 170.44 MHz pixel and 83.65 MHz renderer setup limits;
  zero reported hold violations.
- Bitstream: `amber_descriptor_boot_v5/amber-components-scene-radii-1080p60-basys3.bit`.
- SHA-256: `c668cc3d80553fc481078cbb0cf6ffaebbbecafa3fbceb12149de0020264a069`.
- Physical volatile SRAM programming succeeded. The operator confirmed
  correct monitor rendering, including text. Physical verification was visual.

## Flash-populated text descriptor checkpoint

The `--flash-descriptors` experiment exercises the complete production
RDC1 two-pass loader through the physical named-file service. Only the
nine writable descriptor banks receive decoded asset writes. Endpoints,
curves, codepoints, palette and font remain configuration-initialized.
The full decoder index is checked before narrowing; competing renderer
writes are rejected. Frame admission requires successful loader completion
and exhaustive readback of all 64 destination slots against a baked reference.

Qualified November 28, 2026:

- Seven native descriptor tests and three production loader integration
  tests passed, including checksum and font-layout rejection, ordered
  population, full-width index rejection and competing-write rejection.
- Compiled two-clock HDL matched all 2,073,600 RGB444 pixels exactly.
- Nine zero-initialized 64 x 8 destination memories, each with one read
  and one write port, mapped to 27 RAM64M primitives.
- Resources: 6,809 LUTs, 6,478 flip-flops, ten RAMB36 and two RAMB18.
- Seed 1: 174.73 MHz pixel and 89.69 MHz renderer setup limits;
  zero reported hold violations. Memory pin audit and IDCODE checks passed.
- Bitstream: `amber_flash_descriptors_v1/amber-components-scene-radii-1080p60-basys3.bit`.
- SHA-256: `4581e72b77f0844c900841b2aab11779532b47d27f1ed3883b60d47cbe8e8700`.
- Physical volatile SRAM programming succeeded without changing flash.
  A.P.P.L.E.P.I.E. board capture showed no illuminated fault code.
  The operator confirmed correct monitor rendering. Physical verification
  was visual rather than an exhaustive physical pixel capture.

This qualifies descriptor initialization through the complete RDC1 parser,
not simultaneous runtime replacement of all scene assets. The next
independent experiment targets Unicode codepoint memory.


## Flash-populated Unicode codepoint checkpoint

Stage 6 routes only the RDC1 codepoint write stream to three initially zero 4096x8 RAM banks. All other scene assets remain baked. Publication requires ordered writes, the expected count, and exhaustive readback of all 4096 addresses including the zero tail. Invalid Unicode, competing publication/write, and subsequent writes are terminal faults. Codepoint failure reports 1004.

Seven isolated native tests and two production-loader integration tests passed. Compiled HDL compared all 2,073,600 RGB444 pixels exactly at 148.5/74.25 MHz. The three writable banks mapped to three RAMB36E1 primitives; the reference ROM used three RAMB18E1 primitives. Total implementation: 6630 LUTs, 6387 FFs, 12 RAMB36 and 4 RAMB18. All block-memory pins and both MMCMs passed audit.

Seed 1 failed pixel setup at 141.82 MHz. Seed 2 rerouted the identical mapped netlist (SHA-256 1dafb1eb717c5939b11159c43aea77b1aac9f2d94fc2d1357889b2461ec873b5), passing at 176.83/79.80 MHz with zero reported hold violations.

Qualified bitstream: `amber_flash_codepoints_v1_seed2/amber-components-scene-radii-1080p60-basys3.bit`, SHA-256 `76b18b1a592994a5ce8d9162a5f8176df95a46ef5894bfad78b58a7ea4b0e7d3`. Volatile Basys 3 programming succeeded; board camera showed no illuminated fault code, and the operator confirmed correct monitor rendering. Physical validation is visual, not pixel-capture comparison.

Reproduce with `build.py simulate --scene-radii --flash-codepoints --output amber_flash_codepoints_v1` and `build.py build --scene-radii --flash-codepoints --output amber_flash_codepoints_v1 --seed 2` using fresh output directories.


## Flash-populated dual-clock palette checkpoint

Stage 7 routes only RDC1 palette records to a zero-initialized 64x12 RGB444 memory using the production dual-clock RAM primitive. The renderer-domain writer accepts exactly 64 ordered writes at 74.25 MHz; the pixel-domain controller verifies every address and color at 148.5 MHz before frame admission. Only synchronized single-bit completion/error signals cross the control boundary. All other scene assets remain baked. Palette verification failure reports 1005.

Nine native controller tests passed. Compiled HDL matched all 2,073,600 RGB444 pixels exactly. The physical memory audit found one zero-initialized 64x12 destination with independent read and write clocks, mapped to four RAM64M primitives. Total implementation: 6624 LUTs, 6372 FFs, 10 RAMB36, 2 RAMB18. Block-memory pin and MMCM audits passed.

Seed 1 failed pixel setup at 146.80 MHz. Seed 2 rerouted the identical mapped netlist (SHA-256 bfac7e6978eef292cbcc3730ee7b1f215fec814e84fd0c2d1bf71658dac033bc), passing at 180.90/93.48 MHz with zero reported hold violations.

Qualified bitstream: `amber_flash_palette_v1_seed2/amber-components-scene-radii-1080p60-basys3.bit`, SHA-256 `cf4e75393fb4fbd12acbdf59662ca1e571f051cc615d4d53f7a1c19ee5acf0fd`. Volatile Basys 3 programming succeeded, the board camera showed no illuminated fault code, and the operator confirmed correct monitor rendering. Physical validation is visual rather than pixel-capture comparison.

Reproduce with `build.py simulate --scene-radii --flash-palette --output amber_flash_palette_v1` and `build.py build --scene-radii --flash-palette --output amber_flash_palette_v1 --seed 2` using fresh output directories.

## Combined filesystem cold-load checkpoint

`--scene-radii --flash-all` routes one production RDC1 loader into all five
independent destination verification controllers. The entrant store uses
the qualified 32+24-bit split RAMB18 topology. Rendering begins only after
all destination checks pass. This experiment does not permit hot reload.

Qualified November 29, 2026:

- Compiled HDL matched all 2,073,600 RGB444 pixels at 1080p60.
- Original mapped netlist SHA-256: `747411e75aabd7ea9a57b5feadf113bb31fb6f5dbec802e1896d08a631e1a614`.
- Ordinary seeds 2 and 4 failed hold timing on direct registered BRAM inputs.
  Two individual identity LUT insertions merely moved violations to other inputs.
- `toolchains/fpgatool/scripts/buffer_bram_inputs.py` reproduces the qualified
  102-LUT transformation exactly. It preserves the input netlist and checks
  exact reverse projection. No pipeline registers or clock cycles are added.
  This is an optional physical implementation transformation, not a timing waiver.
- Buffered netlist SHA-256: `45d0aaf5aa4f01738f04227efc04e0f047d8228ae23d44df9b8068dc8cefde51`.
- Seed 2 retained all 102 LUTs and passed setup at 150.8068/90.4404 MHz,
  with zero hold violations. 7490 LUTs, 6846 FFs, 12 RAMB36, 6 RAMB18.
- Bitstream: `amber_flash_all_split_v1_hold_all/amber-components-scene-radii-1080p60-basys3.bit`.
  SHA-256: `b29edd174cbb23c44a5a6e95ed1b1d4d7c2dff27f4f8a795047f4c9d1db0f5ce`.
- Volatile programming succeeded; the operator confirmed correct monitor
  output. Independent board-camera inspection was unavailable because its
  unattended authorization had expired.

## Production cold-only checkpoint

Build the production datapath with the optional audited BRAM input buffering:

```sh
python3 projects/raster-engine/experiments/amber-components/build.py firmware --cold-only --buffer-bram-inputs --seed 4 --output rounded_production_split_cold_v1
```

The cold-only variant ties the scene reload and clear-error inputs inactive.
The JTAG flash transport is still present; do not issue flash mutations during
this qualification. Unlike the combined verification experiment, production
has no baked scene reference or exhaustive boot readback controllers.

Qualified November 29, 2026:

- Runtime entrant RAM split into 32+24-bit data-only RAMB18 banks; 20 native
  entrant tests passed. Production compiled HDL matched all 2,073,600 pixels.
- Seed 2 failed pixel setup at 146.028 MHz with zero hold violations.
- Seed 4 routed the identical buffered netlist at 184.2978/93.6067 MHz,
  both JTAG clocks met their constraints, and zero hold violations were reported.
- 6778 LUTs, 6670 FFs, 11 RAMB36, 3 RAMB18; all 102 identity LUTs retained.
- Buffered netlist SHA-256: `172bf47607544cf407f5e986fdd9cc7f4167e6f2f5eb67ce5faf1ef48adc686a`.
- Qualified bitstream: `rounded_production_split_cold_v1_seed4/raster-rounded-1080p60-basys3.bit`.
  SHA-256: `1c23c1bf805f0a8a98e184ada063082ff66e8ee6edb9ff43adfb9b4c95f388f8`.
- Volatile programming succeeded. The operator confirmed the monitor scene
  was correct; board-camera inspection showed the fault display blank.
- Hot reload remains unqualified. The next experiment cycles ownership
  without modifying any scene assets.

## Stage 10: immutable scene lease cycling

Compiled HDL qualification:

```sh
python3 projects/raster-engine/experiments/amber-components/build.py simulate-file --cold-only --lease-cycle --output rounded_production_lease_cycle
```

The verifier checks actual VGA pins, production lease observations, all five
asset write strobes and loader/renderer/pixel faults. Four withdrawal positions:
(32,0), (1000,341), (1000,682), and (1919,1079). Four acknowledged releases
and reacquisitions, ten exact admitted frames, nine black unadmitted frames,
39,398,400 verified active pixels; no post-boot asset writes or faults.

Physical qualification:

```sh
python3 projects/raster-engine/experiments/amber-components/build.py firmware --cold-only --lease-cycle --buffer-bram-inputs --seed 4 --output rounded_production_lease_probe_v2
```

The autonomous probe performs sixteen lease cycles without modifying assets.
LD0–LD4 report the completed count, LD10–LD13 report visible/permit/held/want,
LD14 indicates sticky failure and LD15 indicates completion. Diagnostic 1007
indicates a probe invariant failure. On successful completion the scene remains
admitted indefinitely. Six native scanout/lease/probe tests passed.

Qualified November 29, 2026: 6900 LUTs, 6714 FFs, 11 RAMB36, 3 RAMB18;
102 audited identity LUTs, setup 210.3049/79.2519 MHz, zero hold violations.
Bitstream `rounded_production_lease_probe_v2/raster-rounded-1080p60-basys3.bit`,
SHA-256 `0e12c414dfb4028ee6dc1c9977a5f16901346bc882c2d9056ea7cb20fec99f52`.
Board camera confirmed LD15 on, LD14 off, fault display blank. The operator
confirmed the final scene and directly observed the black/scene cycling after
reprogramming. No scene mutations were attempted; hot reload is not yet qualified.

## Stage 11: live replacement with equivalent scene content

```sh
python3 projects/raster-engine/experiments/amber-components/build.py simulate-file --reload-cycle --output rounded_production_reload_cycle_v1
python3 projects/raster-engine/experiments/amber-components/build.py firmware --buffer-bram-inputs --seed 4 --output rounded_production_live_v1
```

The two valid 7868-byte RDC1 fixtures differ only in invisible palette entry
63 and the associated checksum. The independent reference proves that all
visible pixels are identical. The unchanged-digest control performs no writes
or ownership cycles. Four actual replacements each perform 2031 ordered,
address/data-verified asset writes while ownership is released. Including
boot, compiled HDL checked 10155 writes, 18 exact admitted frames, five black
frames, and 47692800 active pixels, with no faults.

Full live production implementation: 6741 LUTs, 6670 FFs, 11 RAMB36 and
3 RAMB18; 102 audited identity LUTs; setup 180.1153/89.5015 MHz, both JTAG
constraints passed, zero hold violations. Qualified bitstream:
`rounded_production_live_v1/raster-rounded-1080p60-basys3.bit`, SHA-256
`2a38d05dedbf7a7c66688025d5ae3e73a4f645cd88c521af605602cfc6e45d71`.

On November 29, 2026, four real JTAG named-file replacements A→B→A→B→A
were acknowledged without FPGA reset. The original scene was restored,
the sticky fault display remained blank, and the operator confirmed correct
visible rendering. Physical pixel correctness was assessed visually, not by
exhaustive capture. The original 32AA fault has not recurred; its precise
root cause remains unproven. Distinct geometry and text replacement is the
next qualification stage.

## Stage 12: distinct scene replacement and autonomous switching

```sh
python3 projects/raster-engine/experiments/amber-components/build.py simulate-file --distinct-cycle --output rounded_production_distinct_cycle_v1
python3 projects/raster-engine/experiments/amber-components/build.py firmware --switch-probe --buffer-bram-inputs --seed 4 --output rounded_production_switch_probe_v1
```

The alternate scene contains 14 entering endpoints, three text descriptors
and 53 codepoints (6612 bytes). SHA-256:
`67cd111160d4f00e08978c58f248bd8ba837fe573aa65588b9116c406effe4bc`.
Install it as `rounded-alternate.bin`, type scene, using the normal live
production firmware before loading the diagnostic firmware. The original
`rounded-scene.bin` remains intact.

Compiled HDL qualified four actual replacements and one unchanged-digest
control: 9527 exact ordered asset writes including boot, 18 exact admitted
frames, five black frames and 47692800 checked active pixels. Nine native
scanout/controller/debounce tests passed.

The diagnostic firmware uses one physical filesystem reader, one production
loader and one set of scene memories. It performs four automatic transitions
with one-second dwells, then accepts debounced BTNC presses using make_button.
Host uploads are disabled in this diagnostic mode. LD0–7 count completed
transitions; LD13 selects scene B; LD14 indicates failure; LD15 indicates
successful completion of automatic cycling. Fault 1008 reports a controller
qualification failure.

Physical implementation: 6923 LUTs, 6688 FFs, 11 RAMB36, 3 RAMB18,
102 audited BRAM input buffers, setup 167.1682/76.4584 MHz, JTAG setup passed,
zero hold violations. Bitstream:
`rounded_production_switch_probe_v1/raster-rounded-1080p60-basys3.bit`.
SHA-256 `7d87605b1e6b77764b35c94f4c699ae2bb14ce1706fcfb8556f6da201a4833ee`.
Physical automatic completion was confirmed by board LEDs and blank fault
display. The operator confirmed successful manual scene switching on
November 29, 2026. Physical visual correctness was assessed by the operator,
not exhaustive pixel capture. Preserve this diagnostic firmware separately
from the normal live-upload production firmware.
