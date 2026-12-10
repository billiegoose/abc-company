# Task #76: storage lifecycle and reclamation

The operator authorized routine reclamation of disposable/reproducible project outputs, not unrelated caches or hardware access. Task #74 remained paused and its branch was not edited. The actual host-free hard floor is still 20,000,000,000 bytes. There is no aggregate retention cap. The authoritative lifecycle is [storage-retention.md](../../tools/fpgatool/docs/storage-retention.md).

## Measured results

All figures below are actual host filesystem availability, in decimal bytes unless indicated. Logical inventories and guest trim counts are not credited as recovered space.

| Operation | Actual host free-space result |
| --- | ---: |
| Initial host availability (`df -k`, 30,444,644 KiB) | 31,175,315,456 |
| Verified removal of redundant #61 implementation files | approximately +4,742,914,048 |
| Before guest discard | 35,908,079,616 |
| After guest discard | 53,995,687,936 |
| Before native deletion of five released #61 Nix stage outputs | 53,994,721,280 |
| After native deletion and discard | 56,540,160,000 |
| After two live Blink builds (`df -k`, 55,118,940 KiB) | 56,441,794,560 |

The first guest discard reduced allocated raw backing from 63,307,509,760 to 45,220,552,704 bytes. The native deletion/discard reduced backing further from 45,220,630,528 to 42,673,250,304 bytes; observed host improvement was 2,545,438,720 bytes. Total improvement at the end of the two-build cycle was 25,266,479,104 bytes. The approximately 106.8 GB of guest trim reporting is not host space recovery. No personal caches, other-project containers, or unrelated dead Nix paths were removed.

The native deletion selected exactly these released outputs, with native dead reachability confirmed, no protected manifest holds, and no other worktree graph references: `5wcdz1y8r8isf899r97mx5c6i2wk2hf4-fpga-route-openxc7`, `gfm5s1zwgvg45ycdqrcxm1r6njf95hdc-fpga-elaborate-explicit-registers`, `gsn0wn4k5c9za3h5383pfkk8ld9jnq3r-fpga-accept-openxc7`, `jdz2zgcy2jm97bq2w5pk7s1klgm58mpg-fpga-raster-runtime-bitstream`, and `njjg0v85zpxx37qkzahva4lyn6kn64cs-fpga-map-openxc7`. The #74 map and pack were not candidates. Source, preparation and timing database inputs were not deleted. Native GC audit: `$HOME/.yardmaster/resources/abc-company/reclamation/store-c5127dc49d434ad4a73f92dbdb2d7701`.

## Preserved evidence

The canonical protected #61 archive is `$HOME/.local/share/abc-company/fpga/evidence/nix/raster-runtime-61-e9393b9`, with 1,072 files and 2,582,833,942 logical bytes. Original inventory SHA-256 `de1350a06df12835f5e256a83ab911926c7024bbebf0490298082948c0b102f1`. The earlier `raster-runtime-61-0995556` archive retains its 1,115-entry inventory SHA-256 `7f393535893f2b37a5384b080d5af3fd06741047198634fbd4e28e18fb1c15c2`, and nine redundant bulk files now resolve by `retired-bulk.json` to identical bytes in the corrected archive. Both archives verify through `fpga storage verify-raster61`. Historical verifiers expecting the original physical layout must use the original inventory and relocation receipt to reconstruct the layout before replay; the new verifier checks identities without duplicating the data. The exact bitstreams, physical observations, unique inputs, timing database and diagnostic reports remain intact. The three successful #61 bitstreams have SHA-256 `1c16123ea62971b18fa535c4007809181d9fe00f45d24d315c06e707347a6b72`.

The three retired worktree copies each contained 2,372,340,595 logical bytes of duplicated bulky output. APFS clone retirement yielded little immediate savings until the last allocation reference was removed. The original records and per-file relocation receipts are retained; combined audit `$HOME/.yardmaster/resources/abc-company/retirement-76-raster-complete.json`.

## Repeatable build/cleanup evidence

At commit `c3c635b4bc493286b9445ea3188e8fb8a75a0560`, a bounded 18 GB lease and 15 GB operation reservations were used for two named Nix Blink builds. The graph import transferred four missing input objects (124,720 NAR bytes); the first build was cold and the second warm. Both produced SHA-256 `3a010e623b190871dd72a925648b34cf4e640ccae4a587aa8c48aa000d0967e7`. The first attempt `fpgatool_blink_20261209_231809_baee7469e2ed44c18c17cc49106b2626` automatically retired four generated map/route/pack files totaling 10,655,228 logical bytes; the receipt recorded an actual delta of -61,440 bytes, not predicted recovery. The second `fpgatool_blink_20261209_231854_5205cd59134e4237a79c532e687fbe28` kept all 59 inventoried files. Both exact bitstreams remain. The admission denial with insufficient remaining lease headroom was not bypassed; the operation reservation was reduced to fit. No hardware was accessed.

## Remaining limits

The native store deletion releases the specifically verified historical graph and identity-bound ordinary compaction releases from the owning or terminal merged worktrees, rather than treating the entire dead inventory as disposable. Other manifest references and protected closure identities remain holds. Unclassified Nix outputs, other-project or ambiguous stopped containers and existing protected historical evidence without a verified release remain held. This avoids losing unrooted artifacts referenced by paused work. The active simulation cache path does not yet consistently participate in scratch ownership; simulation cleanup is confined to terminal merged worktrees. These are conservative limits on reclamation coverage, not changes to the hard reserve.

Final verification: both archive inventories verified (1,072 canonical and 1,115 historical entries, nine relocated). Ten redundant explicit GC root sets were retired after checking exact closure identities and surviving native root links; a second invocation retired zero. The original attempt and closure manifests remain. Actual host availability after root retirement was 56,429,219,840 bytes (`df -k`, 55,106,660 KiB), approximately 25.25 GB above initial measurement. Root-link retirement itself is not credited as bulk space recovery.

Round-one review tightened native deletion to require complete validated protected registrations, explicit verified legacy archive formats, and per-manifest historical exceptions. Normal admission now attempts coordinated project reclamation under the same lease, with a maintenance-to-admitted transition using measured capacity. Direct ordinary Nix output release no longer requires the presence of the #61 archive. Added generated Vivado checkpoint and OpenXC7 frame classification, HDL simulation ownership, failed qualification retirement and full bounded container diagnostic export. Existing successful qualification replay remains a hold rather than weakening its verification requirements.

Round-two review: shared cross-worktree qualification holds, early consumer publication, maintenance digest propagation across a qualification matrix, historical raster producer classification v3, healthy-capacity expiry checks, and monitored shared HDL compilation/capture. A read-only live scan identified 49 qualification-held directories and an incomplete historical direct-execution fixture receipt; native deletion remains denied until that inventory is reconciled. No new destructive reclamation or hardware operation was performed in this round. HDL compiler/capture changes have host-only regression coverage, not a fresh real HDL build. The old unreserved non-parity legacy paths remain outside the hard-reserve guarantee.
