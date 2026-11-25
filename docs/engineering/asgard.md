# Asgard in the ANANA workspace

From the workspace root:

```sh
./setup asgard
./fpga test --project asgard
```

Setup installs the existing UV-locked Python environment and constructs the
enhanced PipelineC runtime selected by Asgard's original manifest. Its base is
`2fe880d`, followed by the original three hash-verified patches. A managed bare
Git cache under `.cache/upstreams/PipelineC.git` replaces the sibling checkout
requirement. The runtime's nine compiler fingerprints are checked before use.
An explicit `--checkout` or fingerprint-verified `PIPELINEC_ROOT` remains available.

The complete project test entry point uses the project directory as its working
directory and runs the existing full parallel Pytest suite. It does not load a
board. Mise-based task tests require Mise; when it is installed, root setup
trusts this project's reviewed task configuration. Root setup does not modify
the original source repositories.

THOR and the Python RED2 models remain usable independently of FPGA builds:

```sh
cd projects/asgard
uv run --frozen thor --expr '(+ 2 3)'
uv run --frozen abs --expr '(+ 2 3)'
uv run --frozen con --expr '(+ 2 3)'
```

The `syn` model uses the separate fingerprint-verified runtime. Its default
native profile and the smaller hardware profile are unchanged by migration.
Setup, Python model tests, and HDL emission do not establish resource fit,
routed timing, or physical behavior.

## Preserve the backend boundary

The former nested first-party fpgatool Gitlink is removed. Host programming
uses the shared `tools/fpgatool` implementation; board preparation mounts the
exact legacy Nix/nextpnr recipe under `toolchains/asgard`, not the default
fpgatool backend. See [the profile description](../../toolchains/asgard/README.md).
Both compiler selections remain explicit; no pins, patches, or timing databases
were unified as part of moving files.

Asgard's old qualified mapped-core `build/` tree was absent from the source
checkout before migration. Historical reports and their hashes are preserved
unchanged, as are all available `target/` artifacts in the local recovery
archive. Recovered artifacts must match those recorded hashes. A separate
mapped-core rebuild and qualification is required when they cannot be recovered;
the software gate is not a replacement for that evidence.
