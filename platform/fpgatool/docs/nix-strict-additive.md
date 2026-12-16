# Strict additive machine strategy (#68)

This is an explicitly selected, fixture-scoped strategy over the evaluated A/AB/ABC machine graph. It is not the conventional linked or monolithic-control implementation from #67. The existing #22 native Vivado continuation and combined auditor remain authoritative; this adapter does not implement another compiler or route-checkpoint editor. No #23 implementation branch, commit or thread was available in this checkout at integration time.

## Evaluate and replay

From the repository root, using the provisioned pinned Nix inputs:

```sh
python3 -B platform/fpgatool/experiments/additive/replay_strategy.py --print-graph > /tmp/additive-strategy.json
python3 -B platform/fpgatool/experiments/additive/replay_strategy.py /tmp/additive-strategy.json
python3 -B platform/fpgatool/experiments/additive/replay_strategy.py /tmp/additive-strategy.json --backend openxc7
```

The first command selects the machine strategy and its versioned manifests, not an implementation or qualification result. The second verifies the actual protected historical evidence against the checked-in index, independently evaluates the expected graph, verifies source and component identity, and replays the existing prebound, native physical, constraint, timing and resource auditors. Without the pinned decoder, it reports `pending-full-replay` and exits nonzero. The OpenXC7 invocation is intentionally rejected and exits nonzero, including the retained AB-to-ABC occupied-tile-window failure.

For full replay, use the existing provisioned x86_64-linux Nix environment, with the repository, strategy JSON and protected shared evidence accessible to the process. Under the shared capacity procedure, evaluate `.#fpgaStrictAdditiveDecoder.x86_64-linux` for the exact Python executable, bitread executable, Python module path and X-Ray database directory. Invoke that Python with `-B`, set `PYTHONPATH` to the returned `pythonPath` and prepend the returned bitread executable's parent directory to `PATH`. Use the same replay command with `--database` set to the returned `database`, and `--root` if the evidence is mounted at a different location. Nix evaluation requires the locked inputs to be available offline. The adapter checks these paths and the platform before invoking the existing combined `admit_sequence.admit` auditor; the complete newly decoded verdict must equal the retained reviewed verdict, including all database file digests. Do not substitute an unpinned decoder or treat a missing decoder as a pass.

## Identity and scope

Each manifest identifies the historical implementation checkpoint, effective constraints, physical inventory, frame dump, bitstream, packing receipt, planned templates, reservation schedule and attachment grants, protected sites, configuration ownership policy, reviewed admission, native tool build and device-file identities. The initial A constraints are the native export obtained when reopening exact A for AB. AB and ABC use their combined native exports. The logical contract includes the preplanned future layers; the per-prefix machine hashes additionally pin the evaluated typed machine definitions, and the split RTL modules must equal the historical modules. Changing the logical graph, historical inputs or pinned decoder lock requires explicit requalification rather than automatically accepting a new graph.

A has no predecessor. AB depends on A's manifest and exact routed DCP digest; ABC depends on AB's manifest and exact routed DCP digest. The replay independently verifies the native immediate predecessor path and reopened physical inventory. It does not accept arbitrary caller-provided manifest hashes, claimed grants, sites, or configuration ownership, even when the caller recomputes the outer manifest digest. The retained evidence index and reviewed verdict are trusted repository/local execution evidence, not vendor signatures or a defense against an adversary with write access to the repository and trusted toolchain.

All referenced retained checkpoint paths are already protected by the existing storage registry. The replay checks protection coverage and bytes, does not duplicate or modify the original evidence, and does not publish a new bitstream. The historical volatile physical AB/ABC observations remain separate from software admission; restoration from flash was not confirmed. No board access, flash operation, native recompilation, or fallback was performed by #68.

This strategy only supports replay of the historical preplanned fixture. A fresh continuation executor or arbitrary machine admission is not exposed: it must consume the exact immediate predecessor and provide equivalent native and frame evidence through the maintained recipe and auditors, including any #23 integration when available. Conventional whole-device linking has no strict physical preservation claim. The OpenXC7 AB-to-ABC failure remains terminal; routing success cannot override it.

## Initial verification on the host (superseded by round 2 below)

The offline Nix graph and strict assertions evaluated successfully. The actual retained Vivado evidence passed native replay through ABC; the five rehashed actual-graph mutations (parent manifest, implementation, attachment grants, protected sites and configuration ownership) were rejected. The historical OpenXC7 rejection was replayed from its verified frame-audit record. All 34 additive auditor tests passed. The Podman machine was stopped and the host had approximately 25.7 GB actual free space; no guest startup or closure realization was attempted without an established capacity bound. Consequently fresh pinned-decoder replay was not executed and this task does not claim a newly accepted strict implementation.

## Round 2 — admitted warm-only full replay

After merging local main through #72 (`7186991`), the existing rootless Podman machine was started under an exclusive 4.5 GB peak/durable-growth reservation with 25.51 GB host space available. The full decoder closure was already realized. The maintained host entry point is now:

```sh
python3 -B platform/fpgatool/experiments/additive/replay_strategy.py --print-graph > /tmp/additive-strategy.json
python3 -B platform/fpgatool/experiments/additive/replay_strategy.py /tmp/additive-strategy.json --capacity-owner-sha256 "$owner" --peak-bytes 4000000000
```

The owner must supply a valid admitted lease and the existing VM must already be running. The host evaluates the graph and decoder identity; the fresh combined auditor runs in the pinned read-only container with read-only source/evidence/store mounts, bounded scratch, disabled network, and the existing shared scratch lock and termination marker. No Nix evaluation inside the guest, closure realization, or fallback is permitted. The host compares the entire fresh audit against the reviewed historical admission. A missing environment, unsuccessful command or mismatched verdict fails closed. The retained audit and execution receipt are under the already protected `~/.local/share/abc-company/fpga/evidence/nix/strict-additive-68-*` namespace.

Full replay returned `accepted-retained`: all 5,408 frames and 22 database file hashes reproduced the reviewed verdict. A-to-AB and AB-to-ABC changed 87 and 77 non-ECC configuration bits respectively, all within added tile/PIP masks, and no predecessor-owned bits changed. Historical physical qualification is `passed`, restoration is `flash_boot_unconfirmed`; no new hardware test was performed. The initial read-only guest evaluation failed because Nix attempted a source-store write; splitting host evaluation from guest decoding resolved this without making the store writable. The original protected checkpoints and audit are unchanged. The scope remains the exact historical fixture, not arbitrary continuation compilation.

## Review correction — source-copy-free evaluation

Both graph validation and decoder path selection import ordinary repository modules directly against the locally available fixed-output sources identified by the locks. They use offline, read-only Nix evaluation with the evaluation cache disabled. Neither operation evaluates a checkout flake reference, fetches missing inputs, realizes derivations, or copies ignored build files into the store. Missing sources or incompatible lock topology fail closed. The warm runner still acquires the shared scratch lock and establishes and checks its capacity admission before selecting the decoder. Use `--print-graph` above rather than a checkout-flake evaluation to produce the graph without a capacity reservation.

The regression suite exercises both real projections with a uniquely named ignored artifact present and verifies that the Nix store acquires no new entries; it also checks command restrictions, missing-source rejection and decoder evaluation ordering. The graph and all four decoder path values match the previously fully qualified values exactly. This correction does not alter the historical checkpoint chain, configuration auditor or its qualification.
