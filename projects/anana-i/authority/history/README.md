# Historical token ABI draft

`interconnect-v1-draft.tar.gz` is a byte-preserving Git archive of the unmerged
#117 ABI specification, JSON contract, executable reference, vectors and tests at
`2d2b1fa7` (#117: Resolve capability lifecycle and interconnect review findings).
`manifest.json` records the full revision, archive SHA-256 and included paths.
It is historical design evidence, not the accepted authority semantics. No #117
branch or original file was rewritten, merged or deleted.

Inspect with `tar -tzf interconnect-v1-draft.tar.gz`. Regenerate from repository
root with `git archive --format=tar.gz 2d2b1fa7 -- projects/anana-i/abi/v1 projects/anana-i/tests/test_interconnect_v1.py`.
See `../REFINEMENT-117.md` before using any of its protocol choices in RTL.
