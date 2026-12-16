{ pkgs, packages, toolchain, system, recipe }:
let
  sources = import ../lib/sources.nix { inherit (pkgs) lib; };
  stages = import ./simulation.nix { inherit pkgs packages toolchain system; } {
    source = sources.select { root = ../..; files = recipe.design.inputs; };
    entry = recipe.design.entry;
  };
  stimulus = ../.. + "/${builtins.head recipe.qualification.fixtures}";
  capture = pkgs.runCommand "uart-text-hdl-capture" { nativeBuildInputs = [ stages.python ]; } ''
    export PYTHONPATH=${stages.support}/platform/fpgatool PYTHONDONTWRITEBYTECODE=1
    python3 -m simulation.capture ${stages.executable}/bin/simulator ${stimulus} "$out"
  '';
in assert builtins.length recipe.qualification.fixtures == 1;
{
  tests--uart-text-capture--elaborate = stages.elaboration;
  tests--uart-text-capture--simulator = stages.executable;
  tests--uart-text-capture = capture;
}
