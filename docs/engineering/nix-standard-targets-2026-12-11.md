# Standard OpenXC7 target migration (#81)

2026-12-11. Software qualification passed for all six newly migrated targets and both Blink backends. The OpenXC7 records were produced at `f7aad1d`; Vivado at `a36c2b2`, after a storage-monitor-only fix. No physical result is inferred from software evidence.

## Exact-artifact evidence

| Target | Required / achieved MHz | Hold violations | Native tests | Physical |
|---|---|---:|---:|---|
| `fpgatool/uart-echo` | board: 100 / 211.193 | 0 | 1 | passed |
| `fpgatool/mouse-demo` | board: 100 / 163.212 | 0 | 6 | pending |
| `examples/vga-720p-bars` | pixel: 74.2501 / 226.603 | 0 | 17 | pending |
| `examples/vga-480p-bars` | board: 100 / 220.459 | 0 | 17 | pending |
| `examples/blink` | board: 100 / 261.849 | 0 | 2 | pending |
| `examples/vga-600p-bars` | pixel: 40 / 208.899 | 0 | 17 | pending |
| `examples/vga-1080p-bars` | pixel: 148.5 / 193.911 | 0 | 17 | pending |
| `examples/blink-vivado` | board: 100; setup slack +5.147 ns | 0 | 2 | pending |

### Artifact and qualification SHA-256

- `fpgatool/uart-echo`: bitstream `5b8092acd2fedc90ef02e61638ecc4878fad6593b01371f6825b8a8b08d3c4a7`; qualification `41cd48efe96025d039051c7e3df00db18fec2acc0ce88c13ac9ceb2973548bc7`.
- `fpgatool/mouse-demo`: bitstream `9d7edfade3a7e005e23fb700fa32476e997e6f514684a64d1a1248318c67447c`; qualification `e8e17e67a71bcbe4fc09c23445ad2cf98e90be4026a2455e4291dd8eeb076fa0`.
- `examples/vga-720p-bars`: bitstream `ddfceb434994599ab6fd98345c0e05f136acb08e5f4acc18b7f1e5a99496b156`; qualification `59cd824c80bd625f92b7bacb52172bea7d79beae51ef4d15c05d490d33c8abfd`.
- `examples/vga-480p-bars`: bitstream `acd7472d47549dd45961f0aced70bc980a8fd1162df9bc5db90d583f5aa8a814`; qualification `ecc0475afbddbc26de66948b7f36dc65397a0fd874c1c02bd747c552398e082f`.
- `examples/blink`: bitstream `f3b0bd1133595ee1883c925487a25003e424cac3505ab6c59d99c1b9911f6de5`; qualification `e41e9e8b1256bd5bc67f8a64fe72879502b44a5d7dcfda06a727260f66185eb6`.
- `examples/vga-600p-bars`: bitstream `f8e23fecdce5f61deea299105322f3dbef4b5df4380be00975313b4898da4f88`; qualification `d409b2e6756432f2b24141335096a2e630134026471563f9a8d7a23c0dc8dcbc`.
- `examples/vga-1080p-bars`: bitstream `3efb62bf80f190f778a31383b69fee5c5d177ce1060632246e1286129965cac5`; qualification `4d4378cd739a82fc1845e0aed202b55d9dcfbc7675e793382715b08b8ebd6b39`.
- `examples/blink-vivado`: bitstream `2b36615047a1d57e1dfd43707da976fe5e8b712c8e3ce44687654f15764fb931`; qualification `6122111012af712aecb84e70aeeef43f0ab39b9ccac67410037b149bb3ae4e7a`.

### Retained archives

Under `$HOME/.local/share/abc-company/fpga/evidence/`:
- `task81-standard-openxc7-f7aad1d`: 737 verified files, 338,486,824 bytes; inventory SHA-256 `bb0e4f228b508dbab1f2f1d14b96921be17de8a56c04ccb08feabfdb7a19a86c`.
- `task81-vivado-blink-a36c2b2`: 114 verified files, 19,264,609 bytes; inventory SHA-256 `e8fb6794a1c06805e051884a6f1902f66b0d13989d8f9e6aff47a8a366e03cbc`.

These are exact exported artifacts and receipts, not a claim that every corresponding Nix store object is permanently rooted. The UART archive contains the physical detection/load logs and exact byte assertion. The authorized load was volatile SRAM only: transmitted and received `414e414e4121` at 115200 baud, 8-N-1; board checkout was released.

## Implementation and regression evidence

- Registry: 21 canonical targets (20 board, one simulation). Monolithic kitchen sink is absent; all composed compatibility aliases remain.
- Ordinary board recipes use a shared stage graph, exact static import closures, independent elaborate/map/route/accept/pack derivations and fail-closed routed pad auditing. The six new named/source dispatches cannot fall back to legacy hardware build orchestration.
- All 12 standard OpenXC7 graphs and the existing LED chaser, composed kitchen sink and raster graphs evaluated successfully. Existing flash, machine and raster interfaces were not redesigned.
- 51 recipe/qualification/source-closure tests, 14 Nix target tests, 10 evaluated registry tests, and eight build-guard tests passed.
- Earlier failed attempts due to an orphaned task-local test container were retained; the normal exclusive build guard was not bypassed. Host and external Podman storage were monitored. Reclamation of the relocated backing volume was refused by the existing maintenance guard.

## Vivado private receipt

The historical default receipt failed its script identity comparison. The same SquashFS installation, runtime image, Artix-7 data, Vivado release/build/probe and execution profile were freshly verified against the previous fixed-profile receipt. An explicit alternate receipt was enrolled without overwriting the original. To repeat the named qualification on this host:

```sh
FPGATOOL_VIVADO_RECEIPT="$HOME/.local/share/abc-company/vivado/2024.2/private-input-task81-fixed-f7aad1d.json" \
  ./fpga qualify --target examples/blink-vivado --engine nix
```

Alternate receipt identity: `4620b9c5fc84093d649c708ed24b3126d65f0fa816d1ad474e8cf9b531d96c75`. A build-guard fix preserves the original filesystem device check after temporary scratch directories are cleaned up. Vendor implementation acceptance retains its existing reviewed DRC warning and zero hold violations.

Manual VGA, mouse and Blink observations are deferred to the supervised physical qualification task. The legacy regression-suite and simulation migration is out of scope.
