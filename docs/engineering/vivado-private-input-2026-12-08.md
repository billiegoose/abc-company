# Vivado 2024.2 as an immutable private input (#62)

## Decision

Reuse the provisioned Artix-7 SquashFS and Ubuntu runtime inside the existing
x86_64 Linux Podman machine. The installation is private and external to the
Nix store. Nix may describe the build graph and identify its private input by
an explicit digest, but Vivado execution remains a lease-admitted, verified
host-side boundary. No vendor installation, license material or native
Vivado artifact is added to a public cache or copied into a Nix closure.
Task #63 owns integration of this boundary into the common stage/artifact
contract; this task does not silently change the existing named Vivado builds.

## Identity and admission

`tools/fpgatool/vivado_identity.py` enrolls a local JSON receipt and verifies
it against live observations. The default receipt is
`~/.local/share/abc-company/vivado/2024.2/private-input-v1.json` on the host;
permissions are 0600. The JSON has an `identity` object and a SHA-256 of its
canonical sorted compact JSON. It binds:

- SHA-256 and exact byte count of the guest's original SquashFS, streamed in
  place. The loop backing path and inode must match the mounted image; its
  permissions must be 0400. The original image is not unpacked or duplicated.
- The locally inspected Linux/amd64 runtime image ID, not a mutable tag used
  as execution identity. Containers run the inspected ID with pull disabled.
- A normalized GNU tar stream digest of the installed Artix-7 device tree,
  including paths, types, modes and contents. The entire image hash covers
  additional shared data outside that subtree.
- The running Vivado release and software build, exact Basys 3 part, and a
  successful offline synthesis of a two-input XOR to a LUT2.
- Byte identities of the identity and backend adapters, bounded scratch
  implementation, runtime recipe, launcher, probe, implementation/packing
  Tcl and Blink XDC; effective canonical execution settings.

The probe runs inside the same pinned runtime, with the installation mounted
read-only, and checks actual device availability rather than trusting the
version banner alone. The installation hash is repeated after observation.
`verified_session` rejects missing, non-private, malformed or mismatched
receipts before yielding a verified session, and checks the installation
again after successful execution. `build_identity` binds the receipt digest,
actual execution settings and caller-supplied stage script identities; callers
must supply the complete stage inputs and also bind RTL, constraints and
other upstream artifacts. It is not a complete build key on its own.
Before storage inspection, enrollment or a verified session, the shared
Nix connection guard rejects explicit Podman connection overrides and
requires the API default to match the running local rootless machine
used for guest SSH. The guard implementation is itself receipt-covered.
The trust boundary is the cooperating local operator, host, guest kernel,
Podman and immutable provisioned inputs; this is not attestation against a
malicious administrator who can modify files or mount namespaces concurrently.

## Supported execution boundary

Use the canonical bounded profile for verification: offline rootless Podman,
read-only root filesystem and installation, no added capabilities, no new
privileges, keep-id UID/GID 1000, four CPUs, 4 GiB memory, 600-second batch
limit, 32 MiB per-file limit, fixed locale and local runtime library preload.
A fresh bounded 768 MiB, 4096-inode, non-swappable tmpfs provides work, home
and temporary/shared-memory directories for each probe. The existing bounded
workspace adapter caps transcripts, checks guest and host capacity, collects
only within the reserved size, and removes containers and scratch mounts on
exit. Neither the mounted image nor the other existing read-only mounts are
modified. This canonical profile is deliberately separate from other legacy
or experimental Vivado modes, whose limits are not qualified by this receipt.

Vivado ML Standard for this Artix-7 part runs locally offline without a
network license server in the qualified probe. Do not add credentials or
license files to receipts, derivations, logs or caches. Do not automate
acceptance of vendor license terms, publish proprietary files, or enable
remote builders, substitutes or public binary caches for this private
boundary. Retain any future reusable Vivado outputs only in an explicitly
private, locally admitted cache with validated complete provenance; #62
implements no output cache or automatic publication. A missing installation,
image, receipt, part, matching identity, valid license, capacity reservation,
probe result or cleanup failure is a hard failure, not a reason to fetch,
reinstall, change tool version, or fall back to another backend.

From the repository root, under a matching admitted shared capacity lease:

```sh
python3 tools/fpgatool/vivado_identity.py enroll
python3 tools/fpgatool/vivado_identity.py verify
```

