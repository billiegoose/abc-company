# MacBook ANANA CLI (#126)

The maintained host client uses the optional resident **ANJ1 USER2** transport
and the frozen ABI v2 RO-MFS1-1 profile. It is not the legacy USER1 raw SPI
bridge or the Raster Engine RFL2 mailbox. The minimum core intentionally has
no resident transport; load/provision a compatible machine separately with
explicit operator authorization. The CLI never loads a bitstream, resets the
application, writes flash, opens USER1, parses a raw index, or grants authority.

## Usage

Prepare the pinned native dependencies with `./setup fpga`. Obtain operator
permission and use the existing [lab checkout contract](../../platform/fpgatool/docs/applepie-lease.md).
For an authorized foreground Bash/Zsh terminal, `./fpga lease authorize-shell`
(if necessary), `./fpga lease checkout --shell`, then:

```sh
./fpga anana status
./fpga anana capabilities --json
./fpga anana capabilities --json --all
./fpga anana files list --json
./fpga anana files list --name README --json
./fpga anana files history README --json
./fpga anana files read HASH --name README --output README.bin
./fpga lease check-in
```

Replace HASH with all 32 hexadecimal digits of a nonzero BLAKE2s-128 ID.
The hash is an immutable object identifier, not a bearer token. Names have
at most 32 UTF-8 bytes, no NUL, and no normalization; slash is just a byte.
The explicitly supplied empty name is the unnamed namespace (LIST omits it).

ABI v2 has **no volume-wide enumeration**. With no `--name`, LIST first
inspects the authenticated ingress's own logical grants, selects distinct
nonempty named selectors with LIST and RECORD rights, then queries each exact
name in UTF-8 byte order. It does not discover names by scanning flash. The
hardware independently checks current conditions, sessions and rights for
all requests; if any query fails, the command fails without partial JSON.
A successful empty list means no current records were returned within those
scopes, not that the entire volume is empty. `--name` asks for just one scope.
HISTORY returns records in device slot order, in pages of up to 100, bounded
by 1020 records. A row contains `name`, `hash`, `size`, `address`, numeric
`type`, and `status` (`active`, `superseded`, `deleted`); addresses are
metadata expressly disclosed by RECORD, not inputs to the host transport.

`files read HASH` uses a **snapshot** selector: when `--name` is omitted the
client selects a unique exact originating Name from its own inspected
snapshot RESOLVE and READ grant scopes for that digest. If there are none or
multiple, use `--name` to select explicitly. No cross-name fallback or global
hash lookup is possible. OPEN_HASH returns only a digest and length; every
READ, including a zero-length READ for an empty file, must be separately
allowed by the device. Neither LIST/HISTORY nor inspection confers read access.
An old digest requires a retained, independently granted snapshot at that
originating name. `capabilities --json` reports INSPECT_SELF, not a token dump;
`--all` requests INSPECT_ALL and needs its explicit broker inspection grant.

## Publication and failure semantics

JSON is compact, ASCII-escaped, sorted-key and newline-terminated. The client
pages only a successful matching terminal result and validates row lengths,
record CRC, name, status, extent, response domain, transaction and page offset.
The complete read is bounded by the largest MFS1 extent (1,769,472 bytes).
It independently hashes every byte with `hashlib.blake2s(digest_size=16)` and
checks the requested digest. Only after validation, result release and clean
USB/broker unwind does it write binary stdout (no newline) or an atomic,
same-directory, fsynced temporary output file followed by `os.replace`.
Transfer, digest and cleanup failures leave an existing output unchanged and
never publish a new file or any stdout prefix. If local stdout itself fails
(e.g. a closed pipe), the command fails; a consumer may already have received
some **validated** bytes. For transactional file publication use `--output`.
A direct interactive shell's checkout still requires its existing foreground
TTY identity; `--output` avoids redirecting the shell's stdout. Authorized
noninteractive clients with their own explicit checkout may pipe binary stdout.
No client identity or terminal requirements were relaxed for the CLI.

Errors exit nonzero and diagnostics go to stderr. `status` intentionally reports
its observed JSON even for an unmounted filesystem or first fault, and returns
nonzero in that case. It does not submit a request or discard retained work.
There is no fallback on protocol error or incompatible bitstream. Ctrl-C exits
130 after attempting cleanup. Use `./fpga anana --timeout SECONDS ...` (1–3585,
default 1800) for the total admitted operation, plus a 15-second broker cleanup
reserve. ANJ1 handshake is limited to five seconds. These are host deadlines,
not a promise all admitted device resolves can finish within 1800 seconds under
contention; a timeout is a failure. `--ftdi-serial SERIAL` selects the adapter.
The profile uses endpoint incarnations 1 for [2] and [5], established by the
machine composition; a rebound endpoint is not silently discovered or retried.

## Transport boundary

Exactly one `applepie.operation` encloses the whole CLI query and its USER2
connection. It uses the checked-out lease, compatibility reservation, USB
reservation and cleanup interlock. Initial polls discard old captured replies;
two fresh-cookie STATUS exchanges establish the domain and high-water sequence.
Before any submission, disconnect/drain retained work of that same ingress.
Every subsequent command verifies kind, cookie, sequence, domain and offset.
Ignored cells retry with fresh cookies but the same generation; lost SUBMIT
acks reconcile against STATUS, not a new sequence. Lost RELEASE acks require
an observed idle status at that same high-water. All terminal error prefixes
are discarded. Timeout, malformed reply and interruption attempt bounded
DISCONNECT/idle confirmation before USB closure. If the device cannot prove
cleanup or USB closure fails, the broker operation is left unresolved rather
than asserting safe handoff. TAP reset only is used to select USER2; the FPGA
application is not reset. A stopped system clock may prevent disconnect
confirmation and therefore requires the existing operator recovery policy.

