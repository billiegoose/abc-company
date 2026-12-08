{ pkgs, packages, toolchain, system, recipe }:
let
  source = (import ../lib/sources.nix { inherit (pkgs) lib; }).blink ../..;
  board = (builtins.fromTOML (builtins.readFile ../../tools/fpgatool/boards/basys3.toml));
  recipeFile = pkgs.writeText "blink-recipe-v1.json" (builtins.toJSON recipe);
  lock = (builtins.fromJSON (builtins.readFile ../../flake.lock)).nodes;
  sim = toolchain.devShells.${system}.simulation;
  open = toolchain.devShells.${system}.default;
  elaborate = synthesis: fixedElaboration: pkgs.lib.makeOverridable (import ./elaborate.nix) {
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
  elaboration = elaborate recipe.implementation.synthesis (recipe.implementation.fixed_elaboration or false);
  impl = recipe.implementation;
  mapped = pkgs.lib.makeOverridable (import ./map.nix) {
    inherit pkgs elaboration;
    inherit (board.fpga) part;
    inherit (pkgs) yosys ghdl;
    python = pkgs.python312;
    ghdlPlugin = "${pkgs.yosys-ghdl}/share/yosys/plugins/ghdl.so";
    config = {
      transforms = impl.transforms or [];
      padding_names = impl.padding.names or [];
      padding_marked_names = impl.padding.marked_names or [];
      padding_count = impl.padding.count or null;
      buffer_parity = impl.buffer_parity or false;
    };
  };
  routed = pkgs.lib.makeOverridable (import ./route.nix) {
    inherit pkgs mapped;
    inherit (board.fpga) part;
    router = packages.nextpnr-compat;
    python = pkgs.python312;
    xray = "${packages.nextpnr-patched}/share/nextpnr/external/prjxray-db";
    timingDatabase = import ./timing-database.nix {
      inherit pkgs;
      nextpnr = packages.nextpnr-patched;
      defaultChipdb = packages.basys3-chipdb;
      model = impl.timing_model;
    };
    chipdbName = board.fpga.chipdb;
    seed = impl.route.seed or 1;
    pinAudit = impl ? verify;
  };
  accepted = pkgs.lib.makeOverridable (import ./accept.nix) { inherit pkgs mapped routed recipeFile; };
  packed = pkgs.lib.makeOverridable (import ./pack.nix) {
    inherit pkgs mapped routed accepted recipeFile;
    inherit (board.fpga) part;
    inherit (open) prjxray;
    python = pkgs.python312;
    pythonPath = open.openxc7PythonPath;
    xray = "${packages.nextpnr-patched}/share/nextpnr/external/prjxray-db";
  };
in assert recipe.backend == "fpgatool-openxc7";
   assert recipe.implementation.timing_model == "pinned-default";
   assert recipe.board == "basys3";
   {
  fpgatool--blink--elaborate = elaboration;
  fpgatool--blink--map = mapped;
  fpgatool--blink--route = routed;
  fpgatool--blink--accept = accepted;
  fpgatool--blink--bitstream = packed;
  fpgatool--blink = packed;
  # A software-only control, not a second maintained target definition.
  fpgatool--blink--elaborate-explicit = elaborate "explicit-registers" true;
}
