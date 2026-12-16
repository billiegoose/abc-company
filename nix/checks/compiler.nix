{ lib, pkgs, packages }:
let
  source = lib.sources.compilerTests ../..;
  env = packages.pipelinec-simulation-environment;
in pkgs.runCommand "pipelinec-compatibility-check" {
  nativeBuildInputs = [ env ];
} ''
  export HOME="$TMPDIR"
  export PYPELINEC_CACHE_DIR="$TMPDIR/pipelinec-cache"
  mkdir -p "$PYPELINEC_CACHE_DIR"
  export PYPELINE_SIM_SOFT_OPS=none
  cd ${source}/platform/fpgatool
  # Run existing compiler regressions and treat optional skips as failures.
  pipelinec-python - <<'PY'
  import sys
  import unittest
  from pathlib import Path
  import PY_TO_LOGIC, AUTO_PIPELINE, pypeline, pypeline_sim, pyrtl

  sys.path[:0] = [str(Path.cwd() / 'examples'), str(Path.cwd() / '../../hardware/python'), str(Path.cwd() / '../../hardware/boards/basys3/python'), str(Path.cwd() / '../../projects/anana-i'), str(Path.cwd() / 'tests')]
  suite = unittest.defaultTestLoader.loadTestsFromNames([
      'test_clock_compiler', 'test_flash_demo_compiler',
      'test_vga_compiler', 'test_timing_snapshots',
  ])
  result = unittest.TextTestRunner(verbosity=2).run(suite)
  if not result.wasSuccessful() or result.skipped or result.testsRun == 0:
      sys.exit(1)
  PY
  touch "$out"
''
