# Amber Components Basys 3 checkpoint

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
`tools/fpgatool/build/basys3/amber_components_fixed_radius_checkpoint/`.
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
