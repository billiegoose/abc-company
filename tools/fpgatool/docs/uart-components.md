# UART transport and optional echo policy (Yardmaster #70)

The new Nix component graph separates the board-independent serial transport
from the demonstration behavior. Existing UART echo, kitchen-sink and other
legacy targets, source manifests and physical qualification records are unchanged.

## Composition and contracts

- `anana/uart/uart-115200@1`: `component--uart`, using the existing `make_uart_rx`
  receiver and an extracted transmit state machine. One 100 MHz rising-edge
  clock, no reset input, explicit power-up state, idle-high asynchronous RX and
  registered TX. The two-flop RX capture is checked structurally at both coarse
  and mapped boundaries. The rounded divisor is 868 clocks/bit (115200 nominal
  baud), eight LSB-first data bits, no parity, one stop bit.
- The synchronous `received` and `request` ports use the existing
  `registered-vector-v1` transfer contract with a 16-bit value: sequence in bits
  15:8 and data in bits 7:0. RX increments the sequence for each valid received
  byte, including equal consecutive bytes. TX starts a request whose sequence
  differs from its current 8-bit `accepted` acknowledgment. A requester must
  hold its word unchanged until acknowledged. Sequences wrap modulo 256; zero
  is the initialized empty sequence. RX is a latest-byte mailbox, not an
  unbounded queue; consumers must observe each update before it is overwritten.
- `anana/uart/echo-policy@1`: `component--uart-echo-policy`, a separate registered
  requester that copies newly received words once the previous request has been
  accepted. Without it, receiving bytes does not trigger transmission. It has
  no serial timing state or physical pin dependencies. The finite mailbox and
  the legacy transmitter's one idle clock between frames are not a guarantee of
  lossless operation for arbitrarily long continuous streams.
- `fpgaMachines.uartEcho` connects the two components; its integration module
  owns Basys 3 W5 (clock), B18 (RsRx), and A18 (RsTx), all LVCMOS33. The shared #69 Basys 3 platform owns the oscillator and package pin
  definitions; this machine binds only its three required pins.
  `fpgaMachineArtifacts.uartEcho` exposes the deterministic logical wiring and
  constraints, and `machine--uart-echo--linked--mapped` links the independently
  synthesized artifacts without resynthesizing their RTL together.

The UART-specific XC7 component profile admits synchronous FDRE/FDSE state
with enables or synchronous controls, but retains exhaustive named state,
initialization, unconditional input capture, direct registered launch, and
synchronizer checks. It disables SRL extraction. The previous strict profile
remains unchanged. Undefined compiler debug aliases may be omitted by this
linker profile only after the functional primitive graph and declared state
have passed validation. Undefined functional signals are not admitted.

## Verification

Run the pinned Linux flake check `checks.x86_64-linux.uart-components` through
the existing capacity-admitted Nix realization adapter. It runs the native
component tests and the linked mapped XC7 HDL regression, including the legacy
production fixture bytes `41 41 00 ff a5` and the physical fixture payload
`ANANA!`, invalid start/stop frames, exact bit durations, standalone transmission,
mailbox acknowledgment, and negative synchronization/pin-binding probes.
The legacy native qualification remains independently runnable.

December 8, 2026 results:

- Native UART suites: six tests passed (four existing, two new).
- Both independent Nix component elaborations and mappings passed.
- UART mapping: 101 FFs (99 FDRE, 2 FDSE), 86 LUTs, 12 CARRY4; echo mapping:
  40 FDRE and 10 LUTs.
- Linked mapped netlist SHA-256:
  `4bd4d4e5b4d5413c9b1e16a093e9dd66f1b4784424a69dbe29499609af3b4636`.
- Combined pinned native/mapped HDL check passed, output
  `/nix/store/anpqrlql7f42ic8yk27q2028mcqpjjpn-fpga-uart-components-check`.
- Existing component-synthesis check passed; architecture, hardware-contracts,
  machine-generation and machine-linking checks evaluated successfully.
- A temporary echo-source-only change altered the echo derivation while the
  UART derivation remained exactly unchanged; the original source was restored.
  The shared verifier change itself necessarily invalidates older component
  synthesis derivations once, independently of echo policy changes.

The new subsystem has not been placed/routed, packed, programmed or physically
qualified. The asynchronous synchronizer's physical placement and timing are
not established by the structural or HDL checks. No legacy physical evidence
is promoted to the new component implementation.

### Round 1 qualification review

The shared serial oracle now consumes every observation sample: initial TX
must be idle-high, each expected frame must be complete and bit-exact, frame
spacing is unchanged, and all remaining observations must be idle-high with
at least one full bit period of trailing idle. The dependency-free oracle
suite rejects startup-low traces, incomplete frames, extra trailing pulses,
and incorrect gaps. It also checks the fixture constants against the original
legacy and physical qualification source definitions without altering those
sources. The maintained Nix check runs these eight oracle tests before the
native and mapped HDL simulations. All fourteen host-side UART/oracle tests
and the revised Nix qualification check passed. The component and linked
netlist derivation identities remained unchanged.

### Integration with #69

The UART machine now imports the shared Basys 3 platform module. Both UART
and user-I/O machine, artifact, and check exports are retained. The resolved
clock and three UART pins, component derivations, linked mapped derivation,
and UART qualification derivation are identical to the previous revision.
After merging, fourteen native UART/oracle tests passed; the user-I/O native
and RTL oracle passed 1,536 vectors and debounce boundaries; all 68 platform
pads and 50 projected user-I/O pads matched the board XDC. The 25 generation
assertions and historical HDL oracle also passed. The retained exact UART
qualification output was verified again. A fresh pinned Nix realization was
not attempted while another task held the shared build-capacity lease.
