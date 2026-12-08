# Evaluate the actual constructor with a recording builder. Check the exact
# receipt and command for each supported combination without realizing tools.
{ lib }:
let
  pkgs = {
    inherit lib;
    stdenv.hostPlatform.system = "x86_64-linux";
    writeText = name: text: text;
    runCommand = name: attrs: command: { inherit name attrs command; };
  };
  constructor = import ../packages/elaborate.nix;
  build = synthesis: fixedElaboration: constructor {
    inherit pkgs synthesis fixedElaboration;
    compiler = "/compiler";
    python = "/python";
    tools = [ "/tools" ];
    pythonPath = "/python-path";
    chipdb = "/chipdb";
    chipdbName = "device.bin";
    xray = "/xray";
    ghdlPlugin = "/ghdl.so";
    source = "/source";
    entry = "entry.py";
    constraints = "/pins.xdc";
    board = "basys3";
    part = "xc7a35tcpg236-1";
    toolchainIdentity = {};
  };
  auto = (build "auto-pipelined" false).command;
  explicit = (build "explicit-registers" false).command;
  fixed = (build "explicit-registers" true).command;
  contains = lib.hasInfix;
  validCharacterization = command: contains ''"characterizationBackend":"openxc7"'' command
    && contains ''"characterizationSeed":1'' command
    && contains ''"fixedElaboration":false'' command;
in
assert validCharacterization auto;
assert !(contains "--comb" auto) && !(contains "--fixed-only" auto);
assert validCharacterization explicit;
assert contains "--comb" explicit && !(contains "--fixed-only" explicit);
assert contains "--comb --fixed-only" fixed;
assert contains ''"characterizationBackend":null'' fixed;
assert contains ''"characterizationSeed":null'' fixed;
assert contains ''"fixedElaboration":true'' fixed;
assert !(builtins.tryEval (build "auto-pipelined" true)).success;
true