## Reproducible host tests

From the repository root (no FPGA or broker required):

```sh
PYTHONPATH=platform/fpgatool:platform/fpgatool/tests:platform:hardware/python \
  platform/fpgatool/.venv/bin/python -B -m unittest -v test_anana_cli test_cli
./test lab-broker
```

`test_anana_cli` is also discovered by the normal fpgatool suite. Each CLI
subprocess runs the actual parser, operation/USB reservation, host wire client,
result decoder and publication path; the USB interface and broker RPC are
replaced only in the test fixture. The independent ABI v2 oracle authorizes
queries and produces the simulated device results. Tests exercise exclusive
admission, deterministic metadata/inspection, 102-row history pagination,
current/superseded/multi-chunk/empty binary content, retained generation and
lost acknowledgements, missing/denied/ambiguous content, malformed envelope,
page length/offset, timeout, digest mismatch, incompatible firmware, and
unconfirmed USB cleanup. No real USB, flash, camera or board operation occurs.

### Qualification status (2026-12-19)

- Focused host suite (`test_anana_cli test_cli test_applepie test_agent_client
  test_live_flash_host test_live_jtag_xvc`): 89 tests passed (51.328 s),
  including bounded timeout/disconnect, interrupted cleanup and exact PyFtdi
  bit ordering. `./test lab-broker`: 77 tests passed (52.5 s). An initial
  broker regression exposed eagerly importing ANANA source in unrelated CLI
  help/parser construction; separating `anana_args` from runtime imports
  fixed it and the complete broker suite passed unchanged.
- Registry: 13 tests passed. ABI v2: 21 tests passed. All 41 prior ANANA
  core/authority/filesystem tests passed under the pinned runner (5366.1 s).
  Six of seven resident JTAG tests passed, including exact standalone HDL
  and minimal specialization. `test_actual_fabric` reached the independent
  scoreboard and failed the final exact evidence comparison against
  `jtag-fabric-validation.json` (resident gate 1772.3 s).
- A separate pinned diagnostic re-elaborated the unmodified integrated
  fixture and compared every static evidence field without editing the
  expected manifest (347.287 s). The only differing static field was
  `rtl_manifest_sha256`: expected
  `cbcc23d00a921dde64140c764b489598b503ab3890e963683ee4496ac3b8d585`,
  freshly emitted
  `e328f9477081ce0511b35aae7686fc5eb9ad180e51ced0eea6f205c04722279e`.
  The 472-file count, adapter RTL, generated bench, BSCAN model, CDC audit,
  reply count, compiler hashes and GHDL version matched. The diagnostic
  stopped at the static mismatch rather than rerun the lengthy scan.
  Consequently no fresh exact scan-trace digest comparison is claimed.
- The predecessor tree and all 63 recorded JTAG source identities match.
  All seven earlier source manifests also match. No hardware source,
  compiler lock, stimulus or predecessor qualification record changed in
  this task. The original per-file integrated RTL manifest is not committed,
  so the differing generated file(s) cannot be identified from the saved
  aggregate hash alone. Reconcile this reproducibility discrepancy against
  #125 before marking the all-prior-gates criterion passed; do not silently
  replace the expected hash. The host implementation is ready for review,
  but the acceptance gate remains blocked. No physical qualification or
  hardware operation was performed.

### Qualification closure (2026-12-20)

The earlier blocker above is resolved by merged predecessor #133
(`64f17751`, implementation `5d3d6f7c`; see [JTAG.md](JTAG.md) for the
controlled diagnosis). The mismatch was the iteration order of a set of
shared global wire readers in PipelineC's VHDL emitter. The patched native
runtime sorts those readers; the original canonical RTL aggregate is
unchanged. No expected comparison was relaxed or bypassed.

After merging local main into the #126 branch, the complete qualification
was repeated on the clean combined commit
`463a8f97fd6058305255733017f540c68f627d36`.

| Gate | Result | Time |
| --- | --- | --- |
| Focused host suite including `test_dev_environment` | 91 passed | 51.318 s |
| `./test lab-broker` | 77 passed | 51.2 s |
| Pinned setup | PASS | 0.3 s |
| Pinned ANANA I registry | 13 passed | 1.2 s |
| Pinned ANANA I ABI v2 | 21 passed | 0.4 s |
| Pinned ANANA I core / prior gates | 41 passed | 5417.3 s |
| Pinned resident JTAG (including reproducibility) | 8 passed | 2180.9 s |

The focused host command is the same suite listed above plus
`test_dev_environment`; `./test anana-i` completed with exit 0, with all
83 tests passing. All 65 JTAG source identities match. Independent actual
fabric GHDL verification returned 38 replies; the integrated raw manifest
contains 472 files, and the exact aggregate is
`cbcc23d00a921dde64140c764b489598b503ab3890e963683ee4496ac3b8d585`.
The exact scan-trace digest is
`6f4538302c79e6d17652deb2a5115e3c83a6ba3f1a459beb25cb18071793320e`.
The alternate-seed integrated reproducibility test, standalone scan/CDC and
synthesis, and 186-file minimal elaboration with zero BSCANE2 instances all
passed. The complete pinned suite log SHA-256 is
`810284e5d85f8910e27f8d7cb3fb94ef8bbba1a069fe63c61d28257081a907d3`.

The regression used the maintained guarded runner with the existing storage
reserve; available host space went from 51,855,240 KiB before the run to
51,933,220 KiB afterward. No physical hardware operation was performed. All
#126 acceptance gates are now satisfied in software; final physical board
qualification remains a separate, explicitly authorized downstream task.
