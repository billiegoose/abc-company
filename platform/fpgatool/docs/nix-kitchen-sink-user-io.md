# Basys 3 platform and kitchen-sink user I/O

Task #69 extracts an independently synthesizable user-I/O subsystem. The original `examples/kitchen_sink_demo.py`, named target, and physical qualification remain unchanged. No board interaction is required or performed.

## Public interfaces

- `fpgaBoards.basys3` (selected by `board = "basys3"` in machine modules): physical XC7A35T-1 CPG236 platform, pin directions, LVCMOS33 assignments and 100 MHz W5 oscillator. The declared 68 kitchen-sink pads exclude the configuration flash. PS/2 pads are inventoried, but open-drain operation and pull-ups still need a dedicated integration implementation; they are not usable as ordinary unidirectional bindings.
- `fpgaPlatforms.basys3.clockGeneration`: platform-owned reference clock-generation specification (100 MHz to 135 MHz to 148.5 MHz, two-edge lock release). The generated-clock adapter is not implemented here. Evaluation rejects a generated domain masquerading as another physical oscillator.
- `fpgaMachines.userIo`: four typed component definitions, eight instances (including five independent button inputs), and named connections. `fpgaMachineArtifacts.userIo` exposes the generated HDL, XDC and integration manifest; the wrapper owns the selected physical pins. All 50 projected pads and 68 inventoried pads are compared with the original board XDC.
- `packages.x86_64-linux.component--user-io`: out-of-context XC7 synthesis of the entire generated subsystem, with no I/O pads or clock buffers. Exposes mapped JSON and Verilog, integration evidence, XDC, synthesis log and receipt. It is not a routed design or a qualified bitstream.
- `checks.x86_64-linux.user-io`: pure contract rejection checks, native Pypeline reference vectors, HDL cycle comparisons, pin oracle and mapped CDC/primitive audit. Use the existing capacity-admitted Nix executor when realizing the check on the shared host.

## Behavioral boundaries

| Interface | Contract |
| --- | --- |
| Switch input | Raw 16-bit mask, combinational, no added sampling cycle; not intended as a synchronous control input. |
| Button input | Each asynchronous button has independent two-flop synchronization, zero initialization and 2,000,000 consecutive differing samples to accept a new level. An input stable before the first sampling edge changes the level on edge 2,000,002; bouncing restarts the count. |
| Chaser | 100 MHz rising edge, zero-initialized counter and modulo-32 position, initial forward direction. Combinational next-position display matches native reference; the low four position bits select the LED. Demo policy owns the three movement intervals (5/10/20 million cycles), right/down priority, pause and switch-controlled inversion. |
| Seven-segment | Independently advancing 25,000-cycle scan, four digits, zero-initialized count/digit, active-low anodes and segments. Demo-specific segment pattern ordering is computed by the chaser policy, not by the reusable scanner. |

The original Pypeline debounce source declares two synchronizer registers, but its same-call assignment semantics make the native debounce consume raw input directly. The previously emitted zero-latency button VHDL also assigns both synchronizer values from raw and compares raw against stable. The extracted implementation intentionally realizes the intended physical CDC instead of preserving that bypass. This adds two sampling clocks to raw button acceptance (20 ns at 100 MHz); it does not change the production debounce count or the registered-level handoff into the chaser. This is an explicit compatibility exception, not a claim of cycle identity at the asynchronous pin boundary. The reference demo remains the default until a later qualification and decision on this correction. Press/release/repeat events are not exposed by this level-only subsystem; the original kitchen sink only consumes level.

The reusable motion and scanner mechanisms are separated from the kitchen-sink-specific controls and pattern. The actual subsystem includes combinational switch/display paths, conditional-latency CDC and registered state; therefore it uses explicit integration contracts rather than claiming that every boundary satisfies the existing strictly registered component-linking ABI. Independently synthesizable means the whole user-I/O subsystem here. A future integration adapter must admit these external and conditional protocols, and bind shared clock infrastructure, before a linked full kitchen-sink build. No existing linker admission rule is weakened.

## Evidence

The reference fixture derives 1,536 vectors directly from the unchanged Pypeline chaser and checks the generated HDL at production counter boundaries, all 32 control combinations, all 32 segment positions and four digits, switch inversion, wraps, direction, scan, speed and pause. Fast-forwarding only the counters avoids millions of redundant idle simulation clocks. A separate HDL test verifies the real two-stage input synchronization and debounce press/release boundaries. The synthesis audit verifies both synchronizer registers and their exclusive raw/intermediate input connections, initialization, common clock and primitive inventory. This is not an STA/route/hold or physical qualification result.

The first admitted synthesis run was rejected due to Yosys nonhardware `$scopeinfo` metadata; the package now explicitly removes these cells while retaining the hardware primitive allowlist. Earlier admission attempts stopped at the capacity guard; no guard was bypassed.

The versioned `anana/user-io` identities enforce their exact port, clock, state, integration and latency contracts during machine evaluation. Unknown or substituted protocols (including matched substitutions on both sides of a link), missing latency and incompatible cycle counts are rejected. Unrelated integration libraries remain extensible. The contract suite evaluates complete authored configurations with 11 positive controls and 19 negative cases, avoiding duplicate-definition failures from nested overrides of unique Nix records.
