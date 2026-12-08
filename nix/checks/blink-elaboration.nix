{ lib, pkgs, packages }:
let
  production = packages.fpgatool--blink--elaborate;
  implementation = (builtins.fromTOML (builtins.readFile ../../tools/fpgatool/targets/blink/target.toml)).implementation;
  fixedElaboration = implementation.fixed_elaboration or false;
  fixed = packages.fpgatool--blink--elaborate-explicit;
  env = packages.pipelinec-simulation-environment;
  source = lib.sources.compilerTests ../..;
  test = ../../tools/fpgatool/tests/test_peripheral_demos.py;
in pkgs.runCommand "blink-elaboration-check" {
  nativeBuildInputs = [ env pkgs.python3 pkgs.ghdl ];
} ''
  export HOME="$TMPDIR"
  export PYPELINEC_CACHE_DIR="$TMPDIR/cache"
  mkdir -p "$PYPELINEC_CACHE_DIR"
  ${pkgs.python3}/bin/python3 -I ${./verify-blink-rtl.py} ${production} ${fixed} ${./blink-reference.json} ${pkgs.lib.escapeShellArg implementation.synthesis} ${if fixedElaboration then "true" else "false"}
  for bundle in ${production} ${fixed}; do
    mkdir -p "$TMPDIR/ghdl-$(basename "$bundle")"
    cd "$TMPDIR/ghdl-$(basename "$bundle")"
    ${pkgs.python3}/bin/python3 - "$bundle" <<'PY'
  import json, pathlib, subprocess, sys
  root = pathlib.Path(sys.argv[1])
  files = [str(root/p) for p in json.loads((root/'rtl-files.json').read_text())]
  subprocess.run(['ghdl', '-i', '--std=08', '-frelaxed', *files], check=True)
  subprocess.run(['ghdl', '-m', '--std=08', '-frelaxed', 'top'], check=True)
  PY
  done
  export PYPELINE_SIM_SOFT_OPS=none
  pipelinec-python - ${source}/tools/fpgatool/examples ${test} <<'PY'
  import importlib.util, sys, unittest
  sys.path.insert(0, sys.argv[1])
  spec = importlib.util.spec_from_file_location('peripheral', sys.argv[2])
  module = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(module)
  suite = unittest.defaultTestLoader.loadTestsFromTestCase(module.BlinkTests)
  result = unittest.TextTestRunner(verbosity=2).run(suite)
  if not result.wasSuccessful() or result.skipped or result.testsRun != 1:
      sys.exit(1)
  PY
  printf '%s\n' 'Blink RTL equivalence, GHDL elaboration and native counter boundary passed' > "$out"
''