Enrollment creates a new receipt without overwriting any existing one. For a
reviewed change, explicitly choose a new private `--receipt` path; preserve
the old receipt and update dependent identities deliberately. The existing
shared lock, worktree ownership check and scratch lock apply to both commands.
Missing scratch and receipt parent directories are admitted against their
nearest existing ancestors and created privately under the scratch lock.
Do not run either while another worktree owns capacity. The default receipt
and proprietary image remain outside Git.

## Nix investigation

The host is Intel Darwin; the guest is x86_64 Linux and has no native Nix
executable. The existing Linux Nix store is a Podman volume, not the native
filesystem containing the SquashFS. The supported Nix executor exposes that
store to an offline container and does not expose the vendor loop mount or a
Podman control socket to a derivation. A normal sandboxed builder cannot
resolve an external private image merely from a digest; importing the image
would create another store object and potential distribution path. A bespoke
local executor could mount the verified image explicitly, but would be an
impure, host-configured execution boundary, not a hermetic portable derivation.
`preferLocalBuild` and `allowSubstitutes = false` are scheduling/cache hints,
not a mechanism to verify external bytes or prohibit all later publication.
Do not disable isolation globally or pass a private pathname through a
sandbox and claim that this makes the installation a Nix input.

An offline evaluation-only experiment used `builtins.derivation` with a
`privateInputSha256` string, `system = "x86_64-linux"`, dummy
`builder = "/bin/false"`, `preferLocalBuild = true` and
`allowSubstitutes = false`. Changing the receipt digest to 64 zeroes changed
the derivation identity. No derivation was realized, no sandboxed Vivado
execution was demonstrated, and no vendor file entered the store. This is
evidence that the receipt can identify a node in the logical dependency
graph, not that Nix verifies or runs the private input itself.

## Qualification evidence and limits

The earlier #62 worktree retained a live-enrollment receipt dated December 7,
2026. Its receipt reports:

| Observation | Value |
| --- | --- |
| Installation size | 9,013,047,296 bytes |
| Installation SHA-256 | `bbc8edddadb66f6415a07db6fff97152e0024d27e7304ec1754abf7597b1dd6d` |
| Runtime ID | `610403dbc548d328c5ffb98480b24a9d2f1f5bd32906faaf999e44b2b225f2a8` |
| Artix-7 tree SHA-256 | `972d8aa82ba339d9996ec442ce49748cb133dce4995ce6eb9938307dc66b1b9d` |
| Release / build / part | 2024.2 / 5239630 / xc7a35tcpg236-1 |
| Offline probe | synthesis-passed |
| Receipt SHA-256 | `db987db77b508186b88acdd56c86e4f047479e081e8ff866543fc90378b5853a` |

The current worktree recovered the exact implementation, independently checked
all nine script identities against the receipt, validated its digest and
mode, and inspected the currently provisioned runtime ID, image size/mode,
and existing read-only loop backing inode/path. The original and changed
evaluation-only derivations were respectively
`gi209flgb8qzp82szkvwvd0f5a6ypyjv-vivado-private-identity-experiment.drv` and
`sxz6828jf2h4hcib0483yz8fa6kcdyxk-vivado-private-identity-experiment.drv`. A fresh live verification
was not run on December 8 because #14 owns the shared capacity lease; these
metadata checks are not a fresh full image hash or live synthesis test.
The earlier probe receipt is retained as evidence, not treated as a new
observation. Run `verify` under the next matching capacity admission before
consuming the receipt for a new private build. No installation duplication,
new VM, physical board access or hardware programming was performed.

The identity makes changed input bytes and declared execution settings
observable. It does **not** establish deterministic DCPs, implementation,
configuration payloads or full bitstreams. The small synthesis probe is a
functional identity check, not a repeatability experiment. Independent
output reproduction, normalization where applicable, and common artifact
acceptance remain subsequent tasks.

## Review round 1

Reused the existing Nix Podman connection guard for CLI storage inspection
and both private session entry points. The real local machine passed the
read-only connection check. Added negative tests for explicit connection
overrides, rootful mode/socket and mismatched machine/port, as well as
CLI tests for missing private parent directories and early rejection.
The receipt now also covers `nix_execution.py`. The December 7 receipt
above is historical: the changed identity adapter and added guard
fingerprint intentionally invalidate it. Preserve that receipt and enroll
a new one using a new private `--receipt` path once a matching capacity
lease is available. No new live synthesis or enrollment is claimed by
this round while another task owns the shared lease.
