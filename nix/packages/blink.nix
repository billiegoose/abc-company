{ pkgs, packages, toolchain, system }:
let
  source = (import ../lib/sources.nix { inherit (pkgs) lib; }).blink ../..;
  board = (builtins.fromTOML (builtins.readFile ../../tools/fpgatool/boards/basys3.toml));
  recipe = builtins.fromTOML (builtins.readFile ../../tools/fpgatool/targets/blink/target.toml);
  lock = (builtins.fromJSON (builtins.readFile ../../flake.lock)).nodes;
  sim = toolchain.devShells.${system}.simulation;
  open = toolchain.devShells.${system}.default;
  elaborate = synthesis: fixedElaboration: import ./elaborate.nix {
    inherit pkgs source synthesis fixedElaboration;
    board = recipe.board;
    toolchainIdentity = {
      openxc7 = lock.openxc7.locked;
      nixpkgs = lock.nixpkgs.locked;
    };
    compiler = packages.pipelinec-board;
    python = sim.simulationPython;
    tools = pkgs.lib.unique (sim.nativeBuildInputs ++ open.nativeBuildInputs ++ [
      pkgs.bash pkgs.coreutils pkgs.gnugrep pkgs.gnused pkgs.gawk pkgs.findutils
    ]);
    pythonPath = open.openxc7PythonPath;
    chipdb = packages.basys3-chipdb;
    xray = "${packages.nextpnr-patched}/share/nextpnr/external/prjxray-db";
    ghdlPlugin = "${pkgs.yosys-ghdl}/share/yosys/plugins/ghdl.so";
    entry = recipe.design.entry;
    constraints = "${source}/tools/fpgatool/${board.backend.constraints}";
    inherit (board.fpga) part;
    chipdbName = board.fpga.chipdb;
  };
in assert recipe.backend == "fpgatool-openxc7";
   assert recipe.implementation.timing_model == "pinned-default";
   assert recipe.board == "basys3";
   {
  fpgatool--blink--elaborate = elaborate recipe.implementation.synthesis (recipe.implementation.fixed_elaboration or false);
  # A software-only control, not a second maintained target definition.
  fpgatool--blink--elaborate-explicit = elaborate "explicit-registers" true;
}
